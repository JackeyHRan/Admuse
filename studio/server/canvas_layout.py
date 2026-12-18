"""Pure Python port of frontend autoLayout.ts + incremental/section/overlap layout."""
from __future__ import annotations

import functools
import math
import re
from copy import deepcopy
from typing import Any, Iterable

LANE_GAP_X = 128
ROW_GAP_Y = 34
COL_GAP_X = 48
SECTION_PAD_X = 32
SECTION_HEADER_H = 58
SECTION_PAD_BOTTOM = 28
SECTION_MIN_W = 320
SECTION_MIN_H = 180
SECTION_COLLAPSED_W = 340
SECTION_COLLAPSED_H = 72

DEFAULT_SIZE: dict[str, tuple[int, int]] = {
    "smart_film": (448, 520),
    "audio": (296, 240),
    "image": (288, 310),
    "imported_film": (324, 360),
    "video": (324, 350),
    "film": (324, 360),
}

_SHOT_NUM_RE = re.compile(
    r"(?:^|[^A-Za-z0-9])S0*([0-9]+)(?:$|[^0-9])|第\s*([0-9]+)\s*镜|镜\s*([0-9]+)",
    re.IGNORECASE | re.ASCII,
)


def _js_round(val: float) -> int:
    """Match JS Math.round (half towards +infinity) for exact TS parity."""
    return int(math.floor(float(val) + 0.5))


def _num(val: Any, fallback: float) -> float:
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
        return float(val)
    return fallback


def _pos(node: dict[str, Any]) -> tuple[float, float]:
    p = node.get("position")
    if isinstance(p, dict):
        return _num(p.get("x"), 0.0), _num(p.get("y"), 0.0)
    return 0.0, 0.0


def default_size(node: dict[str, Any]) -> tuple[float, float]:
    """Match utils.ts::getDefaultNodeSize."""
    ntype = str(node.get("type") or "video")
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    if ntype == "section":
        if data.get("collapsed"):
            return float(SECTION_COLLAPSED_W), float(SECTION_COLLAPSED_H)
        style = node.get("style") if isinstance(node.get("style"), dict) else {}
        sw = style.get("width")
        sh = style.get("height")
        w = float(sw) if isinstance(sw, (int, float)) and not isinstance(sw, bool) and math.isfinite(sw) else 460.0
        h = float(sh) if isinstance(sh, (int, float)) and not isinstance(sh, bool) and math.isfinite(sh) else 360.0
        return w, h
    w, h = DEFAULT_SIZE.get(ntype, (324, 350))
    return float(w), float(h)


def _measure_node(node: dict[str, Any]) -> tuple[float, float]:
    dw, dh = default_size(node)
    measured = node.get("measured")
    if isinstance(measured, dict):
        mw = _num(measured.get("width"), 0.0)
        mh = _num(measured.get("height"), 0.0)
        return max(mw, dw), max(mh, dh)
    return dw, dh


def get_abs_position(node: dict[str, Any], nodes_by_id: dict[str, dict[str, Any]]) -> tuple[float, float]:
    """Match utils.ts::getAbsoluteNodePosition."""
    x, y = _pos(node)
    cur_parent = node.get("parentId")
    visited = {str(node.get("id") or "")}
    while cur_parent and cur_parent not in visited:
        visited.add(str(cur_parent))
        parent = nodes_by_id.get(str(cur_parent))
        if not parent:
            break
        px, py = _pos(parent)
        x += px
        y += py
        cur_parent = parent.get("parentId")
    return x, y


def estimate_node_box(
    node: dict[str, Any],
    nodes_by_id: dict[str, dict[str, Any]] | None = None,
) -> tuple[float, float, float, float]:
    """Return (x, y, w, h) matching utils.ts::estimateNodeBox."""
    dw, dh = default_size(node)
    ax, ay = get_abs_position(node, nodes_by_id) if nodes_by_id is not None else _pos(node)
    style = node.get("style") if isinstance(node.get("style"), dict) else {}
    sw = _num(style.get("width"), 0.0)
    sh = _num(style.get("height"), 0.0)
    measured = node.get("measured") if isinstance(node.get("measured"), dict) else {}
    mw = _num(measured.get("width"), 0.0)
    mh = _num(measured.get("height"), 0.0)
    if node.get("type") == "section":
        w = sw or mw or dw
        h = sh or mh or dh
    else:
        w = max(mw, dw)
        h = max(mh, dh)
    return ax, ay, w, h


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], gap: float) -> bool:
    return not (
        a[0] + a[2] + gap <= b[0]
        or b[0] + b[2] + gap <= a[0]
        or a[1] + a[3] + gap <= b[1]
        or b[1] + b[3] + gap <= a[1]
    )


def find_free_position(
    origin_x: float,
    origin_y: float,
    w: float,
    h: float,
    existing_nodes: list[dict[str, Any]],
    gap: float = 28.0,
) -> dict[str, int]:
    """Match utils.ts::findFreePosition."""
    nodes_by_id = {str(n.get("id") or ""): n for n in existing_nodes}
    boxes = [
        estimate_node_box(n, nodes_by_id)
        for n in existing_nodes
        if n.get("type") != "section" and not n.get("hidden")
    ]
    y = float(origin_y)
    for _ in range(64):
        cand = (float(origin_x), y, float(w), float(h))
        if not any(_rects_overlap(cand, b, gap) for b in boxes):
            return {"x": _js_round(origin_x), "y": _js_round(y)}
        y += 56.0
    return {"x": _js_round(origin_x + 40.0), "y": _js_round(origin_y + 40.0)}


def sort_nodes_parents_first(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Match utils.ts::sortNodesParentsFirst (sections strictly precede children)."""
    sections = [n for n in nodes if n.get("type") == "section"]
    others = [n for n in nodes if n.get("type") != "section"]
    return sections + others


def semantic_base_lane(node: dict[str, Any]) -> int:
    """1:1 port of autoLayout.ts::semanticBaseLane."""
    ntype = str(node.get("type") or "")
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    if ntype == "smart_film":
        return 3
    if ntype == "audio":
        return 2
    if ntype in ("video", "imported_film", "film"):
        return 2
    if ntype == "image":
        role = data.get("image_role")
        if role in ("character", "prop"):
            return 0
        if data.get("origin") == "upload" and not role:
            return 0
        return 1
    if ntype == "section":
        kind = data.get("section_kind")
        if kind == "character":
            return 0
        if kind in ("scene", "storyboard"):
            return 1
        if kind in ("shots", "audio"):
            return 2
        if kind == "film":
            return 3
        return 1
    return 1


def topo_depth(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, int]:
    """Iterative DFS topological depth for non-section nodes (cycles return 0, zero RecursionError)."""
    nodes_by_id = {str(n.get("id") or ""): n for n in nodes}
    data_nodes = [n for n in nodes if n.get("type") != "section"]
    in_edges: dict[str, list[str]] = {str(n["id"]): [] for n in data_nodes}
    for e in edges:
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        if tgt in in_edges and src in nodes_by_id and src != tgt:
            in_edges[tgt].append(src)

    memo: dict[str, int] = {}
    state: dict[str, int] = {}  # 1 = visiting, 2 = done

    for n in data_nodes:
        start = str(n["id"])
        if state.get(start) == 2:
            continue
        stack: list[tuple[str, int, int]] = [(start, 0, 0)]
        state[start] = 1
        while stack:
            nid, idx, best = stack[-1]
            parents = in_edges.get(nid, ())
            if idx < len(parents):
                pid = parents[idx]
                stack[-1] = (nid, idx + 1, best)
                pst = state.get(pid, 0)
                if pst == 2:
                    d = memo.get(pid, 0) + 1
                    if d > stack[-1][2]:
                        stack[-1] = (nid, idx + 1, d)
                elif pst == 1:
                    if 1 > stack[-1][2]:
                        stack[-1] = (nid, idx + 1, 1)
                else:
                    state[pid] = 1
                    stack.append((pid, 0, 0))
            else:
                memo[nid] = best
                state[nid] = 2
                stack.pop()
                if stack:
                    pnid, pidx, pbest = stack[-1]
                    if best + 1 > pbest:
                        stack[-1] = (pnid, pidx, best + 1)
    return memo


def _extract_shot_num(node: dict[str, Any]) -> int | None:
    data = node.get("data") if isinstance(node.get("data"), dict) else {}
    raw = f"{data.get('shot_code') or ''} {data.get('title') or ''}"
    m = _SHOT_NUM_RE.search(raw)
    if not m:
        return None
    num_str = m.group(1) or m.group(2) or m.group(3)
    if not num_str:
        return None
    try:
        return int(num_str)
    except ValueError:
        return None


def sort_for_timeline(
    targets: list[dict[str, Any]],
    all_by_id: dict[str, dict[str, Any]] | list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """1:1 port of utils.ts::sortNodesForTimeline."""
    if isinstance(all_by_id, list):
        lookup = {str(n.get("id") or ""): n for n in all_by_id}
    else:
        lookup = all_by_id

    def _cmp(a: dict[str, Any], b: dict[str, Any]) -> int:
        na = _extract_shot_num(a)
        nb = _extract_shot_num(b)
        if na is not None and nb is not None and na != nb:
            return -1 if na < nb else 1
        if na is not None and nb is None:
            return -1
        if na is None and nb is not None:
            return 1
        pa_x, pa_y = get_abs_position(a, lookup)
        pb_x, pb_y = get_abs_position(b, lookup)
        if abs(pa_y - pb_y) > 120:
            return -1 if pa_y < pb_y else (1 if pa_y > pb_y else 0)
        return -1 if pa_x < pb_x else (1 if pa_x > pb_x else 0)

    return sorted(list(targets), key=functools.cmp_to_key(_cmp))


def _layout_section_box(
    sec: dict[str, Any],
    kids: list[dict[str, Any]],
    all_by_id: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, int]], dict[str, int]]:
    """Compute relative child positions and (w, h, fullW, fullH) for one section."""
    sec_data = sec.get("data") if isinstance(sec.get("data"), dict) else {}
    collapsed = bool(sec_data.get("collapsed"))
    sorted_kids = sort_for_timeline(kids, all_by_id)
    positions: dict[str, dict[str, int]] = {}

    if not sorted_kids:
        return positions, {
            "w": SECTION_COLLAPSED_W if collapsed else 420,
            "h": SECTION_COLLAPSED_H if collapsed else 240,
            "fullW": 420,
            "fullH": 240,
        }

    film_kids = [k for k in sorted_kids if k.get("type") == "smart_film"]
    non_film_kids = [k for k in sorted_kids if k.get("type") != "smart_film"]
    if film_kids and non_film_kids:
        left_w = 0.0
        left_y = float(SECTION_HEADER_H)
        for k in non_film_kids:
            kw, kh = _measure_node(k)
            left_w = max(left_w, kw)
            positions[str(k["id"])] = {"x": SECTION_PAD_X, "y": _js_round(left_y)}
            left_y += kh + 24.0
        right_x = SECTION_PAD_X + left_w + COL_GAP_X + 36.0
        right_w = 0.0
        right_y = float(SECTION_HEADER_H)
        for k in film_kids:
            kw, kh = _measure_node(k)
            right_w = max(right_w, kw)
            positions[str(k["id"])] = {"x": _js_round(right_x), "y": _js_round(right_y)}
            right_y += kh + ROW_GAP_Y
        full_w = max(SECTION_MIN_W, _js_round(right_x + right_w + SECTION_PAD_X))
        full_h = max(
            SECTION_MIN_H,
            _js_round(max(left_y - 24.0, right_y - ROW_GAP_Y) + SECTION_PAD_BOTTOM),
        )
        return positions, {
            "w": SECTION_COLLAPSED_W if collapsed else full_w,
            "h": SECTION_COLLAPSED_H if collapsed else full_h,
            "fullW": full_w,
            "fullH": full_h,
        }

    is_shot_grid = (
        sec_data.get("section_kind") == "shots"
        or sum(1 for k in sorted_kids if k.get("type") == "video") >= 4
    )
    if is_shot_grid:
        cols = min(4, max(2, math.ceil(math.sqrt(len(sorted_kids)))))
    else:
        cols = 2 if len(sorted_kids) >= 5 else 1

    rows = math.ceil(len(sorted_kids) / cols)
    col_widths = [0.0] * cols
    row_heights = [0.0] * rows
    for idx, k in enumerate(sorted_kids):
        c = idx % cols
        r = idx // cols
        kw, kh = _measure_node(k)
        col_widths[c] = max(col_widths[c], kw)
        row_heights[r] = max(row_heights[r], kh)

    col_x: list[float] = []
    cx = float(SECTION_PAD_X)
    for c in range(cols):
        col_x.append(cx)
        cx += col_widths[c] + COL_GAP_X

    row_y: list[float] = []
    cy = float(SECTION_HEADER_H)
    for r in range(rows):
        row_y.append(cy)
        cy += row_heights[r] + ROW_GAP_Y

    for idx, k in enumerate(sorted_kids):
        c = idx % cols
        r = idx // cols
        positions[str(k["id"])] = {"x": _js_round(col_x[c]), "y": _js_round(row_y[r])}

    full_w = max(
        SECTION_MIN_W,
        _js_round(SECTION_PAD_X * 2 + sum(col_widths) + max(0, cols - 1) * COL_GAP_X),
    )
    full_h = max(
        SECTION_MIN_H,
        _js_round(
            SECTION_HEADER_H + sum(row_heights) + max(0, rows - 1) * ROW_GAP_Y + SECTION_PAD_BOTTOM
        ),
    )
    return positions, {
        "w": SECTION_COLLAPSED_W if collapsed else full_w,
        "h": SECTION_COLLAPSED_H if collapsed else full_h,
        "fullW": full_w,
        "fullH": full_h,
    }


def auto_layout(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Exact pure-Python port of autoLayout.ts::computeAutoLayout."""
    if not nodes:
        return []

    nodes_by_id = {str(n.get("id") or ""): n for n in nodes}
    sections = [n for n in nodes if n.get("type") == "section"]
    section_ids = {str(s["id"]) for s in sections}
    data_nodes = [n for n in nodes if n.get("type") != "section"]

    depths = topo_depth(nodes, edges)
    node_lane: dict[str, int] = {}
    for n in data_nodes:
        nid = str(n["id"])
        base = semantic_base_lane(n)
        topo = depths.get(nid, 0)
        lane = max(3, topo) if n.get("type") == "smart_film" else max(base, topo)
        node_lane[nid] = lane

    non_film_lanes = [node_lane.get(str(n["id"]), 0) for n in data_nodes if n.get("type") != "smart_film"]
    max_non_film_lane = max([0, *non_film_lanes])
    for n in data_nodes:
        if n.get("type") == "smart_film":
            nid = str(n["id"])
            node_lane[nid] = max(node_lane.get(nid, 3), max_non_film_lane + 1)

    children_by_section: dict[str, list[dict[str, Any]]] = {str(s["id"]): [] for s in sections}
    top_level_data: list[dict[str, Any]] = []
    for n in data_nodes:
        pid = n.get("parentId")
        if pid and str(pid) in section_ids:
            children_by_section[str(pid)].append(n)
        else:
            top_level_data.append(n)

    updated_positions: dict[str, dict[str, int]] = {}
    updated_section_sizes: dict[str, dict[str, int]] = {}
    section_lane: dict[str, int] = {}

    for sec in sections:
        sid = str(sec["id"])
        kids = children_by_section.get(sid, [])
        sec_data = sec.get("data") if isinstance(sec.get("data"), dict) else {}
        child_pos, size_info = _layout_section_box(sec, kids, nodes_by_id)
        updated_positions.update(child_pos)
        updated_section_sizes[sid] = size_info
        if not kids:
            section_lane[sid] = semantic_base_lane(sec)
        else:
            lanes = sorted(node_lane.get(str(k["id"]), 1) for k in kids)
            has_smart_film = any(k.get("type") == "smart_film" for k in kids)
            if has_smart_film or sec_data.get("section_kind") == "film":
                section_lane[sid] = lanes[-1]
            else:
                section_lane[sid] = lanes[len(lanes) // 2]

    top_items: list[dict[str, Any]] = []
    for s in sections:
        sid = str(s["id"])
        sz = updated_section_sizes.get(sid, {"w": 420, "h": 260})
        sdata = s.get("data") if isinstance(s.get("data"), dict) else {}
        bias = 100 if sdata.get("section_kind") == "audio" else 0
        top_items.append({
            "node": s,
            "lane": section_lane.get(sid, 1),
            "w": float(sz["w"]),
            "h": float(sz["h"]),
            "orderWeight": bias,
        })
    for n in top_level_data:
        nid = str(n["id"])
        nw, nh = _measure_node(n)
        ntype = str(n.get("type") or "")
        bias = 100 if ntype == "audio" else (50 if ntype in ("imported_film", "film") else 0)
        top_items.append({
            "node": n,
            "lane": node_lane.get(nid, 1),
            "w": nw,
            "h": nh,
            "orderWeight": bias,
        })

    by_lane: dict[int, list[dict[str, Any]]] = {}
    for item in top_items:
        by_lane.setdefault(item["lane"], []).append(item)

    cursor_x = 80.0
    for lane in sorted(by_lane.keys()):
        items = by_lane[lane]
        non_audio = [i for i in items if i["orderWeight"] < 100]
        audio_items = [i for i in items if i["orderWeight"] >= 100]
        na_by_id = {str(i["node"]["id"]): i for i in non_audio}
        au_by_id = {str(i["node"]["id"]): i for i in audio_items}
        ordered_non_audio = [
            na_by_id[str(n["id"])]
            for n in sort_for_timeline([i["node"] for i in non_audio], nodes_by_id)
        ]
        ordered_audio = [
            au_by_id[str(n["id"])]
            for n in sort_for_timeline([i["node"] for i in audio_items], nodes_by_id)
        ]

        only_simple_cards = all(i["node"].get("type") != "section" for i in ordered_non_audio)
        grid_cols = (
            min(3, math.ceil(len(ordered_non_audio) / 4))
            if (only_simple_cards and len(ordered_non_audio) >= 6)
            else 1
        )

        lane_max_w = 0.0
        cursor_y = 80.0

        if grid_cols > 1:
            rows = math.ceil(len(ordered_non_audio) / grid_cols)
            col_widths = [0.0] * grid_cols
            row_heights = [0.0] * rows
            for idx, it in enumerate(ordered_non_audio):
                c = idx % grid_cols
                r = idx // grid_cols
                col_widths[c] = max(col_widths[c], it["w"])
                row_heights[r] = max(row_heights[r], it["h"])
            col_offsets: list[float] = []
            ox = 0.0
            for c in range(grid_cols):
                col_offsets.append(ox)
                ox += col_widths[c] + COL_GAP_X
            lane_max_w = max(lane_max_w, ox - COL_GAP_X)
            ry = cursor_y
            for r in range(rows):
                for c in range(grid_cols):
                    idx = r * grid_cols + c
                    if idx >= len(ordered_non_audio):
                        break
                    it = ordered_non_audio[idx]
                    updated_positions[str(it["node"]["id"])] = {
                        "x": _js_round(cursor_x + col_offsets[c]),
                        "y": _js_round(ry),
                    }
                ry += row_heights[r] + ROW_GAP_Y
            cursor_y = ry + 16.0
        else:
            for it in ordered_non_audio:
                updated_positions[str(it["node"]["id"])] = {
                    "x": _js_round(cursor_x),
                    "y": _js_round(cursor_y),
                }
                cursor_y += it["h"] + ROW_GAP_Y
                lane_max_w = max(lane_max_w, it["w"])

        for it in ordered_audio:
            updated_positions[str(it["node"]["id"])] = {
                "x": _js_round(cursor_x),
                "y": _js_round(cursor_y),
            }
            cursor_y += it["h"] + ROW_GAP_Y
            lane_max_w = max(lane_max_w, it["w"])

        cursor_x += max(300.0, lane_max_w) + LANE_GAP_X

    next_nodes: list[dict[str, Any]] = []
    for n in nodes:
        nid = str(n["id"])
        n2 = deepcopy(n)
        pos = updated_positions.get(nid)
        if pos is not None:
            n2["position"] = dict(pos)
        if n2.get("type") == "section":
            sz = updated_section_sizes.get(nid)
            if sz is not None:
                data = n2.setdefault("data", {})
                data["expanded_width"] = sz["fullW"]
                data["expanded_height"] = sz["fullH"]
                style = dict(n2.get("style") or {})
                style["width"] = sz["w"]
                style["height"] = sz["h"]
                n2["style"] = style
        next_nodes.append(n2)

    return sort_nodes_parents_first(next_nodes)


def relayout_section(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    section_id: str,
) -> list[dict[str, Any]]:
    """Relayout children inside one section while keeping the section's own position."""
    del edges  # kept in signature for parity with spec
    out = deepcopy(nodes)
    nodes_by_id = {str(n.get("id") or ""): n for n in out}
    sec = nodes_by_id.get(section_id)
    if sec is None or sec.get("type") != "section":
        return sort_nodes_parents_first(out)

    kids = [n for n in out if n.get("parentId") == section_id and n.get("type") != "section"]
    child_pos, size_info = _layout_section_box(sec, kids, nodes_by_id)
    for k in kids:
        pos = child_pos.get(str(k["id"]))
        if pos is not None:
            k["position"] = dict(pos)

    data = sec.setdefault("data", {})
    data["expanded_width"] = size_info["fullW"]
    data["expanded_height"] = size_info["fullH"]
    style = dict(sec.get("style") or {})
    style["width"] = size_info["w"]
    style["height"] = size_info["h"]
    sec["style"] = style
    return sort_nodes_parents_first(out)


def resolve_overlaps(
    nodes: list[dict[str, Any]],
    moved_ids: Iterable[str],
    gap: float = 28.0,
) -> list[dict[str, Any]]:
    """Push overlapping top-level boxes rightwards, cascading only from moved_ids."""
    out = deepcopy(nodes)
    section_ids = {str(n["id"]) for n in out if n.get("type") == "section"}
    top_nodes = [
        n for n in out
        if n.get("type") == "section" or not (n.get("parentId") and str(n.get("parentId")) in section_ids)
    ]
    if len(top_nodes) < 2:
        return sort_nodes_parents_first(out)

    moved_set = {str(x) for x in moved_ids if x}
    boxes: dict[str, list[float]] = {}
    for n in top_nodes:
        nid = str(n["id"])
        x, y = _pos(n)
        w, h = _measure_node(n)
        boxes[nid] = [x, y, w, h]

    dirty = {nid for nid in moved_set if nid in boxes}
    if not dirty:
        dirty = set(boxes.keys())

    actually_moved: set[str] = set()
    max_passes = len(top_nodes) * 4 + 10
    for _ in range(max_passes):
        order = sorted(boxes.keys(), key=lambda nid: (boxes[nid][0], boxes[nid][1], nid))
        changed = False
        for i, aid in enumerate(order):
            a = boxes[aid]
            a_rect = (a[0], a[1], a[2], a[3])
            for bid in order[i + 1:]:
                if aid not in dirty and bid not in dirty:
                    continue
                b = boxes[bid]
                b_rect = (b[0], b[1], b[2], b[3])
                if not _rects_overlap(a_rect, b_rect, gap):
                    continue
                new_x = float(_js_round(a[0] + a[2] + gap))
                if new_x > b[0]:
                    b[0] = new_x
                    dirty.add(bid)
                    actually_moved.add(bid)
                    changed = True
        if not changed:
            break

    by_id = {str(n["id"]): n for n in out}
    for nid in actually_moved:
        b = boxes[nid]
        by_id[nid]["position"] = {"x": _js_round(b[0]), "y": _js_round(b[1])}
    return sort_nodes_parents_first(out)


def _expand_section_to_fit_children(sec: dict[str, Any], kids: list[dict[str, Any]]) -> bool:
    """Grow section bounds if any child extends past its current width/height. Returns True if resized."""
    if not kids:
        return False
    sec_data = sec.setdefault("data", {})
    collapsed = bool(sec_data.get("collapsed"))
    style = dict(sec.get("style") or {})
    cur_w = _num(sec_data.get("expanded_width") if collapsed else style.get("width"), 460.0)
    cur_h = _num(sec_data.get("expanded_height") if collapsed else style.get("height"), 360.0)
    req_w = cur_w
    req_h = cur_h
    for k in kids:
        kx, ky = _pos(k)
        kw, kh = _measure_node(k)
        req_w = max(req_w, kx + kw + SECTION_PAD_X)
        req_h = max(req_h, ky + kh + SECTION_PAD_BOTTOM)
    new_full_w = max(SECTION_MIN_W, _js_round(req_w))
    new_full_h = max(SECTION_MIN_H, _js_round(req_h))
    if new_full_w <= _js_round(cur_w) and new_full_h <= _js_round(cur_h):
        return False
    sec_data["expanded_width"] = new_full_w
    sec_data["expanded_height"] = new_full_h
    style["width"] = SECTION_COLLAPSED_W if collapsed else new_full_w
    style["height"] = SECTION_COLLAPSED_H if collapsed else new_full_h
    sec["style"] = style
    return True


def append_layout(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    new_ids: Iterable[str],
    *,
    pinned_ids: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Incrementally place newly added nodes without disturbing existing layout or explicit positions."""
    new_set = {str(x) for x in new_ids if x}
    pinned_set = {str(x) for x in pinned_ids if x}
    if not nodes:
        return []
    if not new_set:
        return sort_nodes_parents_first(deepcopy(nodes))

    existing_nodes = [n for n in nodes if str(n.get("id") or "") not in new_set]
    if not existing_nodes:
        if not pinned_set:
            return auto_layout(nodes, edges)
        pinned_pos = {
            str(n["id"]): deepcopy(n.get("position") or {"x": 0.0, "y": 0.0})
            for n in nodes if str(n.get("id") or "") in pinned_set
        }
        laid = auto_layout(nodes, edges)
        laid_by_id = {str(n["id"]): n for n in laid}
        for pid_n, ppos in pinned_pos.items():
            if pid_n in laid_by_id:
                laid_by_id[pid_n]["position"] = ppos
        for s in laid:
            if s.get("type") == "section":
                kids = [n for n in laid if n.get("parentId") == s["id"] and n.get("type") != "section"]
                _expand_section_to_fit_children(s, kids)
        return sort_nodes_parents_first(laid)

    out = deepcopy(nodes)
    pinned_pos = {
        str(n["id"]): deepcopy(n.get("position") or {"x": 0.0, "y": 0.0})
        for n in out if str(n.get("id") or "") in pinned_set
    }
    existing_section_ids = {
        str(n["id"]) for n in existing_nodes if n.get("type") == "section"
    }
    new_section_ids = {
        str(n["id"]) for n in out if str(n["id"]) in new_set and n.get("type") == "section"
    }

    # 1) New children added to pre-existing sections:
    #    - Sections receiving unpinned new children are reflowed (preserving any pinned child positions).
    #    - Sections receiving ONLY pinned new children keep existing children untouched and grow bounds if needed.
    reflow_existing_sections: list[str] = []
    grow_only_sections: list[str] = []
    sec_has_unpinned: dict[str, bool] = {}
    for n in out:
        nid = str(n["id"])
        pid = str(n.get("parentId") or "")
        if nid in new_set and pid in existing_section_ids:
            if nid not in pinned_set:
                sec_has_unpinned[pid] = True
            else:
                sec_has_unpinned.setdefault(pid, False)
    for sec_id, has_unpinned in sec_has_unpinned.items():
        if has_unpinned:
            reflow_existing_sections.append(sec_id)
        else:
            grow_only_sections.append(sec_id)

    moved_sections: list[str] = []
    for sec_id in reflow_existing_sections:
        out = relayout_section(out, edges, sec_id)
        by_id_tmp = {str(n["id"]): n for n in out}
        for pnid, ppos in pinned_pos.items():
            pn = by_id_tmp.get(pnid)
            if pn is not None and str(pn.get("parentId") or "") == sec_id:
                pn["position"] = deepcopy(ppos)
        sec_obj = by_id_tmp.get(sec_id)
        if sec_obj is not None:
            kids = [n for n in out if n.get("parentId") == sec_id and n.get("type") != "section"]
            _expand_section_to_fit_children(sec_obj, kids)
        moved_sections.append(sec_id)
    for sec_id in grow_only_sections:
        by_id_tmp = {str(n["id"]): n for n in out}
        sec_obj = by_id_tmp.get(sec_id)
        if sec_obj is not None:
            kids = [n for n in out if n.get("parentId") == sec_id and n.get("type") != "section"]
            if _expand_section_to_fit_children(sec_obj, kids):
                moved_sections.append(sec_id)
    if moved_sections:
        out = resolve_overlaps(out, moved_sections)

    # 2) Pinned new sections: keep their explicit position; lay out their unpinned children inside.
    pinned_new_sections = [sid for sid in new_section_ids if sid in pinned_set]
    for sec_id in pinned_new_sections:
        out = relayout_section(out, edges, sec_id)
        by_id_tmp = {str(n["id"]): n for n in out}
        sec_obj = by_id_tmp.get(sec_id)
        if sec_obj is not None and sec_id in pinned_pos:
            sec_obj["position"] = deepcopy(pinned_pos[sec_id])
        for pnid, ppos in pinned_pos.items():
            pn = by_id_tmp.get(pnid)
            if pn is not None and str(pn.get("parentId") or "") == sec_id:
                pn["position"] = deepcopy(ppos)
        if sec_obj is not None:
            kids = [n for n in out if n.get("parentId") == sec_id and n.get("type") != "section"]
            _expand_section_to_fit_children(sec_obj, kids)

    # 3) Unpinned new top-level nodes/sections (plus children of unpinned new sections): layout as a block to the right.
    unpinned_new_section_ids = new_section_ids - pinned_set
    sub_ids: set[str] = set()
    for n in out:
        nid = str(n["id"])
        pid = str(n.get("parentId") or "")
        if nid in unpinned_new_section_ids:
            sub_ids.add(nid)
        elif pid in unpinned_new_section_ids:
            sub_ids.add(nid)
        elif nid in new_set and nid not in pinned_set and pid not in existing_section_ids and pid not in new_section_ids:
            sub_ids.add(nid)

    if sub_ids:
        sub_nodes = [n for n in out if str(n["id"]) in sub_ids]
        sub_edges = [
            e for e in edges
            if str(e.get("source") or "") in sub_ids and str(e.get("target") or "") in sub_ids
        ]
        laid_sub = auto_layout(sub_nodes, sub_edges)
        laid_by_id = {str(n["id"]): n for n in laid_sub}
        for pnid, ppos in pinned_pos.items():
            if pnid in laid_by_id:
                laid_by_id[pnid]["position"] = deepcopy(ppos)
        for s in laid_sub:
            if s.get("type") == "section":
                kids = [n for n in laid_sub if n.get("parentId") == s["id"] and n.get("type") != "section"]
                _expand_section_to_fit_children(s, kids)

        all_sec_ids = existing_section_ids | new_section_ids
        existing_top = [
            n for n in out
            if str(n["id"]) not in sub_ids
            and not (n.get("parentId") and str(n.get("parentId")) in all_sec_ids)
        ]
        if existing_top:
            max_right = max(_pos(n)[0] + _measure_node(n)[0] for n in existing_top)
            min_top = min(_pos(n)[1] for n in existing_top)
        else:
            max_right = 80.0 - LANE_GAP_X
            min_top = 80.0

        sub_top = [
            n for n in laid_sub
            if n.get("type") == "section" or not (n.get("parentId") and str(n.get("parentId")) in unpinned_new_section_ids)
        ]
        sub_min_x = min((_pos(n)[0] for n in sub_top), default=80.0)
        sub_min_y = min((_pos(n)[1] for n in sub_top), default=80.0)
        dx = _js_round(max_right + LANE_GAP_X - sub_min_x)
        dy = _js_round(min_top - sub_min_y)

        for n in laid_sub:
            if n.get("type") == "section" or not (n.get("parentId") and str(n.get("parentId")) in unpinned_new_section_ids):
                px, py = _pos(n)
                n["position"] = {"x": _js_round(px + dx), "y": _js_round(py + dy)}

        out = [laid_by_id.get(str(n["id"]), n) for n in out]

    return sort_nodes_parents_first(out)


def relayout_nodes(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    target_ids: Iterable[str],
) -> list[dict[str, Any]]:
    """Relayout a specific subset of nodes (and any touched parent sections) in place."""
    tset = {str(x) for x in target_ids if x}
    if not nodes or not tset:
        return sort_nodes_parents_first(deepcopy(nodes))

    out = deepcopy(nodes)
    section_ids = {str(n["id"]) for n in out if n.get("type") == "section"}
    by_id = {str(n["id"]): n for n in out}

    # Include children of any targeted section so sections keep coherent layout
    expanded = set(tset)
    for n in out:
        if str(n.get("parentId") or "") in tset:
            expanded.add(str(n["id"]))

    # Sections that are NOT themselves targeted but have targeted children
    parent_secs: list[str] = []
    seen_ps: set[str] = set()
    for nid in expanded:
        n = by_id.get(nid)
        if not n:
            continue
        pid = str(n.get("parentId") or "")
        if pid in section_ids and pid not in expanded and pid not in seen_ps:
            seen_ps.add(pid)
            parent_secs.append(pid)

    top_sub_ids = {
        nid for nid in expanded
        if nid in by_id
        and (
            by_id[nid].get("type") == "section"
            or str(by_id[nid].get("parentId") or "") in expanded
            or str(by_id[nid].get("parentId") or "") not in section_ids
        )
    }

    moved_top: set[str] = set()
    if top_sub_ids:
        sub_nodes = [n for n in out if str(n["id"]) in top_sub_ids]
        sub_edges = [
            e for e in edges
            if str(e.get("source") or "") in top_sub_ids and str(e.get("target") or "") in top_sub_ids
        ]
        orig_top = [
            n for n in sub_nodes
            if n.get("type") == "section" or str(n.get("parentId") or "") not in top_sub_ids
        ]
        anchor_x = min((_pos(n)[0] for n in orig_top), default=80.0)
        anchor_y = min((_pos(n)[1] for n in orig_top), default=80.0)

        laid_sub = auto_layout(sub_nodes, sub_edges)
        laid_top = [
            n for n in laid_sub
            if n.get("type") == "section" or str(n.get("parentId") or "") not in top_sub_ids
        ]
        sub_min_x = min((_pos(n)[0] for n in laid_top), default=80.0)
        sub_min_y = min((_pos(n)[1] for n in laid_top), default=80.0)
        dx = _js_round(anchor_x - sub_min_x)
        dy = _js_round(anchor_y - sub_min_y)
        for n in laid_top:
            px, py = _pos(n)
            n["position"] = {"x": _js_round(px + dx), "y": _js_round(py + dy)}
            moved_top.add(str(n["id"]))

        laid_by_id = {str(n["id"]): n for n in laid_sub}
        out = [laid_by_id.get(str(n["id"]), n) for n in out]

    for ps in parent_secs:
        out = relayout_section(out, edges, ps)
        moved_top.add(ps)

    if moved_top:
        out = resolve_overlaps(out, moved_top)

    return sort_nodes_parents_first(out)
