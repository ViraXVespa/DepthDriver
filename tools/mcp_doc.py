#!/usr/bin/env python3
"""Keep design/mcp-server.md's tool inventory equal to the MCP registry.

The inventory table is generated from the same composition the server itself
serves in `depthdriver/mcp/server.py` (the root tools, one per family,
since issue #563) — the registry is the only complete list, and the doc once
silently omitted seven registered tools (the scenario tools, smoke
coverage, tag suggestions, the data export) because its tables were a
second, hand-kept copy. Now the registry is the only copy of the name list.

Since the publish form (issue #2937) the table is not committed: the
committed design/mcp-server.md carries a marker-delimited pointer where
the table stands, and the table renders at the publish.

- `python tools/mcp_doc.py` checks the committed file: the pointer
  stands, no inventory table stands committed, the table renders from
  the registry, and the hand-written group sections hold against the
  registry (issue #930).
- `python tools/mcp_doc.py --render PATH` writes the document with the
  table spliced at the pointer — the publish's copy.

The guard's two halves live in sibling modules, split out for the file
cap (issue #1624): tools/mcp_registry.py composes the registry from the
server, and tools/mcp_prose.py reads the doc's prose and holds it against
the registry. This module keeps the guard's public surface — the names
its tests and tools/index_doc.py read — and the CLI. Run by
tools/check_pr.py (the check; never the render).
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
MARK_BEGIN = "<!-- generated-table:begin -->"
MARK_END = "<!-- generated-table:end -->"


def render_table() -> list[str]:
    lines = [HEADER, "|---|---|"]
    for name, description in registry_tools():
        if "|" in description or "\n" in description:
            raise RuntimeError(f"tool {name!r} has a description that cannot go in the table: {description!r}")
        lines.append(f"| `{name}` | {description} |")
    return lines


def marker_block(text: str) -> tuple[int, int] | None:
    """(start, end) line indexes spanning the pointer's markers, or None."""
    lines = text.splitlines()
    begin = next((i for i, line in enumerate(lines) if line.strip() == MARK_BEGIN), None)
    if begin is None:
        return None
    end = next((i for i in range(begin + 1, len(lines)) if lines[i].strip() == MARK_END), None)
    return (begin, end + 1) if end is not None else None


def render_document(text: str) -> str | None:
    """The document with the inventory table spliced at the pointer,
    or None when the pointer does not stand."""
    block = marker_block(text)
    if block is None:
        return None
    start, end = block
    lines = text.splitlines()
    return "\n".join(lines[:start] + render_table() + lines[end:]) + "\n"


def check() -> int:
    text = DOC.read_text(encoding="utf-8")
    ok = True
    if table_block(text) is not None:
        print("mcp_doc: design/mcp-server.md carries the inventory table committed; "
              "it renders at the publish — replace it with the pointer")
        ok = False
    if marker_block(text) is None:
        print(f"mcp_doc: no generated-table pointer ({MARK_BEGIN} … {MARK_END}) in design/mcp-server.md")
        ok = False
    else:
        try:
            wanted = render_table()
        except RuntimeError as err:
            print(f"mcp_doc: the inventory table cannot render from the registry: {err}")
            ok = False
        else:
            print(f"mcp_doc: the inventory renders from the registry — all {len(wanted) - 2} "
                  "MCP tools, as the registry defines them — at the publish pointer")
    problems = check_prose(text)
    for problem in problems:
        print(f"mcp_doc: {problem}")
    if not problems:
        print("mcp_doc: every registered tool is described in the group sections, and the "
              "read-only section's lists match the server's own classification")
    return 0 if ok and not problems else 1


def render(out: Path) -> int:
    text = DOC.read_text(encoding="utf-8")
    rendered = render_document(text)
    if rendered is None:
        print("mcp_doc: no generated-table pointer in design/mcp-server.md; not rendering")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rendered, encoding="utf-8")
    print(f"mcp_doc: design/mcp-server.md rendered with its inventory table to {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Check design/mcp-server.md's publish pointer and prose, or --render the document with its inventory table spliced in.")
    ap.add_argument("--render", type=Path, metavar="PATH", help="write the document with the inventory table spliced at the pointer to PATH (the publish's copy)")
    args = ap.parse_args()
    return render(args.render) if args.render else check()


if __name__ == "__main__":
    sys.exit(main())
