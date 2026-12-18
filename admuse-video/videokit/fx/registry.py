"""特效注册及其源码位置。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

ASSETS = Path(__file__).resolve().parent / 'assets'
from ..host import resource_root
PKG_ROOT = resource_root()
FX_SRC = PKG_ROOT / 'fx_src'                          # TSX 真源：fxlayer/（桥）+ src/（组件源码）
TSX_ROOT = FX_SRC / 'src'                             # registry tsx='<module_rel>::<Export>'（module 相对此）
FXLAYER = FX_SRC / 'fxlayer'                          # 零外部动画库桥（esbuild 入口/alias、离线 PSNR 基线）
NODE_ROOT = PKG_ROOT / 'node'                         # node 工具链（package.json + esbuild/react node_modules）


# 展示范围：一个字段说清「给谁看」。校验与渲染永远照常，旧工单/样本不受影响。
#   both  用户界面（资产架/下拉）+ Agent（explain 索引/画布文档）——默认
#   user  只在用户界面显示
#   agent 只给 Agent（界面里不列，文档里作为「其余样式」一句提示）
#   none  不在索引或界面列出
EXPOSE = ('both', 'user', 'agent', 'none')


@dataclass(frozen=True)
class FxSpec:
    kind: str
    layer: str
    schema: dict[str, tuple[type | tuple[type, ...], bool]] = field(default_factory=dict)
    beats: tuple[str, ...] = ()
    doc: str = ''
    fullscreen: bool = False        # 全屏遮挡（互斥排期由 guards.layer 断言）
    expose: str = 'both'            # 展示范围（见上）；改 'none' 只下线入口，不动渲染
    hidden_fields: tuple[str, ...] = ()   # 字段级下线：schema 照旧校验（旧画布可编可渲），
                                          # 但不进 explain 字段表/可粘贴示例，check 给 WARN 引导删除
    needs_assets: tuple[str, ...] = ()   # data 里指向文件的字段（guard 校验存活）
    tsx: str = ''                   # TSX 通道：'<module_rel>::<Export>'（相对 TSX_ROOT_REL）
    group: str = ''                 # 展示一级分组（GROUPS 键）；空 = 所属分类的默认组
    tags: tuple[str, ...] = ()      # 展示/检索标签（与分类默认标签合并，见 tags_of）
    demo: dict | None = None        # 资产架预览示例 data（素材字段写仓库相对路径）
    check: Callable[[dict], list[str]] | None = field(default=None, compare=False, repr=False)
                                    # schema 之外的取值校验（范围/枚举/格式），返回人话问题列表

    def __post_init__(self) -> None:
        if self.expose not in EXPOSE:
            raise ValueError(f'fx {self.kind} 的 expose={self.expose!r} 不在 {EXPOSE}')

    @property
    def tsx_target(self) -> tuple[str, str] | None:
        if not self.tsx:
            return None
        module, _, export = self.tsx.partition('::')
        return module, export

    @property
    def tsx_path(self) -> Path | None:
        t = self.tsx_target
        return (TSX_ROOT / (t[0] + '.tsx')) if t else None


def _s(**kw) -> dict[str, tuple[Any, ...]]:
    """schema 糖：_s(text=(str,True), y=(int,False), top=(int,False,'距顶 px'))"""
    return kw


def _typename(typ: type | tuple[type, ...]) -> str:
    if isinstance(typ, tuple):
        return '|'.join(t.__name__ for t in typ)
    return typ.__name__


def schema_table(kind: str, items: list | None = None, sp: FxSpec | None = None) -> str:
    """渲染一个 kind 的 data 字段契约表（多行）；sp 缺省按注册表查"""
    sp = sp or spec(kind)
    if not sp.schema:
        return f'{kind} 不接收 data 字段（挂上即生效，全部行为内置于组件）'
    rows = items if items is not None else visible_fields(sp)
    lines = [f'{kind} 的 data 字段（{len(rows)} 个）：']
    for n, v in rows:
        typ, req = v[0], v[1]
        d = v[2] if len(v) > 2 else ''
        tag = '必填' if req else '可选'
        lines.append(f'  {n:<14}{_typename(typ):<12}{tag:<4}{d}'.rstrip())
    return '\n'.join(lines)


def visible_fields(sp: FxSpec) -> list[tuple[str, tuple[Any, ...]]]:
    """explain / 字段表 / 可粘贴示例用的字段行：剔除 hidden_fields（下线字段只留校验兼容）"""
    return [(n, v) for n, v in sp.schema.items() if n not in sp.hidden_fields]


CATEGORY_META: dict[str, tuple[str, str]] = {}   # cat_id → (中文名, 一句话说明)；登记序 = categories/ 文件名序
# 资产架一级分组（按画面形态，少而稳）；细分靠标签。分类 = 文件组织 + vk explain --cat 口径
GROUPS: dict[str, str] = {'text': '花字标题', 'card': '卡片贴纸', 'screen': '全屏屏幕',
                          'media': '画面叠层', 'caption': '小字水印'}
_CAT_SHELF: dict[str, tuple[str, tuple[str, ...]]] = {}   # cat_id → (默认分组, 默认标签)
REGISTRY: dict[str, FxSpec] = {}
_KIND_CAT: dict[str, str] = {}                   # kind → cat_id（注册点写死，一个 kind 只属一类）

# 改名兼容别名：旧 kind 名 → 现行 kind 名。旧画布文件/原版 GT manifest 继续可编可渲，
# 但 explain 索引只出现现行名（别名不留给新工单当入口；check 对旧名给 WARN 引导改名）。
ALIASES: dict[str, str] = {
    'hooktitle': 'goldbevelhook',   #改名：金 3D bevel 是 J048 专属样式，通用名害 agent 见「钩子」就抓
    'pointcard': 'emphhook',        #改名：彩描边大字卡归入 emphhook 口径，旧名留兼容（旧工单/样本仍可编可渲）
    'wordpop': 'popword',           #下架：与 popword 同组件同数据形，双名并存收敛成一个入口（旧画布仍可编可渲）
}


def category(cat_id: str, name: str, desc: str, *, group: str, tags: tuple[str, ...] = ()) -> None:
    """类别模块文件头调用一次：登记类目元信息（重复登记 = 复制粘贴事故，当场报错）。
    group/tags = 该类特效在资产架上的默认分组与标签（单个特效可用 FxSpec.group/tags 覆盖/追加）。"""
    if cat_id in CATEGORY_META:
        raise ValueError(f'fx 分类重复登记：{cat_id}')
    if group not in GROUPS:
        raise ValueError(f'fx 分类 {cat_id} 的分组 {group!r} 不在 {sorted(GROUPS)}')
    CATEGORY_META[cat_id] = (name, desc)
    _CAT_SHELF[cat_id] = (group, tuple(tags))


_KIND_RE = re.compile(r'[a-z][a-z0-9_-]*')


def register(spec: FxSpec, cat: str) -> FxSpec:
    """注册一个特效并归入分类 cat（cat 必须已由类别模块头 category() 登记）。

    分类归属在注册点写死 —— 类别文件本身就是索引，不存在「注册表与索引两张皮」。
    """
    if not _KIND_RE.fullmatch(spec.kind):
        raise ValueError(f'fx kind 只能用小写字母开头的小写字母、数字、下划线、连字符：{spec.kind!r}')
    if spec.kind in REGISTRY:
        raise ValueError(f'fx kind 重复注册：{spec.kind}')
    if cat not in CATEGORY_META:
        raise ValueError(f'fx 分类未登记：{cat!r}（{spec.kind} 所在类别模块头部先 category(...)）')
    if spec.group and spec.group not in GROUPS:
        raise ValueError(f'fx {spec.kind} 的分组 {spec.group!r} 不在 {sorted(GROUPS)}')
    REGISTRY[spec.kind] = spec
    _KIND_CAT[spec.kind] = cat
    return spec


def finalize_categories() -> None:
    """categories 包聚合完成后的收口校验：空类（登记了元信息却没挂任何特效）当场报错。"""
    used = set(_KIND_CAT.values())
    empty = [c for c in CATEGORY_META if c not in used]
    if empty:
        raise ValueError(f'fx 空分类（category() 登记了但没有任何 register 挂进来）：{empty}')
    bad = {k: e for k, sp in REGISTRY.items() if sp.demo is not None and (e := validate_data(k, sp.demo))}
    if bad:
        raise ValueError(f'fx 预览示例不符合字段契约：{bad}')


def spec(kind: str) -> FxSpec:
    k = ALIASES.get(kind, kind)     # 改名别名归一（未知名原样走下面的报错）
    if k not in REGISTRY:
        raise KeyError(f'fx kind 未注册：{kind!r}；已注册 {sorted(REGISTRY)}')
    return REGISTRY[k]


# 已注册的特效名（guard / CLI 报错时列可用项）——
# 注意：实际赋值在本文件末尾（类别模块聚合导入之后），此处只留注释锚点。
KINDS: frozenset[str]  # noqa —— 赋值见文件尾（必须在 fx/categories 聚合之后求值）


def kinds() -> frozenset[str]:
    """当前可用的全部特效名"""
    return frozenset(REGISTRY) | frozenset(ALIASES)


def layer_of(kind: str) -> str:
    return spec(kind).layer


# 只有旧舞台（ClassicFX）有组件的 kind：全是已下架的 J061 时代件，集合只减不增。
# 其余已注册 kind（含今后新增的）一律走 VKStage。以前是手写"能进 VKStage"的白名单，
# 新件漏加就整片静默降级到 ClassicFX、丢件（J212/J226）；反过来登记后，新件默认进 VKStage，
# 组件没在 VK_ASSETS 挂上时 VKStage 当场报错，并由 test_stage_engine 在测试期拦下。
CLASSIC_ONLY_KINDS = frozenset({
    'abtable', 'balanced', 'cameraman', 'catalog', 'chapter', 'datahalo', 'doc', 'docscroll',
    'dualreward', 'exec', 'float', 'goldbevelhook', 'loop', 'pathcards', 'quote', 'ringpulse',
    'takeaways',
})


def stage_engine(kinds: set[str], vk_compat: set[str] | None = None) -> str:
    """舞台引擎判据：本片 kind 全集都能在 VKStage 渲染则 'vk'，否则 ''（整片走 ClassicFX）。
    vk_compat = 本单自定义特效（工单 JSX，VKStage 动态挂载）；未注册的 kind 不算能渲染。"""
    kinds = {ALIASES.get(k, k) for k in kinds}   # 别名归一：旧画布的 wordpop/pointcard 等按下架后现行名判
    rest = kinds - (vk_compat or set())
    return 'vk' if kinds and rest <= REGISTRY.keys() and not (rest & CLASSIC_ONLY_KINDS) else ''


def tsx_kinds(want: set[str]) -> dict[str, tuple[str, str]]:
    """本片用到的 **TSX 通道** kind → (module_rel, export)。"""
    out = {}
    for k in sorted(want):
        t = spec(k).tsx_target
        if t:
            out[k] = t
    return out


_ROW_KEYS = ('v', 'cn', 'text', 'k', 'label', 't')
_ROW_FIELDS = ('rows', 'items', 'nodes', 'steps', 'cols', 'head', 'cells', 'chips', 'drops')


def _check_rows(kind: str, name: str, val: list) -> list[str]:
    errs = []
    for i, r in enumerate(val):
        if isinstance(r, str):
            errs.append(
                f'字段 {name} 的第 {i + 1} 项直接写成了字符串 {r!r}，组件只认对象'
                f'（{"/".join(_ROW_KEYS[:3])} 字段），这样写会渲染成空框。'
                f'怎么改：写成 {{"v": {r!r}}}（带标签写 {{"k": "标签", "v": {r!r}}}）')
        elif isinstance(r, dict):
            if not any(k in r for k in _ROW_KEYS):
                errs.append(f'字段 {name} 的第 {i + 1} 项没有任何文字字段'
                            f'（需要 {"/".join(_ROW_KEYS)} 其中之一），会渲染成空框')
        elif not isinstance(r, (int, float)):
            errs.append(f'字段 {name} 的第 {i + 1} 项是 {type(r).__name__}，组件不支持这种写法')
    return errs


def validate_data(kind: str, data: dict) -> list[str]:
    """按 schema 校验 data，返回问题列表"""
    sp = spec(kind)
    errs: list[str] = []
    for name, v in sp.schema.items():
        typ, required = v[0], v[1]
        if name not in data or data[name] is None:
            if required:
                errs.append(f'{kind} 特效缺必填字段 {name}（{sp.doc}）')
            continue
        val = data[name]
        want = typ if isinstance(typ, tuple) else (typ,)
        # float 字段接受 int
        if float in want:
            want = want + (int,)
        if not isinstance(val, want):
            errs.append(f'字段 {name} 应该是 {_typename(typ)}，实际写成了 {type(val).__name__}')
        elif name in _ROW_FIELDS and isinstance(val, list):
            errs += _check_rows(kind, name, val)
    unknown = set(data) - set(sp.schema)
    if unknown:
        errs.append(f'{kind} 特效没有这些字段（未声明字段）：{"、".join(sorted(unknown))}，'
                    f'多半是字段名写错了，写了也不会显示')
    if kind == 'broll':
        # 二选一：src=静态素材路径；shot=生成的 broll 镜头（叠层口径，J092 补）
        if bool(data.get('src')) == bool(data.get('shot')):
            errs.append('broll 特效的 src 和 shot 要二选一、且只写一个：'
                        'src = 现成素材文件路径；shot = 画布里专门生成的 B-roll 镜头 id（该镜头不占主时间轴）')
    if kind == 'pip' and isinstance(data.get('geom'), str) and data['geom'] != 'auto':
        errs.append("pip 特效的 geom 写字符串时只能是 'auto'（自动找人脸位置）；"
                    '手动指定位置写成字典：{镜头id: {cx, cy, w, h}}')
    if kind in ('pointcard', 'emphhook'):
        # text/rows 二选一（+ rows 多行大字卡；kind 改名 emphhook，旧名兼容）
        if not data.get('text') and not data.get('rows'):
            errs.append(f'{kind} 特效的 text 和 rows 至少写一个：单行大字写 text；'
                        '多行大字卡写 rows=[{"v": "…"}]')
    if sp.check is not None and not errs:      # 类型都对了再查取值，避免一处写错报两遍
        errs += sp.check(data)
    if errs:
        errs.append(f'{kind} 特效 data 能写的全部字段：\n{schema_table(kind, sp=sp)}\n'
                    f'  说明和可直接粘贴的示例：vk explain fx {kind}')
    return errs


def check_tsx_assets(repo_root: Path, kinds: Iterable[str] | None = None) -> list[str]:
    """TSX 通道静态体检：module 文件存在 + export 声明存在。kinds 只查这些（check 查本片用到的），
    不给就查全部注册件（doctor 用）。"""
    out = []
    names = REGISTRY if kinds is None else dict.fromkeys(ALIASES.get(k, k) for k in kinds)
    for kind in (k for k in names if k in REGISTRY):
        t = REGISTRY[kind].tsx_target
        if not t:
            continue
        p = TSX_ROOT / (t[0] + '.tsx')
        if not p.exists():
            out.append(f'公共特效 {kind} 的组件源文件不见了（{p}），渲染时这个特效不会出现；'
                       '这是 vk 安装问题，反馈给 vk 维护者')
            continue
        src = p.read_text(encoding='utf-8')
        if f'export const {t[1]}' not in src and f'export function {t[1]}' not in src:
            out.append(f'公共特效 {kind} 的组件文件里没有 {t[1]}（{t[0]}），渲染时这个特效不会出现；'
                       '这是 vk 安装问题，反馈给 vk 维护者')
    return out


def cat_of(kind: str) -> str:
    """kind → cat_id（register 强制归类，这里必然命中）。"""
    if kind not in _KIND_CAT:
        raise KeyError(f'fx kind 未注册：{kind!r}')
    return _KIND_CAT[kind]


def group_of(kind: str) -> str:
    """资产架一级分组：FxSpec.group 优先，否则所属分类默认组"""
    return spec(kind).group or _CAT_SHELF[cat_of(kind)][0]


def tags_of(kind: str) -> tuple[str, ...]:
    """资产架标签：分类默认标签 + FxSpec.tags（+ 全屏遮挡件自动带「全屏」），去重保序"""
    sp = spec(kind)
    out = list(_CAT_SHELF[cat_of(kind)][1]) + list(sp.tags) + (['全屏'] if sp.fullscreen else [])
    return tuple(dict.fromkeys(out))


def listed(kind: str) -> bool:
    """Agent 可见（vk explain fx 索引 / 画布文档）：expose 为 both 或 agent。"""
    return spec(kind).expose in ('both', 'agent')


def shelved(kind: str) -> bool:
    """用户界面可见（资产架 / Studio 下拉）：expose 为 both 或 user。"""
    return spec(kind).expose in ('both', 'user')


def categories() -> dict[str, tuple[str, str, tuple[str, ...]]]:
    """分类索引：cat_id → (中文名, 说明, 该类 kinds——按类别文件内注册序)。
    只含用户界面可见的（both / user）；Agent 索引另用 listed() 过滤。"""
    grouped: dict[str, list[str]] = {c: [] for c in CATEGORY_META}
    for k, c in _KIND_CAT.items():
        if shelved(k):
            grouped[c].append(k)
    return {c: (CATEGORY_META[c][0], CATEGORY_META[c][1], tuple(ks))
            for c, ks in grouped.items()}


# 类别模块（一类一文件，cNN_<类id>.py）在包加载时向上面各表注册——
# import 完成本模块即完成「全特效注册 + 分类聚合 + 收口校验」，缺件/空类/重号当场炸。
from . import categories as _categories  # noqa: E402,F401  # noqa: 副作用导入（注册全部特效）

# 全量特效名快照（聚合后求值；此后不变——特效只能在 import 期注册；含改名别名）
KINDS = frozenset(REGISTRY) | frozenset(ALIASES)

__all__ = ['FxSpec', 'REGISTRY', 'ALIASES', 'KINDS', 'kinds', 'spec', 'layer_of', 'tsx_kinds',
           'stage_engine', 'CLASSIC_ONLY_KINDS', 'validate_data', 'check_tsx_assets', 'schema_table',
           'visible_fields', 'CATEGORY_META', 'GROUPS', 'category', 'register', 'finalize_categories',
           'group_of', 'tags_of', 'cat_of', 'categories', 'listed', 'shelved', 'EXPOSE',
           'ASSETS', 'TSX_ROOT', 'FXLAYER', 'NODE_ROOT']
