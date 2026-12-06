"""`dd mcp`: start the MCP server for agents (docs/design/part-b.md §3.5a).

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


def cmd_mcp(args) -> int:
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        print(f"{NAME}: {exc}", file=sys.stderr)
        return 1
    game = load_game(root)
    return serve(Backend(game), write=args.write, by=args.by)


def add_parser(sub) -> None:
    s = sub.add_parser("mcp", help="MCP server for agents: the whole system over one local stdio connection "
                                    "(read-only unless --write)")
    s.add_argument("--game", help="the game folder (default: this folder or its parents)")
    s.add_argument("--write", action="store_true", help="allow writes (default: read-only)")
    s.add_argument("--by", help="who writes are signed as (default: [me] name in the host file)")
    s.set_defaults(fn=cmd_mcp)
