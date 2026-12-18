"""videokit.guards —— 常见问题检查（需求 3 / 需求 10）"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable


class Level(str, Enum):
    ERROR = 'ERROR'
    WARN = 'WARN'
    INFO = 'INFO'          # 追溯用：默认行为确认、跳查记录，只在 -v 报告里出现


# 报告面向 Agent 与用户：只说要不要处理。默认行为（尺寸合规、声画等长、本片没有字幕…）
# 不占版面；规则代号/出处/跳查记录只在 verbose 里出现。
_SECTION = {
    Level.ERROR: ('必须修改', '不改无法提交/渲染'),
    Level.WARN: ('建议检查', '不挡提交'),
    Level.INFO: ('追溯', '只在 -v 报告里显示'),
}
_MARK = {Level.ERROR: '✗', Level.WARN: '!', Level.INFO: '·'}
PASS_HEAD = '检查通过'
FAIL_HEAD = '检查不通过'


@dataclass(frozen=True)
class Finding:
    level: Level
    code: str
    msg: str
    fix: str = ''
    source: str = ''          # 出处：经验编号 / 坑编号（只在 verbose 报告里显示）

    def format(self, *, verbose: bool = False, with_fix: bool = True) -> str:
        s = f'{_MARK[self.level]} {self.msg}'
        if verbose:
            s += f'〔{self.code}' + (f'；出处 {self.source}' if self.source else '') + '〕'
        if with_fix and self.fix:
            s += f'\n  怎么改：{self.fix}'
        return s

    def __str__(self) -> str:
        return self.format()


@dataclass
class Report:
    findings: list[Finding]

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.level is Level.ERROR]

    @property
    def warns(self) -> list[Finding]:
        return [f for f in self.findings if f.level is Level.WARN]

    @property
    def infos(self) -> list[Finding]:
        return [f for f in self.findings if f.level is Level.INFO]

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(self, *f: Finding) -> None:
        self.findings.extend(f)

    def extend(self, fs) -> None:
        self.findings.extend(fs)

    def summary(self, *, verbose: bool = False) -> str:
        n_e, n_w, n_i = len(self.errors), len(self.warns), len(self.infos)
        rest = '，'.join(x for x in (f'{n_w} 条建议检查' if n_w else '',
                                     f'{n_i} 条追溯' if n_i and verbose else '') if x)
        if not self.ok:
            return f'{FAIL_HEAD}：{n_e} 个问题必须先改' + (f'（另有 {rest}）' if rest else '')
        if n_w:
            return f'{PASS_HEAD}：没有必须修改的问题，有 {rest}（不挡提交）'
        return f'{PASS_HEAD}：没有发现问题' + (f'（{rest}）' if rest else '')

    def render(self, *, max_items: int = 60, verbose: bool = False) -> str:
        lines = [self.summary(verbose=verbose)]
        shown = 0
        wanted = [f for f in self.findings if verbose or f.level is not Level.INFO]
        for level in Level:
            if level is Level.INFO and not verbose:
                continue
            group = [f for f in wanted if f.level is level]
            if not group:
                continue
            title, note = _SECTION[level]
            lines.append(f'{title}（{len(group)} 条，{note}）：')
            for i, f in enumerate(group):
                if shown >= max_items:
                    break
                shown += 1
                # 同规则同修法的连续条目只在最后一条后写一次修法
                nxt = group[i + 1] if i + 1 < len(group) else None
                same_fix = nxt is not None and nxt.code == f.code and nxt.fix == f.fix
                body = f.format(verbose=verbose, with_fix=not same_fix)
                lines.append('  ' + body.replace('\n', '\n  '))
        if len(wanted) > shown:
            lines.append(f'  ……还有 {len(wanted) - shown} 条未列出（vk check 看完整报告）')
        return '\n'.join(lines)


GuardFn = Callable[..., list[Finding]]
REGISTRY: dict[str, tuple[GuardFn, str]] = {}


def guard(code: str, doc: str = ''):
    """注册一个 guard。code 用于 CLI 单独跑 / 反例测试点名。"""
    def deco(fn: GuardFn) -> GuardFn:
        if code in REGISTRY:
            raise ValueError(f'guard code 重复：{code}')
        REGISTRY[code] = (fn, doc or (fn.__doc__ or '').strip().split('\n')[0])
        fn.guard_code = code            # type: ignore[attr-defined]
        return fn
    return deco


def err(code: str, msg: str, fix: str = '', source: str = '') -> Finding:
    return Finding(Level.ERROR, code, msg, fix, source)


def warn(code: str, msg: str, fix: str = '', source: str = '') -> Finding:
    return Finding(Level.WARN, code, msg, fix, source)


def info(code: str, msg: str, source: str = '') -> Finding:
    return Finding(Level.INFO, code, msg, '', source)


def subtitle_px(project):
    """字幕策略换算成成片像素（竖版包装规范：点位/字号 × 画面高/1280）。

    真 Project 走 SubtitlePolicy.resolved()；守卫测试里的替身对象没有 resolved()/render
    时原样返回，几何按替身给的坐标判。
    """
    sub = getattr(project, 'subtitle', None) if project is not None else None
    render = getattr(project, 'render', None) if project is not None else None
    if sub is None or render is None or not hasattr(sub, 'resolved'):
        return sub
    return sub.resolved(render)


__all__ = ['Level', 'Finding', 'Report', 'guard', 'err', 'warn', 'info', 'REGISTRY',
           'PASS_HEAD', 'FAIL_HEAD', 'subtitle_px']
