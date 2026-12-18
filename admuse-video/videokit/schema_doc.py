"""从数据模型生成 CLI 字段契约。"""
from __future__ import annotations

import ast
from pathlib import Path

from .gen.defaults import DEFAULT_IMAGE_MODEL

# Agent 写画布文件会碰的全部顶层块（按常见阅读顺序）；其余 dataclass 不外露
_CORE = ('Project', 'Shot', 'Cut', 'ImageSpec', 'Fx', 'Sfx', 'BgmCue', 'AudioRef', 'AudioPlan',
         'EditPlan', 'GenPlan', 'RenderPlan', 'SubtitlePolicy', 'PromptBook',
         'Cast', 'Voice')

_MODEL_PATH = Path(__file__).resolve().parent / 'model.py'

_COMMON = {
    'Project': {'title', 'shots', 'images', 'fx', 'sfx', 'cast', 'voices', 'audio', 'subtitle', 'edit', 'render'},
    'Shot': {'id', 'action', 'text', 'duration', 'source', 'refs', 'video_refs', 'cuts', 'voice', 'speaker', 'cps', 'duration_hint'},
    'Cut': {'action', 'text', 'duration', 'speaker', 'cps', 'vo', 'present'},
}


def _default_image_model() -> str:
    """字段契约里显示的默认图片模型：与各入口实际下单值同源。"""
    return DEFAULT_IMAGE_MODEL


def _parse() -> dict[str, dict]:
    """ast 解析 model.py：{类名: {doc, fields:[(name, type, default, comment)]}}。"""
    src = _MODEL_PATH.read_text(encoding='utf-8')
    tree = ast.parse(src)
    lines = src.splitlines()
    out: dict[str, dict] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        if not any(getattr(d, 'id', getattr(d, 'attr', '')) == 'dataclass' for d in node.decorator_list):
            continue
        doc = ast.get_docstring(node) or ''
        fields = []
        for stmt in node.body:
            if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
                continue
            name = stmt.target.id
            try:
                typ = ast.unparse(stmt.annotation)
            except Exception:  # noqa: BLE001
                typ = '?'
            default = ast.unparse(stmt.value) if stmt.value is not None else ''
            # 行尾注释（真源：model.py 字段行 '# …'）；多行字段定义用 end_lineno 对位，
            # 避免向下扫误抓相邻字段的注释（实测 ImageSpec 注释串行 bug）
            end = getattr(stmt, 'end_lineno', stmt.lineno)
            src_line = lines[end - 1] if end <= len(lines) else ''
            comment = src_line.split('#', 1)[1].strip() if '#' in src_line else ''
            fields.append((name, typ, default, comment))
        out[node.name] = {'doc': doc, 'fields': fields}
    # 字段说明只展示公共生产契约，服务选择与非通用能力保留在实现中。
    hidden: dict[str, set[str]] = {}
    notes = {
        ('GenPlan', 'max_parallel'): '视频镜头并发提交数（受你的供应商账号限流约束）',
        ('GenPlan', 'image_parallel'): '图片并发提交数（受你的供应商账号限流约束）',
        ('ImageSpec', 'model'): f'环境默认图片模型（{_default_image_model()}），'
                                f'生产时省略，其他可选见 vk capabilities',
    }
    for class_name, info in out.items():
        info['fields'] = [(n, typ,
                           default, notes.get((class_name, n), comment))
                          for n, typ, default, comment in info['fields']
                          if n not in hidden.get(class_name, ())]
    return out


def classes() -> list[str]:
    """可查的数据类清单（按 Agent 阅读顺序）。"""
    docs = _parse()
    return [c for c in _CORE if c in docs]


def render_class(name: str, *, full: bool = False) -> str:
    """单类字段契约表（多行）。"""
    docs = _parse()
    if name not in docs:
        know = '、'.join(classes())
        raise KeyError(f'model 里没有数据类 {name!r}（可查：{know}）')
    d = docs[name]
    lines = [f'═ {name} ─ {(d["doc"].strip().splitlines() or [""])[0]}']
    doc_body = d['doc'].strip()
    if len(doc_body.splitlines()) > 1:
        lines += ['  ' + ln for ln in doc_body.strip().splitlines()[1:] if ln.strip()][:8]
    fields = d['fields'] if full or name not in _COMMON else [f for f in d['fields'] if f[0] in _COMMON[name]]
    if name == 'Shot':
        lines.append('  起步只写 id + action/text/source + duration；类型自动推断，PromptBook 可省略。')
        lines.append('  shots/cuts 可直接写字段字典；需要定制时用 --full 查其余参数。')
    lines.append(f'  {"常用" if len(fields)<len(d["fields"]) else ""}字段（{len(fields)} 个）：')
    for n, typ, default, comment in fields:
        req = '' if default else '必填'
        typ = typ.replace("typing.", '')
        cell = f'  {n:<14}{typ:<22}{req:<4}{comment}'.rstrip()
        lines.append(cell)
    lines.append(f'  完整 docstring（语义/约束）：vk explain data {name} --full ｜ '
                 f' fx 的 data 字段另走 vk explain fx <kind>')
    return '\n'.join(lines)


def render_full(name: str) -> str:
    """单类完整 docstring + 字段表。"""
    docs = _parse()
    if name not in docs:
        raise KeyError(f'model 里没有数据类 {name!r}')
    d = docs[name]
    doc = d['doc'].strip() or '（无 docstring）'
    return f'═ {name} docstring ─\n{doc}\n\n{render_class(name, full=True)}'


def render_index() -> str:
    """全部数据类一览（一行一类）。"""
    docs = _parse()
    lines = [f'画布文件字段速查（{len(classes())} 个顶层块；详情：vk explain data <类名>，'
             f'--full 看完整语义）']
    for c in classes():
        d = docs[c]
        first = (d['doc'].strip().splitlines() or [''])[0]
        lines.append(f'  {c:<16} {len(d["fields"]):>2} 字段　{first[:60]}')
    lines.append('  引用语法速记：图引用 refs=(\'persona:NAME\'/\'scene:NAME\')；'
                 '成品图 img:NAME；参考视频 video_refs=(VideoRef(asset=…, start=…, end=…) 或路径)；'
                 '锚点 word(\'S01\',\'词\')/shot_at(\'S01\',\'start\')/'
                 'cut_at(\'S01\',3)（机内切实测位）；'
                 '时长= cut 级（261002）：台词 cut 给 cps=5.7 / 静音 beat 给 duration=Seconds(n)，'
                 'Shot 下单时长=Σ 逐 cut beat；旧写法 Shot 级 duration_hint/cps（二选一）保留兼容')
    return '\n'.join(lines)
