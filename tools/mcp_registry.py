#!/usr/bin/env python3
"""The MCP registry, composed from the server itself — the source half of
the mcp_doc guard (tools/mcp_doc.py).

The guard holds design/mcp-server.md against the registry; this module is
where the registry side of that comparison is composed, exactly as
`depthdriver.mcp.server.Server` composes it: since the surface
consolidated (issue #563), the served tools are the root tools, one per
family, composed by the server's own `_root_tools`; the operations under
them compose from the same family lists. It also reads the server's own
write classification — the `_need_write` gate, the `IMG_LOOK_ONLY` set,
the names `_img_writes` branches on — that the prose check
(tools/mcp_prose.py) holds the doc's read-only section against.

Split out of tools/mcp_doc.py for the file cap (issue #1624); the guard's
public surface still lives on tools/mcp_doc.py, which re-exports these
names.
"""
from __future__ import annotations

import inspect
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def hand_tools() -> list:
    """The hand-registered tools, composed exactly as the server composes them."""
    from depthdriver.mcp import server as mcp_server

    return (mcp_server._data_tools() + mcp_server._catalog_tools()
            + mcp_server._build_tools() + mcp_server._check_tools()
            + mcp_server._job_tools() + mcp_server._tune_tools()
            + mcp_server._status_tools()
            + mcp_server._feedback_tools() + mcp_server._server_tools())


def registry_tools() -> list[tuple[str, str]]:
    """(name, description) for every tool `dd mcp` serves, in tools/list order.

    Composed exactly as depthdriver.mcp.server.Server composes its served
    surface: the root tools, one per family (issue #563).
    tests/unit/test_mcp_doc.py holds this list against a live server's
    tools/list, so the composition itself cannot drift from the server.
    """
    from depthdriver.mcp import server as mcp_server

    return [(t.name, t.description) for t in mcp_server._root_tools()]


def registry_ops() -> list[tuple[str, str, str]]:
    """(root, op name, description) for every operation under the roots.

    The operations are the doc's group sections' subject matter since the
    consolidation (issue #563): the prose check holds every hand-registered
    operation described, under its own name, exactly as it held the tools
    when the tools were the operations.
    """
    from depthdriver.mcp import server as mcp_server

    return [(family, tool.name, tool.description)
            for family, _purpose, ops in mcp_server._family_ops()
            for tool in ops.values()]


def registry_writers() -> set[str]:
    """The hand-registered tools that write: their handlers call the
    server's own `_need_write` gate, so the gate is the source the
    read-only section's write list is held against."""
    return {t.name for t in hand_tools() if "_need_write" in inspect.getsource(t.handler)}


def img_classification() -> tuple[set[str], set[str]]:
    """(look-only, conditional) `dd img` tool names, from the server's own
    classification: the `IMG_LOOK_ONLY` set, and the names `_img_writes`
    branches on (they write only when their arguments ask for an output)."""
    from depthdriver.mcp import server as mcp_server

    conditional = set(re.findall(r'name == "([a-z0-9-]+)"',
                                 inspect.getsource(mcp_server._img_writes)))
    return set(mcp_server.IMG_LOOK_ONLY), conditional
