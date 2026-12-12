"""`dd mcp`: start the MCP server for agents (docs/design/mcp-server.md).

Local only: standard input/output, no network socket. Read-only unless
started with `--write`.
"""
from __future__ import annotations

import sys

from depthdriver import NAME
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.load import load_game
from depthdriver.mcp.server import serve
from depthdriver.studio.backend import Backend

# The environment keys studio.server's simulate_on reads. They are
# named here only as the gate for the lazy import below: when neither
# the flag nor any key is set, a plain spawn never imports the studio
# server stack at all (issue #1214). simulate_on itself still decides.
_SIMULATE_ENVS = ("DD_SIMULATE", "WDB_PIPELINE_SIMULATE")


def _simulate(args) -> bool:
    import os

    if not (args.simulate
            or any(str(os.environ.get(k, "")).strip() for k in _SIMULATE_ENVS)):
        return False
    from depthdriver.studio.server import simulate_on

    return bool(args.simulate or simulate_on())


def cmd_mcp(args) -> int:
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        print(f"{NAME}: {exc}", file=sys.stderr)
        return 1
    game = load_game(root)
    if _simulate(args):
        from depthdriver.studio.sim import SimBackend

        backend = SimBackend(game)
    else:
        backend = Backend(game)
    return serve(backend, write=args.write, by=args.by)


def add_parser(sub) -> None:
    s = sub.add_parser("mcp", help="MCP server for agents: the whole system over one local stdio connection "
                                    "(read-only unless --write)")
    s.add_argument("--game", help="the game folder (default: this folder or its parents)")
    s.add_argument("--write", action="store_true", help="allow writes (default: read-only)")
    s.add_argument("--simulate", action="store_true",
                   help="practice mode: separate store, fake jobs, no GPU (also DD_SIMULATE=1)")
    s.add_argument("--by", help="who writes are signed as (default: [me] name in the host file)")
    s.set_defaults(fn=cmd_mcp)
