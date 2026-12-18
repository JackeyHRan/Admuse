"""Studio entrypoint.

    python -m server --port 8877 --workspace ./workspace [--host 127.0.0.1]

Run from the `studio/` directory (the parent of this package). The workspace holds sessions,
jobs (production/jobs), assets and skills; it is created on first start. Code is never written there
except a `.muse/skills/admuse-video` link to the bundled skill.

Identity: single local user by default. Set ADMUSE_STUDIO_TOKEN to require
`Authorization: Bearer <token>` (or `?token=` once in the browser) for remote access.
LLM config: server/models.json if present, else server/models.example.json (TokenHub by default;
export TOKENHUB_API_KEY_PERSONAL).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m server", description="admuse-video-agent Studio")
    parser.add_argument("--port", type=int, default=int(os.environ.get("STUDIO_PORT", "8877")))
    parser.add_argument("--host", default=os.environ.get("STUDIO_HOST", "127.0.0.1"),
                        help="bind address; use 0.0.0.0 only together with ADMUSE_STUDIO_TOKEN")
    parser.add_argument("--workspace", default=os.environ.get("STUDIO_WORKSPACE", "./workspace"))
    parser.add_argument("--prefix", default=os.environ.get("STUDIO_URL_PREFIX", ""),
                        help="URL prefix when served behind a reverse proxy, e.g. /studio")
    args = parser.parse_args(argv)

    workspace = Path(args.workspace).expanduser().resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    os.environ["STUDIO_HOST"] = args.host
    os.environ["STUDIO_WORKSPACE"] = str(workspace)
    os.environ.setdefault("STUDIO_PRIVATE_ROOT", str(workspace / ".studio-private"))
    os.environ["STUDIO_URL_PREFIX"] = args.prefix
    from .common import CODE_DIR, VIDEOKIT_DIR, ensure_dirs
    for entry in (str(CODE_DIR), str(VIDEOKIT_DIR)):
        if entry not in sys.path:
            sys.path.insert(0, entry)
    os.environ["PYTHONPATH"] = os.pathsep.join(
        p for p in (str(CODE_DIR), str(VIDEOKIT_DIR), os.environ.get("PYTHONPATH", "")) if p)
    if args.host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get("ADMUSE_STUDIO_TOKEN"):
        print("[studio] warning: binding a non-loopback address without ADMUSE_STUDIO_TOKEN; "
              "anyone who can reach this port acts as the local user", file=sys.stderr)

    ensure_dirs()
    import uvicorn
    uvicorn.run("server.app:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
