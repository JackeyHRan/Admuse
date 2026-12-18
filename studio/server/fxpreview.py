"""公共特效的浏览器预览与资产架缩略图。

示例 data：注册表 FxSpec.demo 优先，本文件 DEMO 表兜底（存量件）；新特效随注册带 demo 即有预览。
缩略图缓存 = WORK/thumbs/<bundle 哈希>/，列表请求时后台线程补齐缺失/过期件。
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import logging
import threading
import time
import urllib.parse
from pathlib import Path

from .common import ROOT, STUDIO_URL_PREFIX, VIDEOKIT_DIR, run_vk

WORK = ROOT / "production" / "studio" / "fxpreview"
THUMBS_ROOT = WORK / "thumbs"   # 按 bundle 哈希分目录：共享 workspace 的多套部署 bundle 不同，互不覆盖
BUNDLE_NAME = "vkfx_bundle.js"
_log = logging.getLogger("studio.fxpreview")

# videokit 里的 TSX bundle 构建（esbuild，按源码闭包哈希缓存）
import sys
sys.path.insert(0, str(VIDEOKIT_DIR))

W = 768
H = 1344
FPS = 30
TOTAL = 150          # 5s 循环（缺省）；多节拍件按 DEMO_TOTAL 加到能完整演完一次
EV_START = 12
STATIC_FRAME = 110   # 卡片静止态定格帧：入场/节拍全部完成、退场淡出（~127）前的稳态

# 多节拍件的循环长度/定格帧（缺省走 TOTAL/STATIC_FRAME）：
# tierlist = 『从夯到拉』等级栏板，5 个落位节拍（登场→快给分晃 2.2s→跳格）5s 演不完
DEMO_TOTAL: dict[str, int] = {"tierlist": 300}    # 10s 循环
DEMO_STATIC: dict[str, int] = {"tierlist": 265,   # 5 图全部跳格（259）后的稳态
                               "rushpop": 18}     # 3 连 pop 全在场（每个生命 24 帧，110 帧处全散场）

# 预览底色：卡片/弹层与缩略图同一套（缩略图透明 WebP 叠在同色底上，悬停 iframe 透明底无缝接上）
PAGE_BG = {"dark": "#2b2f36", "light": "#f2f0eb", "none": "transparent"}
# 底色缺省按内容对比度自动挑；自动判不准的件在此钉死（tkfeed 白图标+底部压暗、tkprice 设计在浅底）
PREVIEW_BG: dict[str, str] = {"tkfeed": "dark", "tkprice": "light",
                               # 短剧包装族：金字/白字/压暗件，自动判底会落浅底看不清
                               **{k: "dark" for k in ("drtitle", "drname", "drtime", "drnext", "drmark", "drcorner")}}
BARS_BG = ("linear-gradient(90deg,#bfbfbf 0 14.2857%,#bfbf00 14.2857% 28.5714%,"
           "#00bfbf 28.5714% 42.8571%,#00bf00 42.8571% 57.1429%,#bf00bf 57.1429% 71.4286%,"
           "#bf0000 71.4286% 85.7143%,#0000bf 85.7143% 100%)")

# 事件窗口内各 kind 的示例 data（字段契约 = fx/registry.py schema；只填有画面信息的字段）
_DEMO_IMG = STUDIO_URL_PREFIX + "/media?f=assets/characters/P28/seed.png"

# 垫底演示事件：单独渲不出画面的件，垫一层内容在下面（同层同 start，DOM 序=数组序）
DEMO_UNDER: dict[str, list] = {
    # softpatch = 软焦补丁（backdropFilter blur），平底上不可见 → 垫一张 bigimg，
    # 补丁盖在图上 =「磨砂盖字」实感；补丁几何对准 bigimg 落位区（W=768 下图占 x318..758 y270..857）
    "softpatch": [("bigimg", {"img": _DEMO_IMG, "side": "right", "enter": "pop",
                              "exit": "cut"})],
}

# 『从夯到拉』系列定档图源（J116 EP.04 v9 用户确认成片的对象图，仓库存档 = 素材/ep04_img_final/
# —— public/j116 是 /tmp 符号链接，studio media 的 safe_relpath 拒越界，走仓库真文件）
def _j116(name: str) -> str:
    return STUDIO_URL_PREFIX + "/media?f=" + urllib.parse.quote(f"production/jobs/J116/素材/ep04_img_final/{name}")

DEMO: dict[str, dict] = {
    "abtable": {
        "title": "三条路线怎么选", "eyebrow": "METHOD COMPARE", "bg": _DEMO_IMG,
        # col0 不给 zh（原版口径：维度列无中文标注，给了会和主标叠成两行同词）；A/B/C 演示双行标注
        "thead": [{"k": "维度"}, {"k": "A", "zh": "路线一", "focus": True},
                  {"k": "B", "zh": "路线二"}, {"k": "C", "zh": "路线三"}],
        "tableRows": [
            {"name": "起号期", "tag": "冷启动", "vals": ["低频试错", "对标拆解", "固定栏目"]},
            {"name": "放量期", "tag": "复制", "vals": ["爆款复刻", "投流放大", "矩阵铺开"]},
        ],
        "foot": "结论：先跑通一条，再横向复制",
        "formulaK": "公式", "formulaExpr": "选题 × 钩子 × 完播", "formulaNote": "三者相乘，缺一归零",
    },
    "balanced": {
        "bg": _DEMO_IMG, "title": "内容与流量平衡", "eyebrow": "BALANCE",
        "b1Label": "内容金字塔", "pyrTop": "顶：一句记住的观点", "pyrMid": "中：三个论据", "pyrBase": "底：素材密度",
        "b2Label": "投放阈值", "thrValue": 32, "thrLabel": "完播率过线才追投",
    },
    "bigimg": {"img": _DEMO_IMG, "side": "right", "enter": "pop"},
    "broll": {"title": "实拍补充 · 仓库实况", "sub": "口播继续 · 画面切 B-roll", "note": "图注：出片时这里叠加生成的 broll 镜头"},
    "cameraman": {
        "eyebrow": "CAMERAMAN", "title": "运镜是谁在扛",
        "box1Label": "错误扛法", "box1r1": "边走边说全程手持", "box1r2": "变焦靠数码放大",
        "box2Label": "正确扛法", "box2Rows": ["机位固定人走位", "变焦靠脚步", "呼吸感留给手持段"], "box2Foot": "稳定器只兜底，不救命",
    },
    "catalog": {"rows": [{"t": "01 · 选题库", "sub": "热点池每周刷新", "at": 4},
                          {"t": "02 · 拆解库", "sub": "对标逐镜打标", "at": 22},
                          {"t": "03 · 工单流水线", "sub": "生成→渲染→评审", "at": 40}]},
    "checkcard": {
        # 4 行走缺省节拍 r1..r4=6/20/34/48（全局帧，均在定格帧 110 前打完勾）
        "title": "无添加承诺",
        "rows": [{"v": "0 硅油"}, {"v": "0 硫酸盐"}, {"v": "0 人工香精"}, {"v": "0 矿油"}],
    },
    "dashmark": {
        # 红圈手绘圈选装置（S2 何首乌洗发皂成分栏口径）；缺省中心/偏下，画布无视频时灰底直出
        "shape": "ellipse", "color": "#E53935", "w": 460, "h": 250, "label": "成分表",
    },
    "epaside": {"text": "这是很多店不会告诉你的"},
    "epbanner": {"text": "2026 · 成分党实测"},
    "ephook": {"lines": ["别再信洗发水广告了", "这条说点实在的"]},
    "epnext": {"text": "下集：真相有点扎心"},
    "datahalo": {"value": "3.2s", "cn": "前 3 秒定生死", "en": "HOOK WINDOW", "bgSrc": _DEMO_IMG,
                  "badge1": "完播 +40%", "badge2": "跳出 −25%"},
    "doc": {"en": "Show, don't tell.", "zh": "展示，而不是讲述。", "label": "《拍摄守则》p.12",
             "bgSrc": _DEMO_IMG, "pageSrc": _DEMO_IMG},
    "docscroll": {"docLines": ["第一节：开头的三条纪律", "第二节：口播稿的气口", "第三节：镜头时长封顶四秒", "第四节：金句放转折不放铺垫"],
                   "quoteEn": "Cut before they leave.", "quoteZh": "在他们离开前切走。", "keyLine": "节奏是剪出来的，不是拍出来的",
                   "srcLabel": "创作笔记"},
    "dualreward": {"title": "奖励双通道", "eyebrow": "DUAL REWARD", "bg": _DEMO_IMG,
                    "upLabel": "用户侧", "upRows": ["有用：步骤可抄", "有趣：梗密度", "有料：信息增量"],
                    "downLabel": "算法侧", "downBig": "完播 × 互动", "downSub": ["完播率是入场券", "互动率是放大器"],
                    "mergeTitle": "双通道同时过线才推流", "mergeSub": "单通道爆=昙花"},
    "exec": {"title": "一条片的执行流水线", "eyebrow": "PIPELINE", "bg": _DEMO_IMG,
              "s1": "调研", "s1sub": "对标+商品库", "s2": "分镜", "s2sub": "逐秒表", "s2chip": "SOP",
              "s3": "生成", "s3sub": "逐镜滚动验收", "s3chip": "H3", "s4": "渲染上线", "s4sub": "评审门禁",
              "foot": "任何一步跳过，后面加倍偿还"},
    "float": {"label": "避坑", "title": "三个常见翻车", "rows": [{"t": "开头报目录", "at": 6, "sub": "用户秒划"},
                                                                 {"t": "全程一个景别", "at": 26},
                                                                 {"t": "金句埋中段", "at": 46, "sub": "黄金 10 秒浪费"}], "top": 360, "w": 560},
    "floatcard": {"tag": "装备", "title": "本条用到的装置", "en": "KIT", "side": "right",
                   "rows": [{"k": "mic", "v": "领夹麦收声"}, {"k": "light", "v": "单灯 45°"}, {"k": "cam", "v": "固定机位"}]},
    "glitchflash": {},
    "goldencard": {"lines": [{"text": "先删源头，", "c": "white"}, {"text": "再加规则。", "c": "yellow"}]},
    "headline": {"text": "别再盲剪了", "small": "3 秒定去留"},
    "goldbevelhook": {"text": "这条视频能火", "small": "因为做对了三件事"},
    "infoscreen": {"preset": "rail", "title": "数据屏 · 周报口径", "en": "WEEKLY",
                    "rows": [{"cn": "完播率 41%", "note": "开头 3 秒改反问句后 +9pt", "tone": "gold", "at": 6},
                              {"cn": "互动率 5.2%", "note": "结尾抛选择题", "tone": "steel", "at": 24},
                              {"cn": "转粉率 1.8%", "badge": "↑", "tone": "steel", "at": 42}]},
    "loop": {"bgSrc": _DEMO_IMG, "title": "增长飞轮", "titleEn": "GROWTH LOOP",
              "nodes": [{"cn": "爆款拆解", "en": "analyze", "icon": "a", "at": 8},
                         {"cn": "打法沉淀", "en": "distill", "icon": "b", "at": 28},
                         {"cn": "新条复用", "en": "apply", "icon": "c", "at": 48},
                         {"cn": "数据回流", "en": "feedback", "icon": "d", "at": 68}],
              "footer": "每一条都在给下一条喂料", "badge": "已冻结三环"},
    "pathcards": {"items": [{"tag": "STEP 1", "cn": "先立钩子", "en": "HOOK", "sub": "前 3 秒给冲突", "color": "gold"},
                              {"tag": "STEP 2", "cn": "再给证据", "en": "PROOF", "sub": "实测画面说话", "color": "blue"}],
                    "foot": "顺序反了就是说明书", "title": "两步走"},
    "pip": {"shape": "circle", "size": 300, "x": 384, "y": 420, "corners": True, "breathe": True},
    "emphhook": {"rows": [{"v": "只要不到90岁"},
                            {"v": "皱纹都可以用它改善", "fill": "#F9E536", "stroke": "#111111"}],
                   "color": "#F0507A", "strokeW": 0.14, "top": 120, "flat": True,
                   "leading": 1.05},
    "poolimg": {"img": _DEMO_IMG, "w": 320},
    "popword": {"text": "绝了", "strong": True},
    "quote": {"bgSrc": _DEMO_IMG, "enLines": ["We shape our", "buildings, and", "afterwards our", "buildings shape us."],
               "zh": "我们先塑造工具，然后工具塑造我们。", "byline": "《媒介即讯息》1964", "bandSrc": _DEMO_IMG},
    "ringpulse": {},
    "subtitle": {"lines": [{"text": "字幕是给静音用户看的", "start": 4, "end": 60, "font_size": 40},
                            {"text": "所以别只靠口播", "start": 66, "end": 126, "font_size": 40}],
                  "bottom": 170, "margin": 40, "style": "plate"},
    "taglabel": {"text": "今晚就能用", "side": "left", "top": 860},
    "takeaways": {"title": "带走三件事", "eyebrow": "TAKEAWAYS", "bg": _DEMO_IMG,
                   "cards": [{"n": "01", "t": "开头给冲突", "ds": ["别报目录", "反问句开场"]},
                              {"n": "02", "t": "证据要动起来", "ds": ["实测对比", "过程镜头"]},
                              {"n": "03", "t": "结尾给指令", "ds": ["一句话", "可执行"]}]},
    "tierlist": {
        # 严格对齐 J116 EP.04 v9 定档『从夯到拉』（无标题条；rows 自上而下 = 从夯到拉，
        # 色值/对象/顺序 = ep04.json 实测；压轴 = 夯爆）
        "rows": [{"label": "夯爆", "color": "#D94F5E"}, {"label": "顶级", "color": "#E9B84A"},
                  {"label": "人上人", "color": "#F1EE57"}, {"label": "NPC", "color": "#EFECE4"},
                  {"label": "拉完了", "color": "#F0F0F0"}],
        "drops": [{"label": "硫磺皂洗头", "row": "拉完了", "img": _j116("img_liuhuangzao.jpg")},
                  {"label": "洗衣皂洗头", "row": "NPC", "img": _j116("img_xiyizao.jpg")},
                  {"label": "普通洗发水", "row": "顶级", "img": _j116("img_xifashui.jpg")},
                  {"label": "氨基酸洗发水", "row": "人上人", "img": _j116("img_amino.jpg")},
                  {"label": "手工草本洗发皂", "row": "夯爆", "img": _j116("img_product.jpg")}],
    },
    "watermark": {"brand": "国叔", "studio": "妙Studio", "ai_label": "AI 生成内容", "ai_banner": "本视频由 AI 生成"},

    "ai_banner_muse": {},   # 缺省=左下 MUSE「AI生成」logo（w=112、left 26 / bottom 40）
    "banner": {"rows": [{"v": "国货草本洗发皂"}, {"v": "头油 · 头痒 · 扁塌 一块搞定"}]},
    "barwipe": {"text": "别再乱选洗发水", "sub": "3 个成分看懂配料表"},
    "chatbubble": {
        # 合规：评论只写主观体验（禁销量/功效/极限词）
        "items": [{"name": "奶茶三分甜", "text": "看完立刻翻了翻我家洗发水的配料表"},
                   {"name": "油头本人", "text": "天天洗还越来越油，说的就是我"},
                   {"name": "丸子头俱乐部", "text": "已抄作业，用完回来汇报"}],
    },
    "cornerstack": {"num": "01", "title": "先看成分表", "note": "排位越靠前，含量越高"},
    "jdisc": {"text": "使用效果因人而异", "ai": "内容由 AI 生成"},
    "jribbon": {"text": "剧情演绎 效果因人而异"},
    "jtext": {"st": "topband", "l1": "穿成恶毒女配", "l2": "我偏不按剧本走"},
    "kinetic": {"text": "就这4步", "glow": "#FFD24D"},
    "nameplate": {"t": "杭州李女士"},
    "neonword": {"text": "心头好"},
    "pipface": {"src": _DEMO_IMG},
    "prodbanner": {"l1": "草本洗发皂 · 三代升级", "l2": "备案编号见商品详情页"},
    "rushpop": {"t": "抢到了"},
    "softpatch": {"x": 300, "y": 350, "w": 700, "h": 460, "blur": 22},  # bigimg 垫底，补丁盖图
    "speedline": {},                  # 白线束
    "stampword": {"text": "真香"},
    "stickernote": {"title": "重点", "text": "先打泡再上头，别直接怼头皮"},
    "timecard": {"t": "第 28 天"},
    "tinysub": {"text": "使用效果因人而异"},
    "topcard": {
        "rows": [
            {"t": "", "kind": "chips", "y": 96, "h": 64,
             "items": [{"t": "油头", "bg": "#E03020", "fg": "#FFFFFF"},
                        {"t": "头痒", "bg": "#E03020", "fg": "#FFFFFF"},
                        {"t": "扁塌", "bg": "#E03020", "fg": "#FFFFFF"}]},
            {"t": "一块洗发皂全搞定", "kind": "bar", "bg": "#14161C", "fg": "#FFE23A",
             "y": 196, "h": 96, "emph": {"t": "全搞定", "bg": "#FFE23A", "fg": "#111111"}},
            {"t": "成分党看到第 3 行就懂了", "kind": "text", "fg": "#FFFFFF",
             "y": 330, "h": 88, "stroke": "#111111"},
        ],
    },
    "topclaim": {"l1": "三年老油头", "l2": "终于有救了"},
    "varietyword": {"text": "顶流"},
    "vertlabel": {"t": "路人采访"},
    "verttag": {"t_gold": "品牌推荐官", "t_red": "国叔严选"},
    "whitepill": {"t": "原来一直洗错了"},
    "yellowbar": {"t": "头油头痒都交给它"},
    "yellowsun": {"t": "头皮也需要温和清洁"},
}

DEMO_BEATS: dict[str, dict] = {
    "abtable": {"row1": 34, "row2": 68, "advv": 96},  # 行一 34-46 / 行二 68-80 / 总结句 78-88 / 徽章 96-106，均在 127 退场淡出前
    "loop": {"frozenAt": 96},                          # 缺省 Infinity，徽章永远不出
    # tierlist（10s 循环，窗 12..294）：iN = 对象图登场 / dN = 等级词（跳格）；
    # 逐对象「登场 → 快给分晃 2.2s(66帧) → 硬跳格 0.55s(17帧)」，全部落格在定格帧 265 前
    "tierlist": {"i1": 16, "d1": 82, "i2": 56, "d2": 122, "i3": 96, "d3": 162,
                 "i4": 136, "d4": 202, "i5": 176, "d5": 242},
}

# vk 引擎件静态回退表（真源 = videokit fx/registry.py 的 VK_STAGE_KINDS，_engine_for 动态查；
# registry 不可用时才落到这里——扩库时顺手补一行即可）
_VK_STAGE_KINDS = {
    "taglabel", "goldencard", "poolimg", "infoscreen", "pip",
    "bigimg", "emphhook", "tierlist", "popword", "headline", "floatcard",
    "broll", "subtitle", "watermark",
    "ephook", "epnext", "epaside", "epbanner", "checkcard", "dashmark",
    "ai_banner_muse", "banner", "barwipe", "chatbubble", "cornerstack",
    "jbar", "jdisc", "jribbon", "jtext", "kinetic", "nameplate", "neonword",
    "pipface", "prodbanner", "rushpop", "softpatch", "speedline", "stampword",
    "stickernote", "timecard", "tinysub", "topcard", "topclaim", "varietyword",
    "vertlabel", "verttag", "whitepill", "yellowbar", "yellowsun",
}


def _engine_for(kind: str) -> str:
    """舞台引擎标记（'vk'=VKStage，''=legacy J061 舞台）。真源 = registry.stage_engine；
    动态查避免每次扩库 forget 更新静态表。"""
    try:
        from videokit.fx.registry import stage_engine
        return stage_engine({kind})
    except Exception:
        return "vk" if kind in _VK_STAGE_KINDS else ""

_bundle_lock = threading.Lock()
_bundle_cache: dict = {}
_bundle_checked = 0.0
BUNDLE_CHECK_SEC = 2.0   # 源码闭包核对间隔：哈希 88 个源文件在网络盘上约 0.6s，不必每个预览请求都算


def _media(rel: str) -> str:
    return f"{STUDIO_URL_PREFIX}/media?f={urllib.parse.quote(rel)}"


def _registry_demo(kind: str) -> dict | None:
    """注册表里的预览示例（FxSpec.demo）：素材字段（needs_assets）的仓库相对路径 → /media URL。"""
    try:
        from videokit.fx.registry import spec
        sp = spec(kind)
    except Exception:
        return None
    if sp.demo is None:
        return None
    data = dict(sp.demo)
    for fld in sp.needs_assets:
        v = data.get(fld)
        if isinstance(v, str) and v and "://" not in v:
            data[fld] = _media(v)
        elif isinstance(v, list):
            data[fld] = [_media(x) if isinstance(x, str) and "://" not in x else x for x in v]
    return data


def demo_data(kind: str) -> dict | None:
    """预览示例 data：注册表 FxSpec.demo 优先（新特效随注册一起带示例）；否则本文件 DEMO 表。"""
    d = _registry_demo(kind)
    if d is None and kind in DEMO:
        d = dict(DEMO[kind])
    if d is None:
        return None
    d.update(DEMO_BEATS.get(kind, {}))
    return d


def _asset_urls(tl: dict, limit: int = 12) -> list[str]:
    """示例 data 里的图片地址（相对 /media 或绝对 URL）：与 bundle 并行预取，首帧就有图。"""
    out: list[str] = []
    seen: set[str] = set()

    def walk(v) -> None:
        if isinstance(v, str):
            if (v.startswith(("http://", "https://")) or "/media?f=" in v) and v not in seen:
                seen.add(v)
                out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)

    walk(tl.get("events"))
    return out[:limit]


def kinds() -> list[str]:
    """有预览示例数据的 kind（未覆盖的前端只给字段契约）；入口下线的件不进——
    资产架不列、也不为它排缩略图（旧工单仍可编译渲染，渲染不看 expose）。"""
    try:
        from videokit.fx.registry import REGISTRY
        reg = {k for k, sp in REGISTRY.items() if sp.demo is not None}
        hidden = {k for k, sp in REGISTRY.items() if sp.expose == 'none'}
    except Exception:
        reg, hidden = set(), set()
    return sorted((set(DEMO) | reg) - hidden)


def _registry_kinds() -> set[str]:
    try:
        from videokit.fx.registry import REGISTRY
        return set(REGISTRY)
    except Exception:                                  # noqa: BLE001
        return set()


def ensure_bundle() -> tuple[Path, str]:
    """构建（或复用）TSX bundle，返回 (bundle 路径, hash)。

    “源码变没变”只有 build_fx_bundle 会算（它按源码闭包哈希决定是否重跑 esbuild），所以这里不能只看
    fx_bundle.hash —— 只看它就等于组件改完预览永远停在旧包。核对一次要哈希 88 个源文件（网络盘上约
    0.6s），BUNDLE_CHECK_SEC 内复用上次结果，改完源码最多 2s 预览就换上新包。"""
    global _bundle_checked
    if _bundle_cache and time.time() - _bundle_checked < BUNDLE_CHECK_SEC:
        return _bundle_cache["path"], _bundle_cache["hash"]
    with _bundle_lock:
        from .store import _vk_reload_if_stale
        _vk_reload_if_stale()  # 磁盘 videokit 更新过 → 先驱逐进程内旧模块，bundle 重构建才用上新代码
        from videokit.fx.tsx.build import build_fx_bundle
        WORK.mkdir(parents=True, exist_ok=True)
        p = build_fx_bundle(ROOT, WORK, log=lambda *_: None)
        _bundle_cache.update(path=p, hash=(WORK / "fx_bundle.hash").read_text().strip())
        _bundle_checked = time.time()
        return _bundle_cache["path"], _bundle_cache["hash"]


def scene_html(kind: str, static_frame: int | None = None, *, bg: str = "bars",
               crop: tuple[int, int, int, int] | None = None, local: bool = False) -> str | None:
    """生成单个 kind 的预览页（自包含，除 bundle/字体/示例图走本服务路由）。
    bg = bars|dark|light|none；crop = 只显示画布 (x,y,w,h) 区域（卡片按缩略图裁切框播放）；
    local = bundle/字体/示例图全部换 file://（服务端无鉴权截缩略图用）。"""
    data = demo_data(kind)
    if data is None:
        return None
    bundle, bh = ensure_bundle()
    engine = _engine_for(kind)
    total = DEMO_TOTAL.get(kind, TOTAL)
    # 定格帧只服务缩略图截图与 ?static=1（调用方显式传）：预览弹层要真播，
    # 不能因为件登记了 DEMO_STATIC 就永远停在静帧

    def _ev(k: str, d: dict, eid: str) -> dict:
        # 组件收扁平事件（{...data, id, kind, start, end}）——compile 同形
        return {"id": eid, "kind": k, "layer": "full" if k in ("broll",) else "overlay",
                "start": EV_START, "end": total - 6, "data": dict(d)}

    ev = _ev(kind, data, f"prev-{kind}")
    # 垫底演示事件（DEMO_UNDER）：同层同 start，数组序=DOM 序（VKStage 稳定排序）
    under = [_ev(k, d, f"prev-{kind}-under{i}")
             for i, (k, d) in enumerate(DEMO_UNDER.get(kind, []))]
    if kind not in ("watermark", "ai_banner_muse"):
        # 舞台无水印事件时会自动落左下「AI生成」logo；预览只看本件（也免得缩略图裁切框被它撑大）
        under.append(_ev("ai_banner_muse", {"opacity": 0}, f"prev-{kind}-nowm"))
    tl = {
        "job": "fxprev", "fps": FPS, "width": W, "height": H, "total_frames": total,
        "events": under + [ev], "subs": [], "hideIn": [],
        "chapterFadeIn": 8, "engine": engine, "highlight": [],
        # 合成段（classic 舞台的 HookPip48/BrollPip48 等从 segments 找当前段+人脸几何；
        # NO_VIDEO 下视频位只出占位框，不报错即可）
        "segments": [{"id": "S01", "start": 0, "end": 1000000, "src": "",
                       "face": {"cx": 384, "cy": 520, "w": 360, "h": 480}}],
    }
    if local:
        media_prefix = f"{STUDIO_URL_PREFIX}/media?f="
        asset_urls: list[str] = []                     # file:// 页面不挂 preload，预热交给页内脚本

        def _loc(v):
            if isinstance(v, str) and v.startswith(media_prefix):
                return (ROOT / urllib.parse.unquote(v[len(media_prefix):])).resolve().as_uri()
            if isinstance(v, dict):
                return {k: _loc(x) for k, x in v.items()}
            if isinstance(v, list):
                return [_loc(x) for x in v]
            return v
        tl["events"] = _loc(tl["events"])
        media = lambda rel: (ROOT / rel).resolve().as_uri()  # noqa: E731
    else:
        media = _media
        asset_urls = _asset_urls(tl)
    from videokit.fonts import font_file, font_files
    def font_url(path: Path) -> str:
        return path.resolve().as_uri() if local else f"{STUDIO_URL_PREFIX}/fonts/{urllib.parse.quote(path.name)}"
    static = {f"fonts/{name}": font_url(path) for name, path in font_files(ROOT).items()}
    static["fonts/VKSans"] = font_url(font_file("NotoSansSC.ttf", ROOT))
    font_url = static["fonts/VKSans"]
    # 字体/示例图与 bundle 并行开始取：预热只等它们落定，不在 play 循环里补请求
    preload = [f'<link rel="preload" as="font" href="{_html.escape(font_url, quote=True)}" crossorigin>']
    preload += [f'<link rel="preload" as="image" href="{_html.escape(u, quote=True)}">' for u in asset_urls]
    return _PAGE.format(
        kind=kind, width=W, height=H, pagebg=PAGE_BG.get(bg, BARS_BG), preload="\n".join(preload),
        crop=json.dumps(list(crop)) if crop else "null",
        tl=json.dumps(tl, ensure_ascii=False, separators=(",", ":")),
        static=json.dumps(static, ensure_ascii=False),
        font_url=font_url, no_video=1, total=total,
        static_frame=static_frame if static_frame is not None else "null",
        bundle_src=bundle.resolve().as_uri() if local else f"{STUDIO_URL_PREFIX}/api/fx-bundle.js?v={bh}",
    )



# ── 资产架缩略图：服务端定格截图（透明底）→ 按内容外接框裁切 → 透明 WebP ──────────
# 卡片网格只挂 <img>，悬停才起 iframe 实时播放；花字等小件不再占整幅 9:16。
THUMB_V = 1                 # 截图/裁切口径版本：改算法时 +1 让旧缓存整体失效
THUMB_PAD = 36              # 内容框外扩（画布 px）
THUMB_FULL_RATIO = 0.5      # 内容框占画布面积超过此比例 → 用整幅 9:16
THUMB_MAX_W = 420           # 缩略图最大宽（卡片 2x 屏够用）
_thumb_lock = threading.Lock()
_thumb_thread: threading.Thread | None = None


def _static_of(kind: str) -> int:
    return DEMO_STATIC.get(kind, STATIC_FRAME)


def _thumb_key(kind: str, bundle_hash: str) -> str:
    raw = json.dumps([THUMB_V, bundle_hash, _engine_for(kind), _static_of(kind), demo_data(kind),
                      DEMO_UNDER.get(kind), PREVIEW_BG.get(kind)],
                     ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def thumbs_dir(bundle_hash: str) -> Path:
    return THUMBS_ROOT / bundle_hash


def _thumb_index(d: Path) -> dict:
    try:
        return json.loads((d / "index.json").read_text())
    except (OSError, ValueError):
        return {}


def thumb_file(kind: str) -> Path | None:
    """当前 bundle 下有效的缩略图文件（无/过期 = None）"""
    try:
        bh = (WORK / "fx_bundle.hash").read_text().strip()
    except OSError:
        bh = ""
    if kind in thumb_meta():
        p = thumbs_dir(bh) / f"{kind}.webp" if bh else None
        if p is not None and p.is_file():
            return p
    return None


def thumb_meta() -> dict[str, dict]:
    """当前 bundle/示例口径下仍有效的缩略图：kind → {v, crop:[x,y,w,h], bg, w, h}"""
    try:
        bh = (WORK / "fx_bundle.hash").read_text().strip()
    except OSError:
        return {}
    d = thumbs_dir(bh)
    idx = _thumb_index(d)
    out = {}
    for k in kinds():
        m = idx.get(k)
        if m and m.get("v") == _thumb_key(k, bh) and (d / f"{k}.webp").is_file():
            out[k] = m
    return out


def _fullframe(kind: str) -> bool:
    try:
        from videokit.fx.registry import spec
        sp = spec(kind)
        return sp.fullscreen or sp.layer == "full"
    except Exception:
        return False


def _analyze(png: bytes, full: bool):
    """透明底截图 → (内容框 crop, 底色 dark|light)。内容主要是深色 → 浅底，否则深底。"""
    import io
    from PIL import Image, ImageChops, ImageStat
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    alpha = im.getchannel("A").point(lambda a: 255 if a > 24 else 0)
    box = alpha.getbbox()
    if not box:
        return None, "dark", im
    bg = "dark"
    mask = im.getchannel("A").point(lambda a: 255 if a > 128 else 0)
    if mask.getbbox():
        # 两种底色各算内容与底的平均亮度差，取对比更强的（白字黑描边 → 深底；深字/红字 → 浅底）
        lum = im.convert("L")
        con = {name: ImageStat.Stat(ImageChops.difference(lum, Image.new("L", lum.size, v)), mask=mask).mean[0]
               for name, v in (("dark", 46), ("light", 240))}
        bg = max(con, key=con.get)
    x0, y0, x1, y1 = box
    if full or (x1 - x0) * (y1 - y0) > THUMB_FULL_RATIO * W * H:
        return (0, 0, W, H), bg, im
    x0, y0 = max(0, x0 - THUMB_PAD), max(0, y0 - THUMB_PAD)
    x1, y1 = min(W, x1 + THUMB_PAD), min(H, y1 + THUMB_PAD)
    # 过扁的条（单行字幕/横幅）补高到 3:1，避免卡片成细线
    need_h = (x1 - x0) / 3
    if y1 - y0 < need_h:
        cy = (y0 + y1) / 2
        y0, y1 = max(0, int(cy - need_h / 2)), min(H, int(cy + need_h / 2))
    return (x0, y0, x1 - x0, y1 - y0), bg, im


def _open_settled(tab, page: Path, timeout: float = 30.0) -> None:
    """打开预览页并等字体落定（loaded 或 error 均可）。ChromeTab.open 要求全部 loaded，
    缺字体文件的环境会整页超时；缩略图宁可退回字体也不能卡死整架。"""
    import time
    tab._contract = "canvas"
    tab.cmd("Page.navigate", {"url": page.resolve().as_uri()})
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if tab.eval("document.readyState") == "complete" and tab.eval('typeof window.seek === "function"'):
                break
        except Exception:
            pass
        time.sleep(0.05)
    tab.eval("(async()=>{await Promise.all([...document.fonts].map(f=>f.load().catch(()=>null)));"
             "await document.fonts.ready;})()", await_promise=True)


def generate_thumbs(only: list[str] | None = None, log=_log.info) -> dict[str, dict]:
    """（重）生成缺失或过期的缩略图；返回本次生成的 meta。单进程串行（_thumb_lock）。"""
    from videokit.render.chrome import ChromeTab
    with _thumb_lock:
        _bundle, bh = ensure_bundle()
        d = thumbs_dir(bh)
        d.mkdir(parents=True, exist_ok=True)
        idx = _thumb_index(d)
        todo = [k for k in (only or kinds())
                if idx.get(k, {}).get("v") != _thumb_key(k, bh) or not (d / f"{k}.webp").is_file()]
        made: dict[str, dict] = {}
        if not todo:
            return made
        page = d / "_page.html"
        with ChromeTab(W, H) as tab:
            for k in todo:
                try:
                    page.write_text(scene_html(k, static_frame=_static_of(k), bg="none", local=True))
                    tab._page_errors.clear()
                    _open_settled(tab, page)
                    crop = None
                    # 定格帧上没东西（瞬时件：闪光/脉冲）→ 依次试几个早帧
                    for f in dict.fromkeys([_static_of(k), 30, 45, 60, 80, 20]):
                        crop, bg, im = _analyze(tab.shoot_bytes(f), _fullframe(k))
                        if crop:
                            break
                    if not crop:
                        crop, bg = (0, 0, W, H), "dark"
                    bg = PREVIEW_BG.get(k, bg)
                    x, y, cw, ch = crop
                    out = im.crop((x, y, x + cw, y + ch))
                    if cw > THUMB_MAX_W:
                        out = out.resize((THUMB_MAX_W, round(ch * THUMB_MAX_W / cw)))
                    out.save(d / f"{k}.webp", "WEBP", quality=82, method=4)
                    made[k] = idx[k] = {"v": _thumb_key(k, bh), "crop": list(crop), "bg": bg,
                                        "w": out.width, "h": out.height}
                except Exception as e:  # 单件失败不拖垮整架（前端回退 iframe 定格）
                    log(f"fx 缩略图 {k} 失败：{e}")
        tmp = d / "index.json.tmp"
        tmp.write_text(json.dumps(idx, ensure_ascii=False, indent=0))
        tmp.replace(d / "index.json")
        page.unlink(missing_ok=True)
        return made


_thumb_checked = 0.0


def ensure_thumbs_async() -> None:
    """后台补齐缺失/过期缩略图（同时只跑一个，至多每分钟查一次；fx 源码变了 bundle 哈希随之变）。"""
    global _thumb_thread, _thumb_checked
    import time
    if (_thumb_thread and _thumb_thread.is_alive()) or time.time() - _thumb_checked < 60:
        return
    _thumb_checked = time.time()
    _thumb_thread = threading.Thread(target=generate_thumbs, name="fx-thumbs", daemon=True)
    _thumb_thread.start()


_PAGE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<title>fxprev · {kind}</title>
{preload}
<style>
html,body{{margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:{pagebg}}}
#stage{{position:relative;width:100%;height:100%}}
#vkfx{{position:absolute;width:{width}px;height:{height}px;transform-origin:top left}}
#warm{{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none;
  font:600 12.5px/1.6 system-ui,-apple-system,"PingFang SC",sans-serif;letter-spacing:.08em;
  color:rgba(139,144,153,.95)}}
#warm[hidden]{{display:none}}
</style></head>
<body>
<div id="stage"><div id="vkfx"></div><div id="warm">素材加载中…</div></div>
<script>
window.VK_TL = {tl};
window.VKFX_STATIC = {static};
window.VKFX_NO_VIDEO = {no_video};
window.TOTAL_FRAMES = {total};
window.VKFX_STATIC_FRAME = {static_frame};
window.VKFX_CROP = {crop};
window.__vkfxPending = 0;
window.__vkfxReady = false;
/* 预览画布 = {width} 设计宽；个别组件（verttag 条宽 / WordPop48 字号）读 window.innerWidth
   定几何，而 iframe 实宽 ≠ 画布宽 → 这里钉住，保证与正式渲染（{width} 视口）同几何 */
try {{ Object.defineProperty(window, 'innerWidth', {{ configurable: true,
  get: function () {{ return {width}; }} }}); }} catch (e) {{}}
</script>
<style>@font-face{{font-family:VKSans;src:url('{font_url}');font-display:block}}</style>
<script src="{bundle_src}"></script>
<script>
(function () {{
  var total = window.TOTAL_FRAMES | 0;
  var fps = (window.VK_TL && window.VK_TL.fps) || 30;
  var stage = document.getElementById('stage'), el = document.getElementById('vkfx');
  var warmEl = document.getElementById('warm');
  var crop = window.VKFX_CROP || [0, 0, {width}, {height}];
  function fit() {{
    var s = Math.min(stage.clientWidth / crop[2], stage.clientHeight / crop[3]);
    el.style.transform = 'scale(' + s + ')';
    el.style.left = ((stage.clientWidth - crop[2] * s) / 2 - crop[0] * s) + 'px';
    el.style.top = ((stage.clientHeight - crop[3] * s) / 2 - crop[1] * s) + 'px';
  }}
  fit(); window.addEventListener('resize', fit);

  var visible = true;
  try {{
    new IntersectionObserver(function (es) {{ visible = es[0].isIntersecting; }}, {{ threshold: 0.02 }})
      .observe(document.documentElement);
  }} catch (e) {{}}

  /* ── 播放态 / 静止态 ──
     ?static=1（缩略图、卡片静图）：字体落定后只停在定格帧，不跑时间轴。
     播放态（弹层、卡片悬停）：先预热素材（字体 + 示例图）再从第 0 帧连续播，
     避免一边播一边补字体/贴图 —— 那会卡顿、字形与版式还会中途跳变。 */
  var staticFrame = (typeof window.VKFX_STATIC_FRAME === 'number') ? window.VKFX_STATIC_FRAME : null;
  var mode = staticFrame == null ? 'play' : 'static';
  var ready = staticFrame != null;
  var staticDirty = true, last = -1, t0 = 0, lastAudit = -1e9, warming = false;
  if (warmEl) warmEl.hidden = ready;

  function seekSafe(f) {{ try {{ window.seek(f); }} catch (e) {{}} }}
  function nowMs() {{ return (window.performance && performance.now) ? performance.now() : Date.now(); }}

  /* 父页可发 postMessage 切换；卡片悬停每次从第 0 帧重播（t0=0 让下一帧重新起算） */
  window.addEventListener('message', function (e) {{
    var t = e.data && e.data.type;
    if (t === 'vkfx-play') {{ mode = 'play'; last = -1; t0 = 0; }}
    else if (t === 'vkfx-static') {{ mode = 'static'; staticDirty = true; }}
  }});
  if (staticFrame != null) {{
    /* 字体/示例图异步就绪后重 seek 一次，避免定格帧缺字形/缺图 */
    if (document.fonts && document.fonts.ready) {{
      document.fonts.ready
        .then(function () {{ staticDirty = true; window.__vkfxReady = true; }});
    }}
    window.addEventListener('load', function () {{ staticDirty = true; }});
  }}

  /* ── 截断 guard（v7.6）：稳定态裁切检测 ──
     判据：overflow hidden/clip 且可见（opacity≥0.5、面积>0）、且含文本内容（背景图/视频/占位符
     裁到框里是版式设计，不算截断）的元素，连续 CLIP_N 次采样被裁 >2px 且裁量稳定（极差 <3px）
     → 稳定态截断（展开动画中裁量逐帧变化，不误报）。
     采样按 CLIP_GAP 节流（10Hz，1.5s 窗口）：逐帧全树扫描 getComputedStyle/scrollHeight
     会强制布局，本身就把播放拖成幻灯片。
     标记：红虚框 + 「截断 Npx」标签 + console.warn + window.__fxclip。
     豁免：元素加 data-fx-clip-ok（ellipsis 等有意裁切）。 */
  var CLIP_N = 15, CLIP_EPS = 2, CLIP_STABLE = 3, CLIP_GAP = 100;
  var clipTrk = new WeakMap();
  window.__fxclip = [];
  function clipDesc(node) {{
    var cls = node.getAttribute ? node.getAttribute('class') : null;
    return (node.id ? '#' + node.id : node.tagName.toLowerCase()) +
      (cls ? '.' + String(cls).trim().split(' ').filter(Boolean).slice(0, 2).join('.') : '');
  }}
  function clipAudit(gap) {{
    var now = nowMs();
    if (gap && now - lastAudit < gap) return;
    lastAudit = now;
    var els = document.querySelectorAll('#vkfx *');
    for (var i = 0; i < els.length; i++) {{
      var node = els[i];
      if (node.hasAttribute('data-fx-clip-ok') || node.__fxFlagged) continue;
      if (!(node.textContent || '').trim()) continue;   // 无文本内容（纯图/视频/装饰）不判截断
      var cs = getComputedStyle(node);
      var ov = cs.overflow, ovY = cs.overflowY;
      if (ov !== 'hidden' && ov !== 'clip' && ovY !== 'hidden' && ovY !== 'clip') continue;
      var on = parseFloat(cs.opacity) >= 0.5 && node.clientWidth > 0 && node.clientHeight > 0;
      var clip = Math.max(node.scrollHeight - node.clientHeight, node.scrollWidth - node.clientWidth);
      if (clip < 0) clip = 0;
      var h = clipTrk.get(node);
      if (!h) {{ h = {{ v: [] }}; clipTrk.set(node, h); }}
      h.v.push(on ? clip : -1);
      if (h.v.length > CLIP_N) h.v.shift();
      if (h.v.length < CLIP_N) continue;
      var all = true, mn = 1e9, mx = -1e9;
      for (var j = 0; j < h.v.length; j++) {{
        var x = h.v[j];
        if (x <= CLIP_EPS) {{ all = false; break; }}
        if (x < mn) mn = x;
        if (x > mx) mx = x;
      }}
      if (all && (mx - mn) < CLIP_STABLE) {{
        node.__fxFlagged = true; node.__fxWindow = h.v.slice(-CLIP_N);
        node.style.outline = '2px dashed rgba(255,80,80,0.95)';
        node.style.outlineOffset = '2px';
        if (cs.position === 'static') node.style.position = 'relative';
        var tag = document.createElement('div');
        tag.textContent = '截断 ' + Math.round(mx) + 'px';
        tag.style.cssText = 'position:absolute;top:0;right:0;transform:translateY(-100%);background:#ff5050;'
          + 'color:#fff;font:700 12px/1.4 sans-serif;padding:2px 6px;border-radius:4px 4px 0 0;'
          + 'z-index:9999;pointer-events:none';
        node.appendChild(tag);
        var msg = clipDesc(node) + ' 稳定态截断 ' + Math.round(mx) + 'px';
        console.warn('[fx-clip-guard] ' + msg);
        window.__fxclip.push(msg);
      }}
    }}
  }}

  /* ── 素材预热：字体（含组件按需注入的 @font-face）+ 示例图（含 CSS 背景图） ──
     分两轮：先渲首帧与中段，让不同时刻才挂载的组件把各自字体/图请求出来，再等它们落定。 */
  var WARM_STEP = 6000, WARM_TOTAL = 12000, warmAt = 0;
  function settle(p, ms) {{
    return Promise.race([p, new Promise(function (r) {{ setTimeout(r, ms); }})]);
  }}
  function inBudget() {{ return nowMs() - warmAt < WARM_TOTAL; }}
  function nextFrame() {{
    return new Promise(function (r) {{
      var done = false;
      function fin() {{ if (!done) {{ done = true; r(null); }} }}
      requestAnimationFrame(function () {{ requestAnimationFrame(fin); }});
      setTimeout(fin, 120);   // iframe 不渲染（被父页隐藏）时 rAF 不触发
    }});
  }}
  function fontsSettle() {{
    if (!document.fonts) return Promise.resolve();
    function faces() {{ return Array.prototype.slice.call(document.fonts); }}
    function pending() {{
      return faces().some(function (f) {{ return f.status === 'loading' || f.status === 'unloaded'; }});
    }}
    function kick() {{
      return Promise.all(faces().filter(function (f) {{ return f.status === 'unloaded'; }})
        .map(function (f) {{ return f.load().catch(function () {{}}); }}));
    }}
    function spin() {{
      if (!pending() || !inBudget()) return document.fonts.ready.catch(function () {{}});
      return new Promise(function (r) {{ setTimeout(r, 16); }}).then(kick).then(spin);
    }}
    return settle(Promise.resolve().then(kick).then(spin).catch(function () {{}}), WARM_STEP);
  }}
  function imagesSettle() {{
    var imgs = Array.prototype.slice.call(document.images).map(function (im) {{
      return im.decode ? im.decode().catch(function () {{}}) : Promise.resolve();
    }});
    return settle(Promise.all(imgs).catch(function () {{}}), WARM_STEP);
  }}
  function assetUrls() {{
    var out = [], seen = {{}};
    (function walk(v) {{
      if (typeof v === 'string') {{
        if (v.indexOf('http://') === 0 || v.indexOf('https://') === 0
            || v.indexOf('data:') === 0 || v.indexOf('blob:') === 0
            || v.indexOf('/media?f=') >= 0) {{
          if (!seen[v]) {{ seen[v] = 1; out.push(v); }}
        }}
      }} else if (v && typeof v === 'object') {{
        for (var k in v) {{ if (Object.prototype.hasOwnProperty.call(v, k)) walk(v[k]); }}
      }}
    }})(window.VK_TL);
    return out.slice(0, 24);
  }}
  function preloadUrls(urls) {{
    return settle(Promise.all(urls.map(function (u) {{
      return new Promise(function (res) {{
        var im = new Image();
        im.onload = im.onerror = function () {{ res(null); }};
        im.src = u;
      }});
    }})), WARM_STEP);
  }}
  function renderAt(frames) {{
    return frames.reduce(function (p, f) {{
      return p.then(function () {{
        if (window.__vkfxReady) return null;   // 预热超时已开播：别再抢时间轴
        seekSafe(f); return nextFrame();
      }});
    }}, Promise.resolve());
  }}
  function start() {{
    if (warming === false && ready) return;
    warming = false;
    ready = true;
    window.__vkfxReady = true;   // 父页据此把静图换成活体（预热完才换，不闪不卡）
    if (warmEl) warmEl.hidden = true;
    mode = 'play'; last = -1; t0 = 0;
    clipAudit(0);
  }}
  function warm() {{
    if (warming) return;
    warming = true;
    warmAt = nowMs();
    /* 全片均匀取几帧：只在某个节拍才登场的组件（字体、示例图）也提前备齐 */
    var beats = [0, Math.floor(total * 0.25), Math.floor(total * 0.5), Math.floor(total * 0.75)];
    var chain = Promise.resolve(renderAt(beats))
      .then(fontsSettle).then(imagesSettle)
      .then(function () {{ return preloadUrls(assetUrls()); }})
      .then(function () {{ renderAt(beats); return nextFrame(); }})
      .then(fontsSettle).then(imagesSettle)
      .catch(function () {{}});   // 单环失败不拦后手：宁可带缺图开播，也不把预览卡在「加载中」
    settle(chain, WARM_TOTAL).then(start);   // 总超时兜底
  }}
  if (staticFrame == null) warm();

  function loop(now) {{
    requestAnimationFrame(loop);
    if (!ready || !visible || document.hidden) {{ last = -1; t0 = 0; return; }}
    if (mode === 'static') {{
      if (staticDirty) {{
        staticDirty = false;
        seekSafe(staticFrame);
        clipAudit(0);
      }}
      return;
    }}
    if (!t0) t0 = now;
    var f = Math.floor(((now - t0) / 1000) * fps) % total;   // 30fps 节流：帧号没变不重渲
    if (f === last) return;
    last = window.__vkfxFrame = f;   // 帧号外露：父页/自检想看播到哪一帧
    seekSafe(f);
    clipAudit(CLIP_GAP);
  }}
  requestAnimationFrame(loop);
}})();
</script>
</body></html>
"""
