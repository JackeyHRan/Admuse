"""字幕样式注册表。

样子（STYLE 对象）在 fx_src/src/subtitle/substyles/<id>.ts，一个样式一个文件，文件名即 id；
名单、说明、排版参数与展示范围集中在下面的 STYLES 表，和特效注册表同一套 expose 口径。
Python 校验、画布文档、Studio 下拉与特效页都读这里，TSX 侧只按 id 取 STYLE，不重复存元信息。

加一个样式：substyles/ 下新建 <id>.ts（导出 STYLE），再在 STYLES 表加一行；两边对不上直接报错。
"""
from __future__ import annotations

import re
from typing import Any

from .fx.registry import EXPOSE, TSX_ROOT

# expose 与特效注册表同义（见 fx/registry.py）：
#   both  用户界面（下拉/特效页）+ Agent（画布文档）
#   agent 只在 Agent 文档里作为「其余样式」提一句
#   user  只在用户界面（暂未用到）
#   none  都不列；工单里写了仍照常渲染（老工单与样本不变）
STYLES: tuple[dict[str, Any], ...] = (
    {'id': 'stroke_shadow', 'label': '描边阴影', 'family': '复刻参考片', 'expose': 'both',
     'doc': '白字细黑描边柔影（默认）', 'hl': '暖黄',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 10},
    {'id': 'stroke', 'label': '描边阴影（旧名）', 'family': '复刻参考片', 'expose': 'agent',
     'doc': '同 stroke_shadow', 'hl': '暖黄',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 11},
    {'id': 'stroke_hard', 'label': '硬描边', 'family': '复刻参考片', 'expose': 'agent',
     'doc': '白字 + 4px 纯黑描边、无投影（只在复刻老片时用）', 'hl': '暖黄',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 12},
    {'id': 'plate', 'label': '半透明底板', 'family': '复刻参考片', 'expose': 'agent',
     'doc': '白字 + 深色半透明底板', 'hl': '暖黄',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 13},
    {'id': 'pill', 'label': '深色胶囊', 'family': '复刻参考片', 'expose': 'agent',
     'doc': '白字 + 深色圆角胶囊', 'hl': '亮黄',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 14},
    {'id': 'gold', 'label': '金字', 'family': '复刻参考片', 'expose': 'agent',
     'doc': '金色字黑描边柔影', 'hl': '白字',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 15},
    {'id': 'plain', 'label': '无样式', 'family': '复刻参考片', 'expose': 'agent',
     'doc': '白字，无描边无底板（贴参考片原字幕）', 'hl': '亮黄',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 16},
    {'id': 'feed', 'label': '信息流白字', 'family': '信息流', 'expose': 'both',
     'doc': '白字黑描边硬投影（在投素材最常见）',
     'hl': '金色渐变（亮黄→橙）黑描边，略放大、说到时弹一下',
     'params': {'pop': 1.1, 'karaoke': False}, 'order': 20},
    {'id': 'feed_yellow', 'label': '信息流黄字', 'family': '信息流', 'expose': 'both',
     'doc': '暖黄字黑描边硬投影',
     'hl': '焰色渐变（橙→朱红），白内描边 + 深外描边',
     'params': {'pop': 1.1, 'karaoke': False}, 'order': 30},
    {'id': 'feed_burst', 'label': '信息流白字·弹字', 'family': '信息流', 'expose': 'agent',
     'doc': '同 feed，每行第一处强调另在字幕上方弹出倾斜大字，停到行尾',
     'hl': '金色渐变，同上',
     'params': {'pop': 1.1, 'karaoke': False}, 'order': 31},
    {'id': 'feed_burst_flame', 'label': '信息流黄字·弹字', 'family': '信息流', 'expose': 'agent',
     'doc': '同 feed_yellow，每行第一处强调另在字幕上方弹出倾斜大字，停到行尾',
     'hl': '焰色渐变，同上',
     'params': {'pop': 1.1, 'karaoke': False}, 'order': 32},
    {'id': 'pill_white', 'label': '白底胶囊', 'family': '信息流', 'expose': 'none',
     'doc': '米白圆角底板深灰字', 'hl': '朱红',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 40},
    {'id': 'pill_yellow', 'label': '白底胶囊·黄底', 'family': '信息流', 'expose': 'agent',
     'doc': '暖黄圆角底板深灰字', 'hl': '朱红',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 41},
    {'id': 'karaoke_glow', 'label': '卡拉OK高亮', 'family': '逐字点亮', 'expose': 'both',
     'doc': '逐字点亮：未读灰白 → 已读白 → 在读纯白微放大，墨绿细描边薄荷柔光', 'hl': '琥珀',
     'params': {'pop': 1.0, 'karaoke': True}, 'order': 50},
    {'id': 'karaoke_soft', 'label': '卡拉OK高亮·黑描边', 'family': '逐字点亮', 'expose': 'agent',
     'doc': '逐字点亮，黑描边 + 硬投影', 'hl': '琥珀',
     'params': {'pop': 1.0, 'karaoke': True}, 'order': 51},
    {'id': 'neon_green', 'label': '荧光绿发光', 'family': '强调', 'expose': 'both',
     'doc': '黑字 + 荧光泛光：泛光沿行由两端荧光绿过渡到中段白，近字浓、远处散', 'hl': '纯白',
     'params': {'pop': 1.0, 'karaoke': False}, 'order': 60},
)

_ID_RE = re.compile(r'^[a-z][a-z0-9_]*$')
_DEFAULT_PARAMS = {'pop': 1.0, 'karaoke': False}
_cache: tuple[dict[str, Any], ...] | None = None


def styles_dir():
    return TSX_ROOT / 'subtitle' / 'substyles'


def _fail(style_id: str, why: str, how: str) -> None:
    raise ValueError(f'字幕样式 {style_id!r}：{why} → {how}')


def _validate_row(row: dict[str, Any], seen: set[str]) -> None:
    sid = row.get('id')
    if not isinstance(sid, str) or not _ID_RE.fullmatch(sid):
        raise ValueError(f'字幕样式行格式不对（id={sid!r}）：id 只能用小写字母、数字、下划线，'
                         f'且与样式文件名相同 → 见 substyles.py 的 STYLES 表')
    if sid in seen:
        _fail(sid, 'id 重复', 'STYLES 表里每个 id 只能出现一次')
    for key in ('label', 'family', 'doc', 'hl'):
        if not isinstance(row.get(key), str) or not row[key]:
            _fail(sid, f'缺 {key} 或不是非空字符串', '补齐 STYLES 表里这一列')
    if row.get('expose') not in EXPOSE:
        _fail(sid, f'expose={row.get("expose")!r} 不在 {EXPOSE}',
              "按展示范围填 both（界面+Agent）/ agent（只文档）/ user（只界面）/ none（都不列）")
    params = row.get('params')
    if not isinstance(params, dict):
        _fail(sid, 'params 不是对象', "写成 {'pop': 1.0, 'karaoke': False}")
    for key in ('pop', 'karaoke'):
        if key not in params:
            _fail(sid, f'params 缺 {key}', f'补 {key}')
    if isinstance(params['pop'], bool) or not isinstance(params['pop'], (int, float)):
        _fail(sid, 'params.pop 不是数字', 'pop 写强调字放大倍率，如 1.1')
    if not isinstance(params['karaoke'], bool):
        _fail(sid, 'params.karaoke 不是 true/false', '逐字点亮样式写 True，其余 False')
    order = row.get('order')
    if isinstance(order, bool) or not isinstance(order, (int, float)):
        _fail(sid, 'order 不是数字', '按展示顺序填数字（小的在前）')


def _presets() -> tuple[dict[str, Any], ...]:
    global _cache
    if _cache is not None:
        return _cache
    d = styles_dir()
    files = {p.stem for p in d.glob('*.ts')} - {'index', 'base'} if d.is_dir() else set()
    seen: set[str] = set()
    rows = []
    for row in STYLES:
        _validate_row(row, seen)
        sid = row['id']
        seen.add(sid)
        if sid not in files:
            _fail(sid, '没有对应的样式文件',
                  f'在 {d.name}/ 下新建 {sid}.ts（导出 STYLE），或把这行从 STYLES 表删掉')
        rows.append(row)
    missing = files - seen
    if missing:
        raise ValueError(f'样式文件没有登记：{"、".join(sorted(missing))} → '
                         f'在 substyles.py 的 STYLES 表补一行（id 与文件名相同）')
    out = tuple(dict(r, params=dict(r['params'])) for r in sorted(rows, key=lambda r: (r['order'], r['id'])))
    _cache = out
    return out


def presets() -> list[dict[str, Any]]:
    """全部样式（含已停用的，按 order 排序）。"""
    return [dict(m) for m in _presets()]


def user_presets() -> list[dict[str, Any]]:
    """用户界面能选的样式（Studio 下拉 / 特效页卡片）。"""
    return [m for m in presets() if m['expose'] in ('both', 'user')]


def agent_presets() -> list[dict[str, Any]]:
    """Agent 能用的样式（画布文档、报错里的可选值）。"""
    return [m for m in presets() if m['expose'] in ('both', 'agent')]


def ids() -> frozenset[str]:
    return frozenset(m['id'] for m in presets())


def meta(style: str) -> dict[str, Any] | None:
    return next((m for m in presets() if m['id'] == style), None)


def params(style: str) -> dict[str, Any]:
    """排版参数（强调字放大倍率、是否逐字点亮）；未登记的样式走默认值。"""
    m = meta(style)
    return dict(m['params']) if m else dict(_DEFAULT_PARAMS)


def check(style: str, where: str = 'SubtitlePolicy.style') -> dict[str, Any]:
    """校验样式名；不认识就报错并列出可选的（已停用的样式不列）。"""
    m = meta(style)
    if m is None:
        known = '、'.join(m['id'] for m in agent_presets())
        raise ValueError(f'{where}={style!r} 不是已登记的字幕样式 → 可选：{known}')
    return m


def table_markdown() -> str:
    """画布文档用的样式表（由 STYLES 表生成，文档里用占位符引用）。"""
    rows = ['| 预设 | 样子 | 强调字（`【】`） |', '|---|---|---|']
    for m in user_presets():
        rows.append(f"| `{m['id']}` | {m['doc']} | {m['hl']} |")
    extra = [m for m in presets() if m['expose'] == 'agent']
    if extra:
        rows.append('')
        rows.append('其余样式（不在下拉里，需要时直接写）：'
                    + '、'.join(f"`{m['id']}`" for m in extra) + '。')
    return '\n'.join(rows)
