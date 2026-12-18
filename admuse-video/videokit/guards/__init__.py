"""videokit.guards —— guard 总装"""
from __future__ import annotations

from pathlib import Path

from .. import media
from ..model import Project
from .base import Finding, Level, Report, REGISTRY, err, guard, info, warn
from .output import OUTPUT_GUARDS
from .static import STATIC_GUARDS, check_fx_bounds
from .timeline import TIMELINE_GUARDS, _EdgeFitMeasurements


@media.probe_scope()
def run_static_guards(project: Project, *, repo_root: Path | None = None,
                      data_path: Path | None = None) -> Report:
    rep = Report([])
    for fn in STATIC_GUARDS:
        rep.extend(fn(project, repo_root=repo_root, data_path=data_path))
    return rep


def run_timeline_guards(project: Project, tl) -> Report:
    rep = Report([])
    # Bounds is a design-time check, but compile/render must enforce it too:
    # otherwise a bad top/width only surfaces after a render was paid for.
    rep.extend(check_fx_bounds(project))
    with _EdgeFitMeasurements(project, tl) as measurements:
        for fn in TIMELINE_GUARDS:
            kwargs = ({'_measurements': measurements}
                      if getattr(fn, 'guard_code', '') in ('FX.edge', 'FX.fit') else {})
            rep.extend(fn(project, tl, **kwargs))
    return rep


def run_output_guards(project: Project, tl, out_path: Path) -> Report:
    rep = Report([])
    for fn in OUTPUT_GUARDS:
        rep.extend(fn(project, tl, out_path))
    return rep


def run_all(project: Project, tl=None, *, repo_root: Path | None = None,
            out_path: Path | None = None, data_path: Path | None = None) -> Report:
    rep = run_static_guards(project, repo_root=repo_root, data_path=data_path)
    if tl is not None:
        rep.extend(run_timeline_guards(project, tl).findings)
        if out_path is not None:
            rep.extend(run_output_guards(project, tl, out_path).findings)
    return rep


def guard_codes() -> list[str]:
    return sorted(REGISTRY)


__all__ = ['Report', 'Finding', 'Level', 'run_static_guards', 'run_timeline_guards',
           'run_output_guards', 'run_all', 'guard_codes', 'REGISTRY',
           'guard', 'err', 'warn', 'info']
