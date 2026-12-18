"""Request redaction helpers shared by the ledger, CLI and raw generator.

Public backends need no redaction; these keep one place to add it if a backend ever does.
"""
from __future__ import annotations


def public_request(request: dict) -> dict:
    """Request snapshot as recorded locally (no redaction is needed for the public backends)."""
    return dict(request or {})


def public_error(error, request: dict | None = None) -> str:
    """Render an error for the user (no internal paths need stripping any more)."""
    return str(error)


__all__ = ['public_request', 'public_error']
