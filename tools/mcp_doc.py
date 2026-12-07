#!/usr/bin/env python3
"""Keep docs/design/mcp-server.md's tool inventory equal to the MCP registry.

The inventory table is generated from the same tool lists the server itself
composes in `depthdriver/mcp/server.py` (the hand-registered groups plus the
`img_*` tools built from the `dd img` argument definitions) — the registry is
the only complete list, and the doc once silently omitted seven registered
tools (the scenario tools, smoke coverage, tag suggestions, the data export)
because its tables were a second, hand-kept copy. Now the registry is the
only copy of the name list:

- `python tools/mcp_doc.py` checks the inventory table in
  docs/design/mcp-server.md against the registry and fails when they differ.
- `python tools/mcp_doc.py --write` rewrites the table in place.

Only the inventory table is generated; the group sections around it, with
their argument and return detail, are hand-written. Run by
tools/check_pr.py (the check; never the write).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

DOC = REPO / "docs" / "design" / "mcp-server.md"
HEADER = "| Tool | What it does |"


def registry_tools() -> list[tuple[str, str]]:
    """(name, description) for every tool `dd mcp` serves, in tools/list order.

    Composed exactly as depthdriver.mcp.server.Server composes its registry:
    the hand-registered groups in order, then one `img_*` tool per `dd img`
    tool. tests/unit/test_mcp_doc.py holds this list against a live server's
    tools/list, so the composition itself cannot drift from the server.
    """
    from depthdriver.imaging.cli import TOOLS as IMG_TOOLS
    from depthdriver.mcp import server as mcp_server

    tools = (mcp_server._data_tools() + mcp_server._catalog_tools()
             + mcp_server._build_tools() + mcp_server._check_tools()
             + mcp_server._job_tools() + mcp_server._status_tools()
             + mcp_server._feedback_tools())
    rows = [(t.name, t.description) for t in tools]
    rows += [(f"img_{name}", help_text) for _group, name, help_text, _setup, _run in IMG_TOOLS]
    return rows


def render_table() -> list[str]:
    lines = [HEADER, "|---|---|"]
    for name, description in registry_tools():
        if "|" in description or "\n" in description:
            raise RuntimeError(f"tool {name!r} has a description that cannot go in the table: {description!r}")
        lines.append(f"| `{name}` | {description} |")
    return lines


def table_block(text: str) -> tuple[int, int] | None:
    """(start, end) line indexes of the inventory table in mcp-server.md, or None."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == HEADER:
            end = i + 1
            while end < len(lines) and lines[end].startswith("|"):
                end += 1
            return i, end
    return None


def check() -> int:
    text = DOC.read_text(encoding="utf-8")
    block = table_block(text)
    if block is None:
        print(f"mcp_doc: no inventory table (a line reading {HEADER!r}) in docs/design/mcp-server.md")
        return 1
    start, end = block
    current = text.splitlines()[start:end]
    wanted = render_table()
    if current == wanted:
        print(f"mcp_doc: docs/design/mcp-server.md inventories all {len(wanted) - 2} MCP tools, as the registry defines them")
        return 0
    current_names = {line.split("|")[1].strip() for line in current[2:]}
    wanted_names = {line.split("|")[1].strip() for line in wanted[2:]}
    for name in sorted(wanted_names - current_names):
        print(f"mcp_doc: {name} is a registered MCP tool but has no row in docs/design/mcp-server.md")
    for name in sorted(current_names - wanted_names):
        print(f"mcp_doc: docs/design/mcp-server.md lists {name}, which is not a registered MCP tool")
    if current_names == wanted_names:
        print("mcp_doc: the rows are all there but a line differs from the registry's description")
    print("mcp_doc: run `python tools/mcp_doc.py --write` to regenerate the table")
    return 1


def write() -> int:
    text = DOC.read_text(encoding="utf-8")
    block = table_block(text)
    if block is None:
        print(f"mcp_doc: no inventory table (a line reading {HEADER!r}) in docs/design/mcp-server.md; not writing")
        return 1
    start, end = block
    lines = text.splitlines()
    lines[start:end] = render_table()
    DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"mcp_doc: docs/design/mcp-server.md's inventory regenerated from the registry ({len(lines)} lines total)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Check (or --write) the generated tool inventory in docs/design/mcp-server.md.")
    ap.add_argument("--write", action="store_true", help="rewrite the inventory table from the registry instead of checking it")
    args = ap.parse_args()
    return write() if args.write else check()


if __name__ == "__main__":
    sys.exit(main())
