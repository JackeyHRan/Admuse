"""Guard helpers shared by static and timeline checks.

The out-of-bounds checks must name both the shot and the canvas field that
caused the overflow.  Keep the naming in one place so `vk check`, `vk compile`
and the DOM-measured `FX.edge` / `FX.fit` reports agree.
"""
from __future__ import annotations

from typing import Any

_POSITION_FIELDS = ('top', 'y0', 'bottom', 'dy', 'y')
_X_FIELDS = ('left', 'right', 'x', 'side', 'width')


def anchor_shot(anchor: Any) -> str:
    """Return the shot owning an anchor, or ``''`` when the anchor has none."""
    shot = getattr(anchor, 'shot', None)
    return str(shot) if shot else ''


def fx_shot(project: Any, fx_id: str) -> str:
    """Return the shot of a declared Fx by id (compiled events only carry the id)."""
    for fx in getattr(project, 'fx', ()) or ():
        if getattr(fx, 'id', None) == fx_id:
            return anchor_shot(getattr(fx, 'start', None))
    return ''


def field_hint(data: Any, *, vertical: bool = False, horizontal: bool = False) -> list[str]:
    """Name the data field(s) that can move a box out of the canvas.

    This is deliberately a hint, not a proof: the box geometry is an estimate.
    The check still blocks, but the message tells the author which knob to turn
    (``data.top`` for a floatcard, ``data.width`` for a too-wide card, ...).
    """
    if not isinstance(data, dict):
        return []
    out: list[str] = []
    if vertical:
        for key in _POSITION_FIELDS:
            if key in data:
                out.append(f'data.{key}={data[key]!r}')
                break
    if horizontal:
        for key in _X_FIELDS:
            if key in data:
                out.append(f'data.{key}={data[key]!r}')
                break
    return out


def outside(box: tuple[float, float, float, float], width: float, height: float,
            *, tolerance: float = 1.0) -> tuple[bool, bool]:
    """Return ``(vertical, horizontal)`` overflow flags for a ``(l,t,r,b)`` box."""
    l, t, r, b = box
    return (t < -tolerance or b > height + tolerance,
            l < -tolerance or r > width + tolerance)
