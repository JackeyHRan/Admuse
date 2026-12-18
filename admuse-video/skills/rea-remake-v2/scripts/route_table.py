#!/usr/bin/env python3
"""rea-remake v2 路由表：rea-video 逆向结果 → 每镜主画面路由 + 每块叠层路由 → 分发清单。

  python3 route_table.py draft <rea目录>/breakdown.json -o <rea目录>/routes.json [--ref-model sd25]
      # 出草稿（重跑保留已填内容）；1:1 复刻默认 h3，用户点名 sd2.5 时加 --ref-model sd25
  python3 route_table.py check <rea目录>/routes.json                               # 校验，到 0 错误为止
  python3 route_table.py table <rea目录>/routes.json > <rea目录>/route-plan.md      # 路由表 + 分发清单

路由入口与档位从 ../routes/registry.json 读；代码成员、动效分组与时间链由本脚本校验。
"""

import json
import os
import re
import subprocess
import sys
import math
from collections import Counter
from difflib import SequenceMatcher

HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY = json.load(open(os.path.join(HERE, "..", "routes", "registry.json"), encoding="utf-8"))["routes"]
ROUTES = {r["id"]: r for r in REGISTRY}
MAIN_ROUTES = {k for k, r in ROUTES.items() if r.get("main")}
MUSIC_ROUTES = {k for k, r in ROUTES.items() if r.get("music")}   # 配乐：单独一条时间轴轨，不进主画面/叠层
OVERLAY_ROUTES = {k for k, r in ROUTES.items() if r.get("overlay")}
TIERS = {k: r["tiers"] for k, r in ROUTES.items() if r.get("tiers")}   # 有档位的路由（目前只有 code）
SCHEMA = "rea-remake-v2.routes/8"
VOICES = ("native", "tts_broll", "silent")   # 人声通道：画内开口直出 / 画外旁白配音合成 / 无人声
VOICE_LABELS = {"native": "画内开口（视频模型出声）", "tts_broll": "画外旁白（配音合成）", "silent": "无人声"}
FACE_MIN = 0.5   # 镜内人脸占比到这个数才算「有人可看」：够了就裁脸看口型，不够就抽整帧看画面里到底有没有人在说
SIMPLE_STRUCTURES = {"static", "simple_transform", "speech_reveal"}
CODE_SIGNALS = {x for t in TIERS["code"].values() for x in t.get("requires_any") or []}
STRUCTURES = SIMPLE_STRUCTURES | CODE_SIGNALS
GROUPS = {}                                                            # 二选一的路由组：{group: {route_id: route}}
for _k, _r in ROUTES.items():
    if _r.get("group"):
        GROUPS.setdefault(_r["group"], {})[_k] = _r
GENERATED = set(GROUPS.get("generate") or {})   # 交给视频模型的路由：有字有界面的画面不能进
EDIT_ROUTES = {k for k, r in ROUTES.items() if r.get("needs") == "edit_lock"}   # 需要 1:1 复刻模型（edit_models）


def gate(tag, chosen, options, signals, why, errs, edit_block):
    """生成路由组的信号门；edit_block 非空时（没有编辑模型或镜头不能编辑），需要编辑的路由不可选。
    代码档位由子动画结构逐级汇总，不手填。"""
    valid = sorted({x for o in options.values() for x in o.get("requires_any") or []})
    default = next((k for k, o in options.items() if not o.get("requires_any")), None)
    dname = options[default]["name"] if default else "默认项"
    name = options[chosen]["name"]
    if chosen in EDIT_ROUTES and edit_block:
        errs.append(f"{tag} 不能定{name}：{edit_block}；按{dname}做，why 里写明原本命中的信号")
        return
    if not (why or "").strip():
        errs.append(f"{tag} 定{name}要写 why：哪一处、命中哪条判据")
    if not isinstance(signals, list):
        errs.append(f"{tag} signals 要写成列表（可选：{'/'.join(valid)}），没命中写 []")
        return
    bad = [x for x in signals if x not in valid]
    if bad:
        errs.append(f"{tag} signals 里 {bad} 不是判据（可选：{'/'.join(valid)}）")
    need = options[chosen].get("requires_any") or []
    if need and not set(signals) & set(need):
        errs.append(f"{tag} 定{name}，但 signals 没命中 {'/'.join(need)} 里的任何一条：没有直接信号就按{dname}")
    if not need:
        for k, o in options.items():
            hit = sorted(set(signals) & set(o.get("requires_any") or []))
            if k != chosen and hit and not (k in EDIT_ROUTES and edit_block):
                errs.append(f"{tag} signals 命中了{o['name']}的判据 {hit}，要定{o['name']}；没命中就把 signals 清空")

TAXONOMY = {
    "live_action": "实拍", "ai_video": "AI 生成视频", "avatar": "数字人口播",
    "cg_3d": "3D 渲染", "code_render": "代码/模板渲染", "screen_capture": "录屏/截图",
    "still_motion": "静态图推拉", "static_hold": "静帧",
    "anim_2d": "2D 动画", "stop_motion": "定格动画", "film_footage": "影视片段",
}
FLAT = {"code_render", "screen_capture", "still_motion", "static_hold"}   # 字、界面、版式、一张图推拉

# 3D 渲染画面的判据 → 允许的路由（routes/cg3d.md）；多条命中取交集
CG3D = {
    "exact_content": {"code"},
    "procedural": {"code"},
    "static_closeup": {"code", "replica", "ref"},
    "organic": {"replica", "ref"},
    "character": {"replica", "ref"},
    "rigid_motion": {"replica", "ref"},
    "view_material": {"replica", "ref"},
}

# 真实素材再判一次：值 = (中文, 允许的路由, 是否必须列真实输入)
# material（用户原文件原样用）对每一类都开放；证明类和必须本人只能 material
REAL_KINDS = {
    "ui": ("界面截图/录屏", {"code", "material"}, True),
    "product": ("商品图/包装图", {"code", "replica", "ref", "material"}, True),
    "logo": ("Logo/品牌标识", {"code", "material"}, True),
    "data": ("图表/数据/价目", {"code", "material"}, True),
    "photo": ("无字非商品照片", {"code", "material"}, False),
    "footage": ("实拍人物/场景/生活镜", {"replica", "ref", "material"}, False),
    "proof": ("证明类（订单/好评/报告/证书）", {"material"}, True),
    "person": ("必须本人出镜", {"material"}, True),
}
TOOL_REAL = {"screenshot": "ui", "screen_recording": "ui", "product_photo": "product", "logo": "logo",
             "photo": "photo", "photo_or_image": "photo", "real_footage": "footage", "video_clip": "footage"}
CAND_VERDICTS = {"overlay": "叠层（写进 overlays）", "picture": "画面里的，归主画面", "caption": "台词字幕（填 group）"}
CAPTION_ROUTES = {"platform": "画布默认字幕（底部整句）", "code": "代码叠层（位置、字距、底框、入场按原片）"}
SPEECH_MATCH = 0.6     # 画面文字有这么多字落在前后 1 秒的台词里，就是台词字幕


# ---------------------------------------------------------------- draft

def ref_models():
    """1:1 复刻可选模型（由执行器能力表给出）：返回 (全部 id, 默认 id)。"""
    script = os.path.join(HERE, "..", "..", "ad-viral-replicate-v2", "scripts", "prep_reference.py")
    out = subprocess.run([sys.executable, script, "models"], capture_output=True, text=True, check=True).stdout
    rows = json.loads(out).get("models") or []
    return [m["id"] for m in rows], next((m["id"] for m in rows if m.get("default")), None)


def edit_models(model=None):
    """本作业 1:1 复刻用的模型：默认 h3；用户点名 sd2.5 时 draft --ref-model sd25。"""
    ids, default = ref_models()
    pick = model or default
    if pick not in ids:
        raise ValueError(f"1:1 复刻模型 {pick} 不在能力表里（可选：{'/'.join(ids)}）")
    return [pick]


RENDER_SIZES = ('720x1280', '1280x720', '1080x1920', '1920x1080')


def spec_of(src, render_size=None):
    w, h = int(float(src['width'])), int(float(src['height']))
    fps = float(src['fps'])
    if w <= 0 or h <= 0 or not math.isfinite(fps) or fps <= 0:
        raise ValueError('原片宽高和帧率须来自实测；缺失时先补拆解')
    size = render_size or f'{w}x{h}'
    if size not in RENDER_SIZES:
        raise ValueError(f'原片 {w}×{h} 不能直接作为当前成片规格；先向用户确认 '
                         f'{" / ".join(RENDER_SIZES)} 中一种，再 draft --render-size <尺寸>。不自动缩放选择')
    w, h = map(int, size.split('x'))
    return {"width": w, "height": h, "fps": 24}


def suggest(label):
    if label in FLAT:
        return {"route": "code", "why": "主画面是字 / 界面 / 版式 / 一张图推拉"}
    if label == "cg_3d":
        return {"route": None, "why": "3D 渲染：按 routes/cg3d.md 填 cg3d 判据，再在 code / 生成里定"}
    return {"route": "replica", "why": "生成类画面，默认按台词与切点重写；动作或运镜本身是看点时改 ref（原片视频编辑）"}


def tool_real(s):
    out = []
    for it in (s.get("material") or {}).get("items") or []:
        if it.get("real_material") is False:
            continue
        out.append({"kind": it.get("kind"), "kind_zh": it.get("kind_zh", ""),
                    "certain": bool(it.get("real_material")), "suggested_real_kind": TOOL_REAL.get(it.get("kind"))})
    return out


def _norm(text):
    return re.sub(r"[^\w]", "", text or "").lower()


def speech_match(cue, words):
    """画面文字与它前后 1 秒台词的重合比例：高的是把台词打在屏幕上的字幕。"""
    text = _norm(cue.get("text"))
    near = _norm("".join(w["text"] for w in words
                         if w["end"] > (cue.get("t0") or 0) - 1 and w["start"] < (cue.get("t1") or 0) + 1))
    if len(text) < 2 or not near:
        return 0.0
    hit = sum(b.size for b in SequenceMatcher(None, text, near, autojunk=False).get_matching_blocks())
    return round(hit / len(text), 2)


def caption_groups(cues):
    """台词字幕按画面位置分组；同一位置里样式或入场不同的，agent 看图再拆。"""
    groups = {}
    for c in cues:
        g = groups.setdefault(c["band"], {"id": f"K{len(groups) + 1}", "band": c["band"], "look": {}, "entry": {},
                                          "route": None, "why": ""})
        g["look"][c["look"]] = g["look"].get(c["look"], 0) + 1
        g["entry"][c["entry"]] = g["entry"].get(c["entry"], 0) + 1
    return list(groups.values())


def speakers_draft(bd):
    diar = (bd.get("speech") or {}).get("speakers")
    if not diar:
        return {"measured_on": None, "tool": [], "map": {}, "voices": {}, "turns": []}
    return {"measured_on": diar.get("measured_on"),
            "tool": diar.get("speakers") or [],
            "map": {sp["id"]: None for sp in diar.get("speakers") or []},
            "voices": {},
            "turns": [{"start": t["start"], "end": t["end"], "text": t["text"], "tool": t["speaker"],
                       "uncertain": t["uncertain"], "f0_hz": t.get("f0_hz"), "voice": None}
                      for t in diar.get("turns") or []]}


def in_shot(turn, start, end):
    """这句台词算哪镜：按语段中点落在哪镜。"""
    return start <= (turn["start"] + turn["end"]) / 2 < end


def voice_draft(shot, turns):
    """人声通道按句判：这句台词的时刻，画面里有没有人在说它。
    拆解只能给出有没有台词、画面里有没有脸；谁在开口要看图，所以有人脸的镜先记画外旁白。"""
    mine = [t for t in turns if in_shot(t, shot["start"], shot["end"])]
    if not mine:
        return "silent", "拆解在这镜没测到台词"
    first = f"{mine[0]['start']:.2f}s「{mine[0]['text'][:10]}」"
    faces = shot.get("faces") or 0.0
    if faces < FACE_MIN:
        return "tts_broll", f"测到 {len(mine)} 句台词（{first} 起）、镜内测到的人脸占比 {faces:.2f}：先起草成画外旁白，抽帧看完再定"
    return "tts_broll", (f"测到 {len(mine)} 句台词（{first} 起）、镜内有人脸（占比 {faces:.2f}）：逐句抽帧看是不是他在说；"
                         f"没看到人在开口就是画外旁白，都不算画内开口")


def candidates(s, cues):
    """工具认出的盖在主画面上的东西（嵌入素材、画面文字），agent 逐条给 verdict。
    台词字幕已按位置预分组（verdict=caption、group 已填），看图后改错的。"""
    out, n = [], 0
    if s["base"]["label"] not in FLAT:
        for e in s.get("embedded_assets") or []:
            if (e.get("area") or 0) >= 0.85:
                continue
            n += 1
            out.append({"id": f"{s['index']:02d}-c{n}", "source": "embedded_asset", "kind": e.get("kind_zh") or e.get("kind"),
                        "text": e.get("evidence", "")[:80], "window": [s["start"], s["end"]], "bbox": e.get("bbox"),
                        "real": bool(e.get("real_material")), "verdict": None})
    for c in cues:
        n += 1
        spoken = c["speech_match"] >= SPEECH_MATCH
        out.append({"id": f"{s['index']:02d}-c{n}", "source": "text_cue", "kind": c.get("kind_zh") or c.get("kind"),
                    "text": (c.get("text") or "")[:80], "window": [c.get("t0"), c.get("t1")], "bbox": c.get("bbox"),
                    "band": c["band"], "look": c["look"], "entry": c["entry"], "speech_match": c["speech_match"],
                    "real": False, "verdict": "caption" if spoken else None,
                    "group": c["group"] if spoken else None})
    return out


def overlap_share(s0, s1, a0, b0):
    """这段音乐与这镜头的重叠，占两者中较短一段的比例：镜头比段长时，段整段落在这镜里就算它的。"""
    shorter = min(s1 - s0, b0 - a0)
    return max(0.0, min(s1, b0) - max(s0, a0)) / shorter if shorter > 0 else 0.0


# 成片里 BGM 的响度怎么定：拆解量的是原片伴奏本身有多响（中位 dBFS），交付时 BGM 轨先归一到
# level_dbfs，链上还会被抬约 6.5 dB（口播 -10 dBFS 归一与片级响度归一合成）。
# 15 条 -20 档复刻实测该增益 6.6 dB，1 条 -27.7 档复核 6.4 dB。
CHAIN_GAIN_DB = 6.5
LEVEL_LO, LEVEL_HI = -34.0, -18.0


def delivery_level(accompaniment_dbfs):
    """原片伴奏有多响，成片里这条 BGM 就垫多响：扣掉链上增益，压进可用区间。"""
    if accompaniment_dbfs is None:
        return None
    return round(max(LEVEL_LO, min(LEVEL_HI, float(accompaniment_dbfs) - CHAIN_GAIN_DB)), 1)


def loudness_draft(bd):
    """成片响度按原片归一：默认 -7.5 LUFS 会把整片推得比原片响 7–8 dB，BGM 听着就冲。"""
    a = bd.get("audio") or {}
    if not a.get("has_audio"):
        return {"has_audio": False, "source_lufs": None, "target": None}
    lufs = a.get("lufs")
    target = None if lufs is None else max(-24.0, min(-9.0, round(float(lufs), 1)))
    return {"has_audio": True,
            "source_lufs": None if lufs is None else round(float(lufs), 1),
            "target": target}


def music_draft(bd):
    """拆解已经测过配乐：一条铺满整片，速度、调性、电平照测量搬。"""
    a = (bd.get("audio") or {}).get("music") or {}
    key = a.get("key") or {}
    spans = [[float(x[0]), float(x[1])] for x in (a.get("segments") or [])] if a.get("present") else []
    changes = [float(x) for x in (a.get("section_changes") or [])]
    shots = bd.get("shots") or []
    dur = round(float((bd.get("source") or {}).get("duration") or (shots[-1]["end"] if shots else 0)), 3)
    accompaniment = a.get("level_dbfs")
    accompaniment = None if accompaniment is None else round(float(accompaniment), 1)
    level = delivery_level(accompaniment)
    segs = []
    if spans:
        # 一条 BGM 从片头铺到片尾：原片从第几秒起有音乐只作为「有没有铺底」的依据，不作为铺的起点。
        edges = [0.0] + [x for x in changes if 0.0 < x < dur] + [dur]
        members = [f"S{s['index']:02d}" for s in shots if (s["end"] - s["start"]) > 0]
        segs.append({"id": "M01", "window": [0.0, dur], "shots": members,
                     "bpm": a.get("tempo_bpm"), "key": f"{key.get('tonic')} {key.get('mode')}" if key.get("tonic") else "",
                     "sections": [[round(x, 3), round(y, 3)] for x, y in zip(edges, edges[1:])],
                     "level_dbfs": level, "style": "", "why": ""})
    return {
        "measured": {"present": bool(a.get("present")), "ratio": a.get("ratio"),
                     "span_share": a.get("span_share"), "tempo_bpm": a.get("tempo_bpm"),
                     "key": a.get("key"), "no_beat": bool(a.get("no_beat")),
                     "accompaniment_dbfs": accompaniment, "level_dbfs": level,
                     "cuts_on_beat_ratio": (bd.get("audio") or {}).get("cuts_on_beat_ratio"),
                     "cuts_on_beat_chance": (bd.get("audio") or {}).get("cuts_on_beat_chance"),
                     "beat_synced_edit": (bd.get("audio") or {}).get("beat_synced_edit"),
                     "segments": [[round(x, 3), round(y, 3)] for x, y in spans]},
        "segments": segs}


def draft(bd_path, out, ref_model=None, render_size=None):
    bd = json.load(open(bd_path, encoding="utf-8"))
    old = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else None
    if old and old.get("schema") != SCHEMA:
        raise ValueError(f"已有路由表不是 {SCHEMA}：换一个输出路径重新起草")
    words = (bd.get("speech") or {}).get("segments") or []
    cues = []
    for c in (bd.get("packaging") or {}).get("text_cues") or []:
        if c.get("part_of_picture"):
            continue
        cy = (c.get("bbox") or [0, 0.5, 0, 0])[1] + (c.get("bbox") or [0, 0, 0, 0])[3] / 2
        cues.append({**c, "band": c.get("band") or ("top" if cy < 0.22 else "bottom" if cy > 0.70 else "middle"),
                     "look": c.get("style_zh") or "", "entry": (c.get("anim_in") or {}).get("kind_zh") or "未测",
                     "speech_match": speech_match(c, words)})
    groups = caption_groups([c for c in cues if c["speech_match"] >= SPEECH_MATCH])
    gid = {g["band"]: g["id"] for g in groups}
    for c in cues:
        c["group"] = gid.get(c["band"])
    doc = {
        "schema": SCHEMA,
        "breakdown": bd_path,
        "source": {k: bd["source"].get(k) for k in ("path", "width", "height", "fps", "duration")},
        "spec": old['spec'] if old and not render_size else spec_of(bd["source"], render_size),
        "edit_models": edit_models(ref_model),   # 1:1 复刻用的模型：默认 [h3]；用户点名 sd2.5 时 [sd25]
        "captions": {"ocr_step": float(((bd.get("packaging") or {}).get("ocr") or {}).get("step_s") or 0),
                     "groups": groups},   # 台词字幕组：按位置预分，agent 看图拆合并定 route
        "speakers": speakers_draft(bd),       # 说话人：工具声纹簇 → 本片的人（map/voices），短句逐条定
        "music": music_draft(bd),             # 配乐：一条铺满整片的 M01，电平照原片伴奏实测
        "loudness": loudness_draft(bd),       # 成片响度：按原片实测 LUFS 归一，画布写 AudioPlan(loudnorm_i=…)
        "pages": {},      # 合成页：{"C01": {}}；档位由组内子动画推导
        "motion_groups": {},  # 组件/动画依赖分组；成员从 animations[].members 推导
        "shots": [],
    }
    turns = ((bd.get("speech") or {}).get("speakers") or {}).get("turns") or []
    for s in bd["shots"]:
        voice, voice_why = voice_draft(s, turns)
        mine = [c for c in cues if (c.get("shot") == s["index"]) or
                (c.get("shot") is None and s["start"] <= (c.get("t0") or -1) < s["end"])]
        rv = s.get("review") or {}
        doc["shots"].append({
            "id": f"S{s['index']:02d}", "index": s["index"], "start": s["start"], "end": s["end"],
            "label": s["base"]["label"], "label_zh": TAXONOMY.get(s["base"]["label"], s["base"]["label"]),
            "confidence": s["base"]["confidence"],
            "point": (s.get("narrative") or {}).get("point", ""),
            "description": rv.get("description") or "",
            "real": tool_real(s),
            "faces": s.get("faces") or 0.0,   # 拆解量到的人脸占比：决定这镜有没有「谁在说」可看
            # 人声通道：决定这镜的人声从哪来、提示词能不能写开口
            "voice": voice, "voice_why": voice_why, "voice_evidence": [],
            "suggested": suggest(s["base"]["label"]),
            "main": {"route": None, "why": "", "signals": [], "replace": [], "no_replace": False,
                     "product_action": False,
                     "real_kind": None, "inputs": [], "page": None, "elements": [],
                     **({"cg3d": []} if s["base"]["label"] == "cg_3d" else {})},
            "candidates": candidates(s, mine),
            "overlays": [],
        })
    if old:   # 重跑保留 agent 已填的
        doc["pages"] = old.get("pages") or {}
        doc["motion_groups"] = old.get("motion_groups") or {}
        if (old.get("captions") or {}).get("groups"):
            doc["captions"]["groups"] = old["captions"]["groups"]
        prev_mu = old.get("music") or {}
        if prev_mu.get("segments") and len(prev_mu["segments"]) == len(doc["music"]["segments"]):
            filled = {m["id"]: m for m in prev_mu["segments"]}
            for m in doc["music"]["segments"]:
                if m["id"] in filled:
                    m["style"], m["why"] = filled[m["id"]].get("style", ""), filled[m["id"]].get("why", "")
        prev_sp = old.get("speakers") or {}
        if prev_sp.get("turns") and len(prev_sp["turns"]) == len(doc["speakers"]["turns"]):
            doc["speakers"].update({k: prev_sp[k] for k in ("map", "voices", "turns")})
        if not ref_model:
            doc["edit_models"] = old.get("edit_models", doc["edit_models"])
        prev = {s["index"]: s for s in old.get("shots") or []}
        for s in doc["shots"]:
            p = prev.get(s["index"])
            if not p:
                continue
            s["main"] = p.get("main") or s["main"]
            s["voice"], s["voice_why"] = p.get("voice") or s["voice"], p.get("voice_why") or s["voice_why"]
            s["voice_evidence"] = p.get("voice_evidence") or []
            s["overlays"] = p.get("overlays") or []
            pv = {c["id"]: c for c in p.get("candidates") or []}
            for c in s["candidates"]:
                if c["id"] in pv:
                    c["verdict"], c["group"] = pv[c["id"]].get("verdict"), pv[c["id"]].get("group")
    json.dump(doc, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    nc = sum(len(s["candidates"]) for s in doc["shots"])
    ns = sum(c["verdict"] == "caption" for s in doc["shots"] for c in s["candidates"])
    nv = len(doc["speakers"]["tool"])
    print(f"[draft] {len(doc['shots'])} 镜、{nc} 条画面文字候选（{ns} 条预判为台词字幕，分 {len(doc['captions']['groups'])} 组）、"
          f"{nv} 个声纹簇 → {out}")
    if not nv and words:
        print("[draft] 拆解里没有说话人分段：用当前 rea-video 重跑 decompose")
    print(f"[draft] 成片规格 {doc['spec']['width']}×{doc['spec']['height']}@{doc['spec']['fps']}（原片输入保留，最终规格须可渲染）")


# ---------------------------------------------------------------- check

def window_ok(w):
    return (isinstance(w, (list, tuple)) and len(w) == 2
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in w)
            and w[1] > w[0])


def check_real(tag, route, a, tool_items, errs, warns):
    rk = a.get("real_kind")
    if tool_items and not rk:
        kinds = "、".join(dict.fromkeys(i.get("kind_zh") or i.get("kind") or "?" for i in tool_items))
        errs.append(f"{tag} 工具认出真实素材（{kinds}），要填 real_kind（{'/'.join(REAL_KINDS)}），再按它定路由")
        return
    if not rk:
        return
    if rk not in REAL_KINDS:
        errs.append(f"{tag} real_kind 非法：{rk}（{'/'.join(REAL_KINDS)}）")
        return
    zh, allowed, need = REAL_KINDS[rk]
    if route and route not in allowed:
        errs.append(f"{tag} 真实素材是{zh}，只能走 {'/'.join(sorted(allowed))}，现在是 {route}")
        return
    if route == "material" and rk not in ("proof", "person") and not a.get("inputs"):
        errs.append(f"{tag} {zh}原样用要在 inputs 写用户给的原文件，没有原文件就按重建走")
    elif route and need and not a.get("inputs"):
        errs.append(f"{tag} {zh}要在 inputs 列真实输入（商品图 / 品名价格 / logo / 原文件的路径或来源），不让模型编")


REPLACE = {"person": "人物", "product": "商品", "scene": "场景"}


def check_item(tag, a, allowed_routes, label, errs, warns, edit_models):
    """主画面和叠层共用：每项都要定一条路由、生成路由不收有字画面、视频编辑的替换范围、code 页面。"""
    r = a.get("route")
    if not r:
        errs.append(f"{tag} 没定路由：每镜主画面和每块叠层都要填 {'/'.join(sorted(allowed_routes))}")
        return None
    if r not in allowed_routes:
        errs.append(f"{tag} 路由 {r} 不可用（注册表里可用：{'/'.join(sorted(allowed_routes))}）")
        return None
    grp = ROUTES[r].get("group")
    if grp:
        options = {k: o for k, o in GROUPS[grp].items() if k in allowed_routes}
        block = ("没有可用的 1:1 复刻模型" if not edit_models else
                 "这一镜在演示商品动作（看点是商品本身），编辑会原样保留" if a.get("product_action") else
                 "这一镜没有可替换的人 / 商品 / 场景，编辑只能原样留片" if a.get("no_replace") else "")
        gate(tag, r, options, a.get("signals", []), a.get("why"), errs, block)
    elif not (a.get("why") or "").strip():
        warns.append(f"{tag} 缺理由")
    if r in GENERATED and label in FLAT:
        errs.append(f"{tag} {TAXONOMY[label]}有字 / 界面，不能交给视频模型（{r}）：改 code，证明类改 material")
    if a.get("no_replace") and r in EDIT_ROUTES:
        errs.append(f"{tag} 写了 no_replace（镜头里没有可替换的对象），不能走 1:1 复刻：改 replica")
    if a.get("no_replace") and r not in EDIT_ROUTES and a.get("replace"):
        errs.append(f"{tag} no_replace 和 replace 冲突：这一镜没有可替换的对象就清空 replace")
    if r in EDIT_ROUTES:
        rp = a.get("replace")
        if not isinstance(rp, list) or not rp or set(rp) - set(REPLACE) or len(set(rp)) != len(rp):
            errs.append(f"{tag} 1:1 复刻要换出目标内容，replace 要列这一镜里实际要换、且原片里真有的对象"
                        f"（{'/'.join(REPLACE)}，至少一样）；这一镜里没有可替换的对象就走 replica，写 \"no_replace\": true")
    if a.get("product_action"):
        if a.get("signals"):
            errs.append(f"{tag} 标了 product_action（这一镜的主语是商品），signals 要写 []："
                        f"记了 {a.get('signals')} 说明看点在人物动作，商品只是道具——写 false 判 ref")
        if a.get("replace"):
            errs.append(f"{tag} 标了 product_action 又写 replace：演示镜不换出对象、不保原动作，二者互斥")
    check_cg3d(tag, r, a, label, errs)
    if r == "code" and not (a.get("page") or "").strip():
        errs.append(f"{tag} code 要填 page（代码页 id，如 C01）；覆盖同一镜头的代码产出共用一个 page")
    return r


def check_cg3d(tag, route, a, label, errs):
    """3D 渲染画面按画面特点定代码或生成路由；多条判据取交集。"""
    hits = a.get("cg3d")
    if label != "cg_3d":
        return
    if not isinstance(hits, list) or not hits or set(hits) - set(CG3D) or len(set(hits)) != len(hits):
        errs.append(f"{tag} 3D 渲染要填 cg3d：命中的判据列表（{'/'.join(CG3D)}），见 routes/cg3d.md")
        return
    allowed = set.intersection(*(CG3D[h] for h in hits))
    if not allowed:
        errs.append(f"{tag} cg3d {hits} 允许的路由没有交集：这一镜混了几种东西，主画面按主体判，其余拆成叠层")
    elif route not in allowed:
        errs.append(f"{tag} cg3d {hits} 只能走 {'/'.join(sorted(allowed))}，现在是 {route}")


def cg3d_allows_code(m, label):
    """3D 渲染里画面内容完全确定的那类，判据本身就指向 code，不再当“人在画面里”报错。"""
    if label != "cg_3d":
        return False
    hits = m.get("cg3d")
    if not isinstance(hits, list) or not hits or set(hits) - set(CG3D):
        return False
    return "code" in set.intersection(*(CG3D[h] for h in hits))


def code_page_ranges(doc, members):
    """代码页的完整原片镜头覆盖范围；成员窗口只记录元素出现的证据。"""
    shots = doc["shots"]
    ranges = {}
    for page, start, end, _ in members:
        for s in shots:
            if s["end"] <= start or s["start"] >= end:
                continue
            a, b = s["start"], s["end"]
            if page in ranges:
                a, b = min(a, ranges[page][0]), max(b, ranges[page][1])
            ranges[page] = (a, b)
    return ranges


def code_tier(structures):
    """按注册表的要求排序；标准结构不命中精修判据。"""
    hits = set(structures) & CODE_SIGNALS
    eligible = [(key, tier) for key, tier in TIERS["code"].items()
                if not tier.get("requires_any") or hits & set(tier["requires_any"])]
    return max(eligible, key=lambda item: item[1]["rank"])[0]


def covered(window, intervals):
    """连续证据覆盖完整生命周期，包括入场、停留和退场。"""
    cursor = window[0]
    for start, end in sorted(intervals):
        if start > cursor + 1e-3:
            return False
        cursor = max(cursor, end)
    return cursor >= window[1] - 1e-3


def analyze_code(doc, errs):
    """验证元素与视觉证据的归属，再推导子动画、组、页面档位；不写回输入。"""
    elements, used_pages, item_ids = {}, set(), set()
    duration = float(doc.get("source", {}).get("duration") or 0)
    for shot in doc["shots"]:
        items = [(shot["id"], shot.get("main") or {}, [shot["start"], shot["end"]])]
        items += [(o.get("id"), o, o.get("window")) for o in shot.get("overlays") or []]
        for iid, item, span in items:
            if item.get("route") != "code":
                continue
            tag = f"代码成员 {iid}"
            if iid in item_ids:
                errs.append(f"{tag} id 重复")
            item_ids.add(iid)
            page = item.get("page")
            if not isinstance(page, str) or not page.strip():
                errs.append(f"{tag} 要填 page")
                continue
            used_pages.add(page)
            declared = item.get("elements")
            if not isinstance(declared, list) or not declared:
                errs.append(f"{tag} 要在 elements 列出全部可辨认组件，不能只用整块叠层代替元素清单")
                continue
            for element in declared:
                if not isinstance(element, dict) or not isinstance(element.get("id"), str) or not element["id"].strip():
                    errs.append(f"{tag} 每个 elements 成员要有全片唯一 id")
                    continue
                eid, window = element["id"], element.get("window")
                if eid in elements:
                    errs.append(f"元素 {eid} 重复登记；跨镜延续使用同一个元素，不重建实例")
                    continue
                if not (element.get("what") or "").strip():
                    errs.append(f"元素 {eid} 要写 what：可辨认组件是什么")
                if (not window_ok(window) or window[0] < 0 or window[1] > duration + 1e-3
                        or not window_ok(span) or window[0] < span[0] - 1e-3 or window[1] > span[1] + 1e-3):
                    errs.append(f"元素 {eid} window 要是代码成员窗口内的完整原片生命周期；入场、退场不能裁掉")
                    continue
                elements[eid] = {**element, "page": page, "item": iid}

    pages = doc.get("pages")
    if not isinstance(pages, dict):
        errs.append("顶层 pages 要是对象，页面只登记合成身份")
        pages = {}
    for page in sorted(used_pages):
        if not isinstance(pages.get(page), dict):
            errs.append(f"代码页 {page} 没登记：pages 里写 \"{page}\": {{}}")
    for page, meta in pages.items():
        if page not in used_pages:
            errs.append(f"代码页 {page} 没有代码成员，删除空页")
        if not isinstance(meta, dict) or meta:
            errs.append(f"代码页 {page} 只登记空对象；tier/signals/why 由动效组推导，不手填；执行状态与剩余偏差记在 execution.json 的交回记录")

    raw_groups = doc.get("motion_groups")
    if not isinstance(raw_groups, dict):
        errs.append("顶层 motion_groups 要是对象；逐组件看完整生命周期后记录子动画")
        raw_groups = {}
    groups, owners = {}, {}
    cuts = [s["start"] for s in doc["shots"][1:]]
    for gid, raw in raw_groups.items():
        tag = f"动效组 {gid}"
        if not isinstance(raw, dict):
            errs.append(f"{tag} 要记录 basis/relation/end_reason/animations")
            continue
        if set(raw) - {"basis", "relation", "end_reason", "animations"}:
            errs.append(f"{tag} 只记录 basis/relation/end_reason/animations；成员、窗口、档位和信号从子动画推导")
        if raw.get("basis") not in ("component", "dependency"):
            errs.append(f"{tag} basis 要填 component（一个组件）或 dependency（必须一起还原的动画依赖）")
        for field in ("relation", "end_reason"):
            if not (raw.get(field) or "").strip():
                errs.append(f"{tag} 要写 {field}：为何同组、为何到此结束，不能用同页或同镜代替关系")
        animations = raw.get("animations")
        if not isinstance(animations, list) or not animations:
            errs.append(f"{tag} 要记录 animations，包括入场、内部变化/停留和退场的连续帧依据")
            continue
        analyzed, members, intervals = [], set(), {}
        for n, animation in enumerate(animations, 1):
            atag = f"{tag} 子动画 {n}"
            if not isinstance(animation, dict):
                errs.append(f"{atag} 要记录 members/window/structures/evidence/why")
                continue
            if set(animation) - {"members", "window", "structures", "evidence", "why"}:
                errs.append(f"{atag} 只记录 members/window/structures/evidence/why；档位不手填")
            refs = animation.get("members")
            if (not isinstance(refs, list) or not refs or any(not isinstance(e, str) for e in refs)
                    or len(refs) != len(set(refs))):
                errs.append(f"{atag} members 要列不重复的元素 id")
                continue
            unknown = set(refs) - set(elements)
            if unknown:
                errs.append(f"{atag} 引用了未登记元素 {sorted(unknown)}")
            known = set(refs) & set(elements)
            members.update(known)
            window = animation.get("window")
            if not window_ok(window):
                errs.append(f"{atag} window 要填完整动作/停留阶段的原片起止")
                continue
            for eid in known:
                a, b = elements[eid]["window"]
                if window[1] <= a or window[0] >= b:
                    errs.append(f"{atag} 的窗口不包含成员 {eid} 的生命周期")
                intervals.setdefault(eid, []).append((max(a, window[0]), min(b, window[1])))
            structures = animation.get("structures")
            if (not isinstance(structures, list) or not structures
                    or any(not isinstance(x, str) or x not in STRUCTURES for x in structures)
                    or len(structures) != len(set(structures))):
                errs.append(f"{atag} structures 要填已确认的运动结构（{'/'.join(sorted(STRUCTURES))}），证据不清先补看")
                continue
            if "static" in structures and len(structures) > 1:
                errs.append(f"{atag} 静止与运动要分阶段记录，不能同列 static 和运动结构")
            evidence = animation.get("evidence")
            if (not isinstance(evidence, str) or not evidence.strip()
                    or os.path.splitext(evidence)[1].lower() not in (".png", ".jpg", ".jpeg", ".webp")
                    or not os.path.isfile(evidence)):
                errs.append(f"{atag} evidence 要引用已生成的连续帧拼图（工作区根相对路径或绝对路径）")
            if not (animation.get("why") or "").strip():
                errs.append(f"{atag} why 要描述连续帧看见的状态和运动结构，不能只写无信号")
            observed = set(structures)
            if "cut_crossing" in observed and not any(window[0] < cut < window[1] for cut in cuts):
                errs.append(f"{atag} 声称跨切点，但窗口内没有原片切点，核实实际连续运动范围")
            # 子动画窗口是一段连续运动；普通随词显隐不作为跨镜运动。
            if observed - {"static", "speech_reveal"} and any(window[0] < cut < window[1] for cut in cuts):
                observed.add("cut_crossing")
            analyzed.append({**animation, "signals": sorted(observed & CODE_SIGNALS), "tier": code_tier(observed)})
        if not members:
            errs.append(f"{tag} 没有有效元素成员")
            continue
        member_pages = {elements[eid]["page"] for eid in members}
        if len(member_pages) != 1:
            errs.append(f"{tag} 的元素跨合成页 {sorted(member_pages)}，同一组件/动画依赖要在同页还原")
            continue
        window = [min(elements[e]["window"][0] for e in members), max(elements[e]["window"][1] for e in members)]
        for animation in analyzed:
            a, b = animation["window"]
            if a < window[0] - 1e-3 or b > window[1] + 1e-3:
                errs.append(f"{tag} 子动画窗口超出成员生命周期；先补全元素 window，不用合页长度扩窗口")
        if not covered(window, [a["window"] for a in analyzed]):
            errs.append(f"{tag} 连续帧记录没覆盖完整生命周期 {window}，补看入场、停留、退场及中间缺口")
        for eid in members:
            if eid in owners:
                errs.append(f"元素 {eid} 同时属于 {owners[eid]} 和 {gid}；一个元素的完整生命周期只归一个组")
            owners[eid] = gid
            if not covered(elements[eid]["window"], intervals.get(eid, [])):
                errs.append(f"元素 {eid} 的子动画记录漏了生命周期阶段，不能把复杂入场或退场拆出去")
        if not analyzed:
            continue
        tier = max((a["tier"] for a in analyzed), key=lambda t: TIERS["code"][t]["rank"])
        groups[gid] = {**raw, "members": sorted(members), "page": next(iter(member_pages)), "window": window,
                       "animations": analyzed, "tier": tier,
                       "signals": sorted({x for a in analyzed for x in a["signals"]})}
    missing = set(elements) - set(owners)
    if missing:
        errs.append(f"代码元素未归动效组：{'、'.join(sorted(missing))}")
    summaries = {}
    for page in sorted(used_pages):
        mine = {gid: g for gid, g in groups.items() if g["page"] == page}
        if not mine:
            errs.append(f"代码页 {page} 缺完整动效组依据，不能默认标准档")
            continue
        tier = max((g["tier"] for g in mine.values()), key=lambda t: TIERS["code"][t]["rank"])
        summaries[page] = {"tier": tier, "groups": list(mine),
                           "signals": sorted({x for g in mine.values() for x in g["signals"]})}
    return groups, summaries


def check_captions(doc, errs):
    """台词字幕按组定路由：底部整句白字走平台字幕，其他位置、字距、底框、入场的走代码叠层，
    且该组每一句都在某条代码叠层的窗口里。"""
    cap = doc.get("captions") or {}
    groups = cap.get("groups")
    if not isinstance(groups, list):
        errs.append("captions.groups 要是列表：用 draft 起草")
        return
    by_id = {}
    for g in groups:
        gid = g.get("id")
        if not gid or gid in by_id:
            errs.append(f"字幕组 id 缺失或重复：{gid}")
            continue
        by_id[gid] = g
        if g.get("route") not in CAPTION_ROUTES:
            errs.append(f"字幕组 {gid}（{g.get('band')}）要定 route："
                        + "、".join(f"{k}（{v}）" for k, v in CAPTION_ROUTES.items()))
        if not (g.get("why") or "").strip():
            errs.append(f"字幕组 {gid} 要写 why：看图看到的位置、字号字距、底框、入场")
        if g.get("route") == "platform" and g.get("band") != "bottom":
            errs.append(f"字幕组 {gid} 在画面{g.get('band')}，平台字幕只出在底部：按原片位置走 code")
    if sum(g.get("route") == "platform" for g in by_id.values()) > 1:
        errs.append("平台字幕只有一种样式：只能有一个字幕组走 platform，其余样式各自走 code")
    members = {gid: [] for gid in by_id}
    for s in doc["shots"]:
        for c in s.get("candidates") or []:
            if c.get("verdict") != "caption":
                continue
            if c.get("group") not in by_id:
                errs.append(f"{s['id']} 候选 {c['id']}「{(c.get('text') or '')[:16]}」判成台词字幕，group 要填字幕组 id"
                            f"（{'/'.join(by_id) or '先在 captions.groups 建组'}）")
                continue
            members[c["group"]].append(c)
    overlays = [(s["id"], o) for s in doc["shots"] for o in s.get("overlays") or []]
    for gid, g in by_id.items():
        if not members[gid]:
            errs.append(f"字幕组 {gid} 没有成员：删掉空组")
            continue
        if g.get("route") != "code":
            continue
        mine = [o for _, o in overlays if o.get("caption") == gid]
        if not mine:
            errs.append(f"字幕组 {gid} 走 code，但没有 caption: \"{gid}\" 的代码叠层把它做出来")
            continue
        bad = [o.get("id") for o in mine if o.get("route") != "code"]
        if bad:
            errs.append(f"字幕组 {gid} 的叠层 {bad} 要走 code")
        spans = [o["window"] for o in mine if window_ok(o.get("window"))]
        for c in members[gid]:
            w = c.get("window") or [None, None]
            mid = (w[0] + w[1]) / 2 if window_ok(w) else None
            if mid is None or not any(a - 1e-3 <= mid <= b + 1e-3 for a, b in spans):
                errs.append(f"字幕组 {gid} 的「{(c.get('text') or '')[:16]}」（{w[0]}s）不在任何 caption: \"{gid}\" "
                            "叠层窗口里：叠层窗口要覆盖这一组的每一句")
    for _, o in overlays:
        if o.get("caption") and o.get("caption") not in by_id:
            errs.append(f"叠层 {o.get('id')} 的 caption 要填字幕组 id，现在是 {o.get('caption')!r}")


def turn_voice(sp, turn):
    return turn.get("voice") or (sp.get("map") or {}).get(turn.get("tool"))


def check_speakers(doc, errs, warns):
    """说话人：工具声纹簇映射到本片的人；声纹判不准的短语段逐条定；每个人写清依据。"""
    sp = doc.get("speakers")
    if not isinstance(sp, dict) or not isinstance(sp.get("turns"), list):
        errs.append("speakers 要是对象：用当前 rea-video 拆解后 draft 起草")
        return
    voices = sp.get("voices") or {}
    for key, v in voices.items():
        if not isinstance(v, dict) or not (v.get("what") or "").strip() or not (v.get("why") or "").strip():
            errs.append(f"说话人 {key} 要写 what（谁、音色音高语速）和 why（声纹相似度、音高、字幕样式等依据）")
    for tool, key in (sp.get("map") or {}).items():
        if key not in voices:
            errs.append(f"声纹簇 {tool} 要映射到 speakers.voices 里的人（同一人被分成几簇时映射到同一个）")
    for t in sp["turns"]:
        key = turn_voice(sp, t)
        if t.get("uncertain") and not t.get("voice"):
            errs.append(f"语段 {t['start']:.2f}s「{t['text'][:12]}」声纹判不准，voice 要逐条填：看它的字幕属于哪组、上下文谁在说")
        elif key not in voices:
            errs.append(f"语段 {t['start']:.2f}s「{t['text'][:12]}」的说话人 {key!r} 不在 speakers.voices 里")
    # 字幕组与说话人交叉核对：同一时刻的字幕组换了，说话人往往也换了
    groups = {}
    for s in doc["shots"]:
        for c in s.get("candidates") or []:
            if c.get("verdict") == "caption" and c.get("group") and window_ok(c.get("window")):
                groups.setdefault(c["group"], []).append(c["window"])
    for t in sp["turns"]:
        mid = (t["start"] + t["end"]) / 2
        hit = sorted({g for g, ws in groups.items() if any(a - .2 <= mid <= b + .2 for a, b in ws)})
        t["caption_groups"] = hit
    table = {}
    for t in sp["turns"]:
        for g in t["caption_groups"]:
            table.setdefault(g, {}).setdefault(turn_voice(sp, t), []).append(t)
    for g, by in table.items():
        if len(by) > 1:
            main = max(by, key=lambda k: len(by[k]))
            for k, ts in by.items():
                if k != main:
                    where = "、".join(f"{x['start']:.1f}s「{x['text'][:8]}」" for x in ts)
                    warns.append(f"字幕组 {g} 主要是 {main} 在说，但 {where} 判给了 {k}：核实是换人还是同一样式")


def measured_turns(doc, start, end):
    sp = doc.get("speakers") or {}
    return [t for t in sp.get("turns") or [] if in_shot(t, start, end)]


def check_voice(doc, errs):
    """人声通道：拆解测到的台词必须有人接住，静音镜不能把台词丢掉，有人脸的镜要逐句看过再定。"""
    for s in doc["shots"]:
        tag = f"{s['id']} 人声"
        v = s.get("voice")
        if v not in VOICES:
            errs.append(f"{tag} 要写通道：{'/'.join(VOICES)}（画内开口 native、画外旁白 tts_broll、无人声 silent）")
            continue
        if not (s.get("voice_why") or "").strip():
            errs.append(f"{tag} 定{VOICE_LABELS[v]}要写 why：这镜哪几秒有台词、画面里有没有人脸")
        turns = measured_turns(doc, s["start"], s["end"])
        if v == "silent" and turns:
            where = "、".join(f"{t['start']:.2f}s「{t['text'][:8]}」" for t in turns[:3])
            errs.append(f"{tag} 定{VOICE_LABELS[v]}，但拆解在这镜测到 {len(turns)} 句台词（{where}）："
                        f"台词会整段丢掉；画内开口写 native，画外旁白写 tts_broll")
        if v != "silent" and not turns:
            errs.append(f"{tag} 定{VOICE_LABELS[v]}，但拆解在这镜没测到台词：模型会自己编人声；"
                        f"这镜没有人声就写 silent")
        if v == "silent" or not turns:
            continue
        faces = s.get("faces") or 0.0
        held = [p for p in s.get("voice_evidence") or [] if isinstance(p, str) and p.strip()]
        got = {os.path.splitext(os.path.basename(p))[0] for p in held}
        missing = [f"{s['id']}-{i}" for i in range(1, len(turns) + 1) if f"{s['id']}-{i}" not in got]
        if missing:
            how = "每句 3 帧裁到人脸" if faces >= FACE_MIN else "每句 3 帧（镜内没人脸就抽整帧）"
            errs.append(f"{tag} 有 {len(turns)} 句台词，要逐句抽帧看是不是他在说：缺 "
                        f"{'、'.join(missing[:3])}{'…' if len(missing) > 3 else ''}（{how}，落 rea/voice/，"
                        f"路径记进 voice_evidence）")
            continue
        gone = next((p for p in held if not os.path.isfile(p)), None)
        if gone:
            errs.append(f"{tag} voice_evidence 引用的帧找不到：{gone}（工作区根相对或绝对路径）")


def voices_in(doc, start, end):
    sp = doc.get("speakers") or {}
    return sorted({turn_voice(sp, t) for t in sp.get("turns") or []
                   if in_shot(t, start, end) and turn_voice(sp, t)})


def check_loudness(doc, errs):
    """成片响度按原片归一；默认 -7.5 LUFS 会把整片推得比原片响 7–8 dB。"""
    lo = doc.get("loudness")
    if not isinstance(lo, dict) or "has_audio" not in lo:
        errs.append("缺 loudness：用当前 rea-video 拆解后重新 draft（成片响度按原片实测 LUFS 归一）")
        return
    if not lo["has_audio"]:
        if lo.get("target") is not None:
            errs.append("原片没有音轨，loudness.target 要留空：成片也不该有声音")
        return
    target = lo.get("target")
    if target is None:
        errs.append("原片有音轨但没量到响度：重跑拆解（成片响度按原片实测 LUFS 归一），不自己拍一个值")
    elif not -24 <= float(target) <= -9:
        errs.append(f"loudness.target={target} 越界：成片响度只能在 -24～-9 LUFS 之间")


def check_music(doc, errs):
    """配乐的测量依据来自拆解：一条铺满、速度调性电平都不能另编；分发一条 BgmCue。"""
    mu = doc.get("music")
    if not isinstance(mu, dict):
        errs.append("缺 music 块：用当前 rea-video 拆解后重新 draft，配乐按测量生成")
        return
    measured = mu.get("measured") or {}
    segs = mu.get("segments")
    if not isinstance(segs, list):
        errs.append("music.segments 要写成列表：没有配乐写 []")
        return
    present = bool(measured.get("present"))
    if present and not segs:
        errs.append("拆解测到本片有配乐，music.segments 不能为空：写一条铺满整片的段，BPM、调性与电平照测量写")
        return
    if present and len(segs) > 1:
        errs.append(f"music.segments 写了 {len(segs)} 段：配乐只写一条铺满整片（M01 一个），"
                    "按原片有声区间的首尾铺满，中间的口播、音效停顿不切段")
        return
    if not present and segs:
        errs.append("拆解没测到配乐，不要凭空加音乐段；要加先说明依据并改拆解")
        return
    dur = float((doc.get("source") or {}).get("duration") or 0)
    shots = {s["id"]: s for s in doc["shots"]}
    order = [s["id"] for s in doc["shots"]]
    used, seen = {}, set()
    for m in segs:
        sid = m.get("id") or "?"
        tag = f"配乐 {sid}"
        if sid in seen:
            errs.append(f"{tag} 编号重复")
        seen.add(sid)
        w = m.get("window")
        if not window_ok(w):
            errs.append(f"{tag} window 要写 [起, 止] 原片秒数")
            continue
        a, b = float(w[0]), float(w[1])
        if abs(a) > .05 or abs(b - dur) > .05:
            errs.append(f"{tag} 窗口要覆盖整片 0–{dur:.2f}s（写 {a:.2f}–{b:.2f}s）：一条 BGM 从片头铺到片尾，"
                        "原片从第几秒起有音乐不作为起点")
        members = m.get("shots")
        if not isinstance(members, list) or not members:
            errs.append(f"{tag} shots 要列出这条配乐覆盖的原片镜头")
            continue
        if members != order:
            errs.append(f"{tag} shots 要列出全部镜头（{'、'.join(order)}）：一条 BGM 铺满整片，没有段外镜头")
            continue
        missing = [x for x in members if x not in shots]
        if missing:
            errs.append(f"{tag} shots 里的 {missing} 不在本片镜头中")
            continue
        pos = [order.index(x) for x in members]
        if pos != list(range(pos[0], pos[0] + len(pos))):
            errs.append(f"{tag} shots 要按原片顺序连续列出（中间跨了别的镜头就把它们也列上）")
        for x in members:
            s0 = shots[x]
            cover = overlap_share(s0["start"], s0["end"], a, b)
            if cover < 0.5:
                errs.append(f"{tag} 里的 {x} 与本段只有 {cover:.0%} 重叠：成员按这段音乐与该镜头的重叠过半算")
            if x in used:
                errs.append(f"{tag} 和 {used[x]} 都列了镜头 {x}：一段配乐只归一个段")
            used[x] = sid
        bpm = m.get("bpm")
        want_bpm = measured.get("tempo_bpm")
        if want_bpm is None:
            if bpm is not None:
                errs.append(f"{tag} 拆解没测到速度（无节拍）：bpm 写 null，不自己填")
        elif bpm is None or abs(float(bpm) - float(want_bpm)) > 3:
            errs.append(f"{tag} bpm 要照拆解测量写 {want_bpm}（±3）：这条 BGM 的速度照原片伴奏实测")
        mine = (m.get("key") or "").strip()
        got = measured.get("key") or {}
        want_key = " ".join(x for x in (got.get("tonic"), got.get("mode")) if x)
        if want_key and mine.lower() != want_key.lower():
            errs.append(f"{tag} key 要照拆解测量写 {want_key}：调性也是测量值，不自己选")
        accomp = measured.get("accompaniment_dbfs")
        if accomp is None:
            errs.append(f"{tag} 拆解没量到原片伴奏电平：重跑拆解再 draft，不自己拍一个值")
        else:
            want_lv = delivery_level(accomp)
            lv = m.get("level_dbfs")
            if lv is None or abs(float(lv) - float(want_lv)) > .5:
                errs.append(f"{tag} level_dbfs 要写 {want_lv}（原片伴奏 {accomp} dBFS 扣掉链上 "
                            f"{CHAIN_GAIN_DB:g} dB）：这一条按原片响度垫，不写全批统一的固定值")
        style = (m.get("style") or "").strip()
        if not style:
            errs.append(f"{tag} style 要写实际风格：曲风、编制、节奏型与段落，写法见 routes/bgm.md")
        if not (m.get("why") or "").strip():
            errs.append(f"{tag} why 要写依据：哪几秒连续配乐、测到的 BPM/踩拍率、画面与品类给的调性")
        secs = m.get("sections")
        if secs is not None:
            flat = [float(x) for pair in secs for x in pair]
            if not secs or any(len(pair) != 2 for pair in secs) or flat != sorted(flat):
                errs.append(f"{tag} sections 要写成递增的 [起, 止] 对，来自拆解的段落变化")
            elif abs(flat[0] - a) > .15 or abs(flat[-1] - b) > .15:
                errs.append(f"{tag} sections 要首尾对齐本段窗口 {a:.2f}–{b:.2f}s")


def evidence_guard(doc, errs, warns):
    """证据只读：分类与镜头窗口沿用拆解产物，改了就无法再拿它当依据；理由不许整片复用。"""
    path = doc.get("breakdown")
    if not (isinstance(path, str) and path.strip()):
        warns.append("没记拆解产物路径（breakdown），分类是否被改写无从核对")
    elif not os.path.isfile(path):
        warns.append(f"拆解产物 {path} 找不到，分类是否被改写无从核对")
    else:
        try:
            bd = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError) as exc:
            warns.append(f"拆解产物 {path} 读不出来（{exc}），分类是否被改写无从核对")
            bd = None
        tool = {f"S{s['index']:02d}": s for s in (bd or {}).get("shots") or []}
        for s in doc["shots"]:
            t = tool.get(s["id"])
            if not t:
                continue
            want = (t.get("base") or {}).get("label")
            if want and s.get("label") != want:
                errs.append(f"{s['id']} 分类不能改：拆解量到的是{TAXONOMY.get(want, want)}，路由表写成"
                            f"{TAXONOMY.get(s.get('label'), s.get('label'))}；分类只作证据引用，不同意就看图并说明原片哪里看错")
            if abs(t["start"] - s["start"]) > 0.02 or abs(t["end"] - s["end"]) > 0.02:
                warns.append(f"{s['id']} 窗口和拆解不一致（拆解 {t['start']:.2f}–{t['end']:.2f}s，"
                             f"路由表 {s['start']:.2f}–{s['end']:.2f}s）")
    reasons = Counter(((s.get("main") or {}).get("why") or "").strip() for s in doc["shots"])
    for why, n in reasons.most_common(3):
        if n >= 3 and why:
            warns.append(f"{n} 镜用了同一句理由（「{why[:26]}…」）：逐镜对着画面写，整片复用等于没判")


def validate(doc):
    """检查与分发共用同一份契约，返回局部分析和页面汇总。"""
    errs, warns = [], []
    if doc.get("schema") != SCHEMA:
        errs.append(f"schema 要填 {SCHEMA}，用 draft 起草")
    code_spans = []   # (page, t0, t1, tag)
    cursor, ids = 0.0, set()
    for shot in doc["shots"]:
        if not window_ok([shot["start"], shot["end"]]) or abs(shot["start"] - cursor) > 1e-3:
            errs.append(f"{shot['id']} 原片镜头范围要连续覆盖，包括短转场和片尾")
        cursor = shot["end"]
        for iid in [shot["id"]] + [o.get("id") for o in shot.get("overlays") or []]:
            if iid in ids:
                errs.append(f"路由成员 id {iid} 重复")
            ids.add(iid)
    if not doc["shots"] or abs(cursor - float(doc.get("source", {}).get("duration") or 0)) > 1e-3:
        errs.append("路由镜头必须覆盖完整原片，包括短转场和片尾")

    check_captions(doc, errs)
    check_speakers(doc, errs, warns)
    check_voice(doc, errs)
    check_music(doc, errs)
    check_loudness(doc, errs)
    evidence_guard(doc, errs, warns)

    edit = doc.get("edit_models")
    if not isinstance(edit, list):
        errs.append("edit_models 要是列表：draft 默认填 [h3]，用户点名 sd2.5 时 --ref-model sd25")
        edit = []
    elif len(edit) > 1:
        errs.append(f"edit_models 只写本作业实际用的一个模型（默认 h3，用户点名 sd2.5 才写 sd25），现在是 {edit}")

    for s in doc["shots"]:
        sid, span, label, m = s["id"], (s["start"], s["end"]), s["label"], s.get("main") or {}
        tag = f"{sid} 主画面"
        if m.get("route") == "code" and label not in FLAT and not cg3d_allows_code(m, label):
            errs.append(f"{tag} 主画面是{TAXONOMY.get(label, label)}，镜头路由只描述主画面：人在画面里就判 replica / ref，"
                        "盖在上面的字和界面写进 overlays 走 code")
        r = check_item(tag, m, MAIN_ROUTES, label, errs, warns, edit)
        check_real(tag, r, m, s.get("real") or [], errs, warns)
        if r == "code" and m.get("page"):
            code_spans.append((m.get("page"), span[0], span[1], tag))

        cands = {c["id"]: c for c in s.get("candidates") or []}
        used = set()
        for i, o in enumerate(s.get("overlays") or []):
            otag = f"{sid} 叠层 {o.get('id') or i + 1}"
            if not o.get("id"):
                errs.append(f"{otag} 缺 id（如 {sid}-o{i + 1}）")
            if o.get("label") not in TAXONOMY:
                errs.append(f"{otag} label 要填 11 类之一（这块本身是怎么做出来的）")
            if not (o.get("what") or "").strip():
                warns.append(f"{otag} what 写一句是什么（「右上角私信卡片逐字打出」）")
            w = o.get("window")
            if not window_ok(w):
                errs.append(f"{otag} window: [起, 止] 要填（原片秒）")
                w = None
            elif w[1] <= span[0] or w[0] >= span[1]:
                errs.append(f"{otag} 窗口 {w} 不在本镜 {span[0]:.2f}–{span[1]:.2f} 里（跨镜的叠层挂在开始那一镜）")
            for cid in o.get("from") or []:
                if cid not in cands:
                    errs.append(f"{otag} from 里的 {cid} 不是本镜候选")
                used.add(cid)
            r = check_item(otag, o, OVERLAY_ROUTES, o.get("label"), errs, warns, edit)
            real = [{"kind_zh": cands[c]["kind"]} for c in o.get("from") or [] if c in cands and cands[c].get("real")]
            check_real(otag, r, o, real, errs, warns)
            if r == "code" and w and o.get("page"):
                code_spans.append((o.get("page"), w[0], w[1], otag))
        for c in cands.values():
            v = c.get("verdict")
            if v not in CAND_VERDICTS:
                errs.append(f"{sid} 候选 {c['id']}（{c['kind']}「{c['text'][:20]}」）没判：verdict 填 {'/'.join(CAND_VERDICTS)}")
            elif v != "caption" and c.get("group"):
                errs.append(f"{sid} 候选 {c['id']} 不是台词字幕，group 清空")
            elif v == "overlay" and c["id"] not in used:
                errs.append(f"{sid} 候选 {c['id']} 判成叠层，但没有哪条 overlays 的 from 收它")

    groups, summaries = analyze_code(doc, errs)

    page_ranges = sorted(code_page_ranges(doc, code_spans).items(), key=lambda x: x[1][0])
    for i, (page_a, (a0, a1)) in enumerate(page_ranges):
        for page_b, (b0, b1) in page_ranges[i + 1:]:
            if b0 >= a1 - 1e-3:
                break
            errs.append(f"代码页覆盖完整镜头时重叠：{page_a}（{a0:.2f}–{a1:.2f}s）和 "
                        f"{page_b}（{b0:.2f}–{b1:.2f}s），要共用一个 page；分组规则见 routes/code.md「页面」")

    return errs, warns, groups, summaries


def check(path):
    doc = json.load(open(path, encoding="utf-8"))
    errs, warns, _, _ = validate(doc)
    print(f"镜头 {len(doc['shots'])}｜错误 {len(errs)}｜提醒 {len(warns)}")
    for e in errs:
        print("  ✗", e)
    for w in warns:
        print("  !", w)
    return 1 if errs else 0


# ---------------------------------------------------------------- table

def cell_real(a):
    rk = a.get("real_kind")
    return REAL_KINDS[rk][0] if rk in REAL_KINDS else "—"


def cell_route(a, page_summaries):
    r = a.get("route")
    if not r:
        return "未判"
    t = ROUTES.get(r, {}).get("name", r)
    if a.get("cg3d"):
        t += f"［3D：{'/'.join(a['cg3d'])}］"
    if r in EDIT_ROUTES:
        t += f"（换{'、'.join(REPLACE.get(x, x) for x in a.get('replace') or [])}｜{'/'.join(a.get('signals') or [])}）"
    elif a.get("no_replace"):
        t += "（无可替换对象）"
    if r == "code":
        meta = (page_summaries.get(a.get("page")) or {})
        tier = ((TIERS.get("code") or {}).get(meta.get("tier")) or {}).get("name", "未定档")
        t += f" → {a.get('page')}（{tier}）"
    return t


def cap_note(item):
    return f"（字幕组 {item['caption']}）" if item.get("caption") else ""


def print_voices_and_captions(doc):
    sp = doc.get("speakers") or {}
    voices = sp.get("voices") or {}
    print("## 说话人\n")
    print("| 说话人 | 是谁 | 依据 | 原片语段 |")
    print("|---|---|---|---|")
    for key, v in voices.items():
        mine = [t for t in sp.get("turns") or [] if turn_voice(sp, t) == key]
        spans, cur = [], None
        for t in mine:
            if cur and t["start"] - cur[1] < 3:
                cur[1] = t["end"]
            else:
                cur = [t["start"], t["end"]]
                spans.append(cur)
        print(f"| {key} | {v.get('what', '')} | {v.get('why', '')} | {'、'.join(f'{a:.1f}–{b:.1f}' for a, b in spans)} |")
    print("\n## 人声通道\n")
    print("| 通道 | 镜头 | 依据 | 逐句帧证据 |")
    print("|---|---|---|---|")
    for s in doc["shots"]:
        v = s.get("voice")
        shots = "、".join(os.path.basename(p) for p in s.get("voice_evidence") or [])
        print(f"| {VOICE_LABELS.get(v, '未定')} | {s['id']} | {s.get('voice_why') or ''} | {shots or '—'} |")
    print("\n## 台词字幕组\n")
    print("| 组 | 位置 | 样式 | 入场 | 句数 | 说话人 | 路由 | 依据 |")
    print("|---|---|---|---|---|---|---|---|")
    for g in (doc.get("captions") or {}).get("groups") or []:
        mine = [c for s in doc["shots"] for c in s.get("candidates") or []
                if c.get("verdict") == "caption" and c.get("group") == g["id"]]
        who = sorted({v for t in sp.get("turns") or [] if g["id"] in t.get("caption_groups", [])
                      for v in [turn_voice(sp, t)] if v})
        look = "；".join(k for k in g.get("look") or {})[:40]
        entry = "、".join(k for k in g.get("entry") or {})
        print(f"| {g['id']} | {g.get('band')} | {look} | {entry} | {len(mine)} | {'、'.join(who) or '—'} | "
              f"{CAPTION_ROUTES.get(g.get('route'), '未判')} | {g.get('why', '')} |")
    print()


def print_music(doc):
    mu = doc.get("music") or {}
    segs = mu.get("segments") or []
    me = mu.get("measured") or {}
    if not segs:
        print("\n## 配乐（music）：本片没有配乐，成片不垫 BGM，也不加原片没有的音乐\n")
        return
    print(f"\n## 配乐（music）→ {ROUTES['bgm']['executor']}：一条铺满整片\n")
    print(f"插槽说明：`{ROUTES['bgm']['doc']}` ｜ 交回：{ROUTES['bgm']['delivers']}\n")
    beat = me.get("cuts_on_beat_ratio")
    print(f"拆解测量：伴奏覆盖 {me.get('span_share')}｜原片伴奏 {me.get('accompaniment_dbfs')} dBFS"
          f"（成片垫 {me.get('level_dbfs')}）｜速度 {me.get('tempo_bpm')}｜踩拍率 "
          f"{beat if beat is not None else '—'}（随机 {me.get('cuts_on_beat_chance') if me.get('cuts_on_beat_chance') is not None else '—'}）\n")
    print("| 段 | 原片窗口 | 覆盖镜头 | BPM/调性 | 电平 | 段落 | 风格 | 理由 |")
    print("|---|---|---|---|---|---|---|---|")
    for m in segs:
        secs = "、".join(f"{x[0]:.2f}–{x[1]:.2f}" for x in (m.get("sections") or [])) or "—"
        print(f"| {m['id']} | {m['window'][0]:.2f}–{m['window'][1]:.2f} | {'、'.join(m.get('shots') or [])} "
              f"| {m.get('bpm') or '—'} {m.get('key') or ''} | {m.get('level_dbfs') or '—'} dBFS "
              f"| {secs} | {m.get('style') or ''} | {m.get('why') or ''} |")


def table(path):
    doc = json.load(open(path, encoding="utf-8"))
    errors, _, groups, summaries = validate(doc)
    if errors:
        for error in errors:
            print("  ✗", error)
        return 1
    sp = doc["spec"]
    print(f"# 路由表\n\n原片 {doc['source'].get('width')}×{doc['source'].get('height')}，"
          f"{float(doc['source'].get('duration') or 0):.1f}s ｜ 成片 {sp['width']}×{sp['height']}@{sp['fps']}"
          f" ｜ 1:1 复刻模型：{'、'.join(doc.get('edit_models') or []) or '无（1:1 复刻不可用）'}\n")
    print_voices_and_captions(doc)
    print("| 镜头 | 原片时间 | 层 | 人声 | 画面是什么 | 真实素材 | 路由 | 理由 | 真实输入 |")
    print("|---|---|---|---|---|---|---|---|---|")
    by_route, pages, inputs = {}, {}, []
    for s in doc["shots"]:
        m = s.get("main") or {}
        who = "、".join(voices_in(doc, s["start"], s["end"])) or "—"
        print(f"| {s['id']} | {s['start']:.2f}–{s['end']:.2f} | 主画面（{who}） | {VOICE_LABELS.get(s.get('voice'), '未定')} | {s['label_zh']}：{(s.get('point') or s.get('description') or '')[:40]} "
              f"| {cell_real(m)} | {cell_route(m, summaries)} | {m.get('why') or ''} | {'；'.join(m.get('inputs') or []) or '—'} |")
        items = [(s["id"], "主画面", (s["start"], s["end"]), m)] + \
                [(o.get("id"), "叠层", tuple(o.get("window") or (s["start"], s["end"])), o) for o in s.get("overlays") or []]
        for o in s.get("overlays") or []:
            w = o.get("window") or [s["start"], s["end"]]
            print(f"| {o.get('id')} | {w[0]:.2f}–{w[1]:.2f} | 叠层 | — | {TAXONOMY.get(o.get('label'), o.get('label'))}：{(o.get('what') or '')[:40]} "
                  f"| {cell_real(o)} | {cell_route(o, summaries)}{cap_note(o)} | {o.get('why') or ''} "
                  f"| {'；'.join(o.get('inputs') or []) or '—'} |")
        for iid, layer, w, a in items:
            if a.get("route"):
                by_route.setdefault(a["route"], []).append((iid, layer, w, a, s["id"]))
                if a["route"] == "code":
                    pages.setdefault(a.get("page"), []).append((iid, layer, w, s["id"]))
            inputs += [(iid, x) for x in a.get("inputs") or []]

    page_ranges = code_page_ranges(doc, [
        (pg, w[0], w[1], iid) for pg, mem in pages.items() for iid, _, w, _ in mem
    ])
    print_music(doc)
    print("\n# 分发清单（每条路由交给它的执行器，按各自 SOP 完整跑）\n")
    for rid, r in ROUTES.items():
        if rid in MUSIC_ROUTES:
            continue
        got = by_route.get(rid) or []
        print(f"## {r['name']}（{rid}）→ {r['executor']}：{len(got)} 项\n")
        print(f"插槽说明：`{r['doc']}` ｜ 交回：{r['delivers']}\n")
        if r.get("tiers"):
            for tid, tier in r["tiers"].items():
                mine = {pg: mem for pg, mem in pages.items() if summaries[pg]["tier"] == tid}
                print(f"### {tier['name']}（{tid}）→ {tier['executor']}：{len(mine)} 页，插槽说明 `{tier['doc']}`\n")
                for pg, mem in mine.items():
                    t0, t1 = min(x[2][0] for x in mem), max(x[2][1] for x in mem)
                    kinds = "、".join(f"{x[0]}（{x[1]}，在 {x[3]} 上）" for x in mem)
                    a, b = page_ranges[pg]
                    print(f"- 页面 `{pg}`：成员原片窗口 {t0:.2f}–{t1:.2f}s，覆盖原片镜头范围 {a:.2f}–{b:.2f}s，"
                          f"成员 {kinds}｜页面取成员最高要求；动效组 {'、'.join(summaries[pg]['groups'])}")
                    for gid in summaries[pg]["groups"]:
                        group = groups[gid]
                        gname = r["tiers"][group["tier"]]["name"]
                        ga, gb = group["window"]
                        print(f"  - 动效组 `{gid}`（{gname}，完整生命周期 {ga:.2f}–{gb:.2f}s）："
                              f"元素 {'、'.join(group['members'])}；{group['relation']}；结束：{group['end_reason']}")
                        for animation in group["animations"]:
                            aa, ab = animation["window"]
                            aname = r["tiers"][animation["tier"]]["name"]
                            print(f"    - {aa:.2f}–{ab:.2f}s {aname}：{'/'.join(animation['structures'])}；"
                                  f"精修信号 {'/'.join(animation['signals']) or '无'}；"
                                  f"{'、'.join(animation['members'])}；{animation['why']}；证据 `{animation['evidence']}`")
                print()
            if got:
                print("页面的最终首末 Shot 和局部时间轴按 `routes/code.md`「页面」与「两档共用」确定。\n")
            rest = [pg for pg in pages if summaries[pg]["tier"] not in r["tiers"]]
            if rest:
                print(f"- 未定档：{'、'.join(map(str, rest))}")
        else:
            for iid, layer, w, a, sid in got:
                sig = f"［{'/'.join(a['signals'])}］" if a.get("signals") else ""
                print(f"- {iid}（{layer}）{w[0]:.2f}–{w[1]:.2f}s{sig}：{a.get('why', '')}")
        print()
    if inputs:
        print("## 真实输入清单（出片前备齐；用户才有的东西缺了就停下来要）\n")
        for iid, x in inputs:
            print(f"- {iid}：{x}")


def main():
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "draft":
        out = a[a.index("-o") + 1] if "-o" in a else os.path.join(os.path.dirname(a[1]), "routes.json")
        draft(a[1], out, a[a.index("--ref-model") + 1] if "--ref-model" in a else None,
              a[a.index("--render-size") + 1] if "--render-size" in a else None)
    elif len(a) == 2 and a[0] == "check":
        sys.exit(check(a[1]))
    elif len(a) == 2 and a[0] == "table":
        sys.exit(table(a[1]))
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
