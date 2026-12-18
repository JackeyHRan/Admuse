"""字幕样式注册表与特效展示开关：登记表、源码目录、可见性口径必须一致。"""
from __future__ import annotations

import pytest


# ── 字幕样式注册表：登记表、源码目录、index.ts 配对 ──────────────────────────

def test_subtitle_style_table_matches_source_tree():
    """一个样式一个文件：STYLES 表的 id、文件名、index.ts 的配对三处必须一致。"""
    from videokit import substyles
    files = {p.stem for p in substyles.styles_dir().glob('*.ts')} - {'index', 'base'}
    assert files, 'substyles 目录里没有样式文件'
    assert substyles.ids() == files
    index = (substyles.styles_dir() / 'index.ts').read_text(encoding='utf-8')
    for sid in files:
        assert f"from './{sid}'" in index, f'index.ts 漏了 {sid} 的 import'
        assert f"['{sid}'," in index, f'index.ts 漏了 {sid} 的配对'


def test_subtitle_preset_params_come_from_registry():
    from videokit import substyles
    assert substyles.params('feed') == {'pop': 1.1, 'karaoke': False}
    assert substyles.params('karaoke_glow')['karaoke'] is True
    assert substyles.params('no_such_style') == {'pop': 1.0, 'karaoke': False}
    with pytest.raises(ValueError, match='不是已登记的字幕样式'):
        substyles.check('no_such_style')


def test_style_table_and_files_must_match(monkeypatch):
    """登记表和样式文件必须一一对应：多一行、少一行都当场报错。"""
    from videokit import substyles
    orig = substyles.STYLES
    monkeypatch.setattr(substyles, '_cache', None)
    ghost = {'id': 'ghost', 'label': '幽灵', 'family': '信息流', 'expose': 'both',
             'doc': 'x', 'hl': 'y', 'params': {'pop': 1.0, 'karaoke': False}, 'order': 99}
    monkeypatch.setattr(substyles, 'STYLES', orig + (ghost,))
    with pytest.raises(ValueError, match='没有对应的样式文件'):
        substyles.presets()
    monkeypatch.setattr(substyles, 'STYLES', orig[:-1])
    with pytest.raises(ValueError, match='样式文件没有登记'):
        substyles.presets()


def test_style_row_validation(monkeypatch):
    """expose 不在枚举里 / params 缺字段 → 报错，不静默降级。"""
    from videokit import substyles
    orig = substyles.STYLES
    monkeypatch.setattr(substyles, '_cache', None)
    monkeypatch.setattr(substyles, 'STYLES', (dict(orig[0], expose='hidden'),) + orig[1:])
    with pytest.raises(ValueError, match='expose'):
        substyles.presets()
    monkeypatch.setattr(substyles, '_cache', None)
    monkeypatch.setattr(substyles, 'STYLES', (dict(orig[0], params={'pop': 1.0}),) + orig[1:])
    with pytest.raises(ValueError, match='params 缺 karaoke'):
        substyles.presets()


def test_retired_style_stays_renderable():
    """expose='none' 的样式不进任何清单（下拉/特效页/文档/报错可选值），但画布里写仍然有效。"""
    from videokit import substyles
    assert 'pill_white' in substyles.ids()
    assert 'pill_white' not in {m['id'] for m in substyles.user_presets()}
    assert 'pill_white' not in {m['id'] for m in substyles.agent_presets()}
    assert 'pill_white' not in substyles.table_markdown()
    assert substyles.check('pill_white')['label']
    assert substyles.params('pill_white') == {'pop': 1.0, 'karaoke': False}


# ── 特效侧同一个字段 ───────────────────────────────────────────────────────

def test_fx_expose_single_switch():
    """特效侧同一个字段：both=界面+Agent，user=只界面，agent=只文档，none=都不列。"""
    from videokit.fx import registry as R
    with pytest.raises(ValueError, match='expose'):
        R.FxSpec(kind='probe', layer='overlay', expose='hidden')
    for k in R.REGISTRY:
        e = R.REGISTRY[k].expose
        assert R.listed(k) == (e in ('both', 'agent'))
        assert R.shelved(k) == (e in ('both', 'user'))
    shelf = {k for _cat, (_n, _d, ks) in R.categories().items() for k in ks}
    assert shelf and all(R.shelved(k) for k in shelf)
    assert not any(R.REGISTRY[k].expose == 'none' for k in shelf)
