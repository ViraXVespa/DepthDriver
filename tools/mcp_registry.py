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
            + mcp_server._generate_tools()
            + mcp_server._status_tools()
            + mcp_server._feedback_tools() + mcp_server._server_tools())


def registry_tools() -> list[tuple[str, str]]:
    """(name, description) for every tool `dd mcp` serves, in tools/list order.

    Composed exactly as depthdriver.mcp.server.Server composes its served
    surface: the root tools, one per family (issue #563). The MCP doc
    inventory guard holds the registry against the server doc, so the
    composition itself cannot drift from the documented surface.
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


# The list operations (issue #1925): every hand-registered operation
# whose result is an enumeration of a collection — the result's
# payload is the rows. The pagination contract in design/mcp-server.md
# holds each of them to one of two shapes: paged (its input schema
# carries limit and offset, mechanically read by paged_ops()), or
# named in the doc's exemption list, each bounded by its own ask, by
# one subject, or as the account of the call's own act. A new
# operation that enumerates a collection is added here in the same
# change that registers it, and the prose check fails until this set
# equals the paged set plus the doc's exemptions — so a list
# operation can no longer land unpaged unnoticed, the way the eleven
# of issue #1925 did. Single records and single report or verdict
# objects (get, refs, voice, prompt, check, generation_report, ...)
# are not list operations: their lists are fields of the one thing
# returned, not an enumeration of a collection.
LIST_OPS = frozenset({
    # Paged since before the contract was audited.
    "find", "pairs", "links", "video_sources", "audio_sources",
    "catalog_actions", "catalog_workflows", "bricks", "packs",
    "derivations",
    "scenarios", "build_section", "roadmap", "jobs", "verify",
    "feedback",
    # Paged by issue #1925.
    "flags", "conditions", "refs_families", "refs_rules",
    "refs_associations", "refs_fills", "voice_rules",
    "catalog_types", "smoke_coverage", "status", "bench_report",
    # Exempt: named in design/mcp-server.md's pagination list.
    "find_scenarios", "get_many", "set_many", "set_fields", "graph",
    "suggest_tags", "tag_pool", "art_needs", "build",
    "audio_diarize", "refs_ingest", "audio_batch", "audio_backfill",
})


def paged_ops() -> set[str]:
    """The hand-registered operations whose input schema carries the
    pagination contract's limit and offset arguments."""
    out = set()
    for t in hand_tools():
        props = t.schema.get("properties", {})
        if "limit" in props and "offset" in props:
            out.add(t.name)
    return out


def img_classification() -> tuple[set[str], set[str]]:
    """(look-only, conditional) `dd img` tool names, from the server's own
    classification: the `IMG_LOOK_ONLY` set, and the names `_img_writes`
    branches on (they write only when their arguments ask for an output)."""
    from depthdriver.mcp import server as mcp_server

    conditional = set(re.findall(r'name == "([a-z0-9-]+)"',
                                 inspect.getsource(mcp_server._img_writes)))
    return set(mcp_server.IMG_LOOK_ONLY), conditional
