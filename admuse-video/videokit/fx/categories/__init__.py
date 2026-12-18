"""videokit.fx.categories —— 特效分类目录（**分类即目录**：一类一文件）"""
from __future__ import annotations

import importlib
import pkgutil

for _m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
    if not _m.name.startswith('_'):
        importlib.import_module(f'.{_m.name}', __name__)

from ..registry import finalize_categories

finalize_categories()
