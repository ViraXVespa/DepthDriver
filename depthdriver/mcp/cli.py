"""`dd mcp`: start the MCP server for agents (docs/design/mcp-server.md).

Local only: standard input/output, no network socket. Read-only unless
started with `--write`.
"""
from __future__ import annotations

import sys

from depthdriver import NAME
from depthdriver.config.find import GameNotFound, find_game
from depthdriver.config.load import load_game
from depthdriver.mcp.server import serve, serve_refusal
from depthdriver.studio.backend import Backend


def cmd_mcp(args) -> int:
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        print(f"{NAME}: {exc}", file=sys.stderr)
        # The caller on the protocol stream is owed the same diagnosis
        # in band (issue #2061): an MCP client reads the stream, not
        # stderr, and a process that simply exits reads as a server
        # that died without a reason. On a terminal there is no such
        # caller — exit at once, as before.
        try:
            interactive = sys.stdin.isatty()
        except (AttributeError, ValueError):
            interactive = False
        if not interactive:
            serve_refusal(f"{NAME}: {exc}")
        return 1
    game = load_game(root)
    # The studio server stack is imported here, not at module level:
    # every other dd command paid for it on startup though only this
    # one can ask for practice mode (issue #1214).
    from depthdriver.studio.server import simulate_on

    if args.simulate or simulate_on():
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
