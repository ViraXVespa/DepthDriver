#!/usr/bin/env python3
"""Keep design/mcp-server.md's tool inventory equal to the MCP registry.

The inventory table is generated from the same composition the server itself
serves in `depthdriver/mcp/server.py` (the root tools, one per family,
since issue #563) — the registry is the only complete list, and the doc once
silently omitted seven registered tools (the scenario tools, smoke
coverage, tag suggestions, the data export) because its tables were a
second, hand-kept copy. Now the registry is the only copy of the name list:

- `python tools/mcp_doc.py` checks the inventory table in
  design/mcp-server.md against the registry and fails when they differ.
- `python tools/mcp_doc.py --write` rewrites the table in place.

Only the inventory table is generated; the group sections around it, with
their argument and return detail, are hand-written, and the check holds
that prose against the registry too (issue #930).

The guard's two halves live in sibling modules, split out for the file
cap (issue #1624): tools/mcp_registry.py composes the registry from the
server, and tools/mcp_prose.py reads the doc's prose and holds it against
the registry. This module keeps the guard's public surface — the names
its tests, tools/index_doc.py and tools/resolve_generated.py read — and
the CLI. Run by tools/check_pr.py (the check; never the write).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp_prose import HEADER, check_paging, check_prose, prose_described, table_block  # noqa: E402
from mcp_registry import LIST_OPS, hand_tools, img_classification, paged_ops, registry_ops, registry_tools, registry_writers  # noqa: E402

DOC = REPO / "design" / "mcp-server.md"


def render_table() -> list[str]:
    lines = [HEADER, "|---|---|"]
    for name, description in registry_tools():
        if "|" in description or "\n" in description:
            raise RuntimeError(f"tool {name!r} has a description that cannot go in the table: {description!r}")
        lines.append(f"| `{name}` | {description} |")
    return lines


def check() -> int:
    text = DOC.read_text(encoding="utf-8")
    block = table_block(text)
    if block is None:
        print(f"mcp_doc: no inventory table (a line reading {HEADER!r}) in design/mcp-server.md")
        return 1
    start, end = block
    current = text.splitlines()[start:end]
    wanted = render_table()
    inventory_ok = current == wanted
    if inventory_ok:
        print(f"mcp_doc: design/mcp-server.md inventories all {len(wanted) - 2} MCP tools, as the registry defines them")
    else:
        current_names = {line.split("|")[1].strip() for line in current[2:]}
        wanted_names = {line.split("|")[1].strip() for line in wanted[2:]}
        for name in sorted(wanted_names - current_names):
            print(f"mcp_doc: {name} is a registered MCP tool but has no row in design/mcp-server.md")
        for name in sorted(current_names - wanted_names):
            print(f"mcp_doc: design/mcp-server.md lists {name}, which is not a registered MCP tool")
        if current_names == wanted_names:
            print("mcp_doc: the rows are all there but a line differs from the registry's description")
        print("mcp_doc: run `python tools/mcp_doc.py --write` to regenerate the table")
    problems = check_prose(text)
    for problem in problems:
        print(f"mcp_doc: {problem}")
    if not problems:
        print("mcp_doc: every registered tool is described in the group sections, and the "
              "read-only section's lists match the server's own classification")
    return 0 if inventory_ok and not problems else 1


def write() -> int:
    text = DOC.read_text(encoding="utf-8")
    block = table_block(text)
    if block is None:
        print(f"mcp_doc: no inventory table (a line reading {HEADER!r}) in design/mcp-server.md; not writing")
        return 1
    start, end = block
    lines = text.splitlines()
    lines[start:end] = render_table()
    DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"mcp_doc: design/mcp-server.md's inventory regenerated from the registry ({len(lines)} lines total)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Check (or --write) the generated tool inventory in design/mcp-server.md.")
    ap.add_argument("--write", action="store_true", help="rewrite the inventory table from the registry instead of checking it")
    args = ap.parse_args()
    return write() if args.write else check()


if __name__ == "__main__":
    sys.exit(main())
