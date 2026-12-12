#!/usr/bin/env python3
"""Keep design/mcp-server.md's tool inventory equal to the MCP registry.

The inventory table is generated from the same tool lists the server itself
composes in `depthdriver/mcp/server.py` (the hand-registered groups plus the
`img_*` tools built from the `dd img` argument definitions) — the registry is
the only complete list, and the doc once silently omitted seven registered
tools (the scenario tools, smoke coverage, tag suggestions, the data export)
because its tables were a second, hand-kept copy. Now the registry is the
only copy of the name list:

- `python tools/mcp_doc.py` checks the inventory table in
  design/mcp-server.md against the registry and fails when they differ.
- `python tools/mcp_doc.py --write` rewrites the table in place.

Only the inventory table is generated; the group sections around it, with
their argument and return detail, are hand-written. Those sections are a
hand mirror of the registry, and a mirror guarded by review alone drifts
(issue #930: whole tool families — the reference tools, the video and audio
tools, the link and pair-record tools — were served for weeks before the
prose named them, and the read-only section's lists trailed the server's
own classification). So the check also holds the prose against the
registry:

- every hand-registered tool must be *described* in the group sections —
  a row in a prose table, or the subject of a bold-lead tool paragraph —
  and every name so described must be a registered tool;
- the read-only section's write list must name exactly the tools whose
  handlers call the server's `_need_write` gate, its look-only picture
  list exactly `IMG_LOOK_ONLY`, and its conditional list exactly the
  names `_img_writes` branches on.

The `img_*` tools need no prose of their own: the Picture tools section
covers the family, and their arguments are the `dd img` tools' own.
Run by tools/check_pr.py (the check; never the write).
"""
from __future__ import annotations

import argparse
import inspect
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

DOC = REPO / "design" / "mcp-server.md"
HEADER = "| Tool | What it does |"


def hand_tools() -> list:
    """The hand-registered tools, composed exactly as the server composes them."""
    from depthdriver.mcp import server as mcp_server

    return (mcp_server._data_tools() + mcp_server._catalog_tools()
            + mcp_server._build_tools() + mcp_server._check_tools()
            + mcp_server._job_tools() + mcp_server._status_tools()
            + mcp_server._feedback_tools() + mcp_server._server_tools())


def registry_tools() -> list[tuple[str, str]]:
    """(name, description) for every tool `dd mcp` serves, in tools/list order.

    Composed exactly as depthdriver.mcp.server.Server composes its registry:
    the hand-registered groups in order, then one `img_*` tool per `dd img`
    tool. tests/unit/test_mcp_doc.py holds this list against a live server's
    tools/list, so the composition itself cannot drift from the server.
    """
    from depthdriver.imaging.cli import TOOLS as IMG_TOOLS

    rows = [(t.name, t.description) for t in hand_tools()]
    rows += [(f"img_{name}", help_text) for _group, name, help_text, _setup, _run in IMG_TOOLS]
    return rows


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


def prose_described(text: str) -> set[str]:
    """Tool names the hand-written group sections describe: the first cell
    of a prose table row, or the subject of a bold-lead tool paragraph
    ("**Check tool.** `check` ..."). The generated inventory table is
    stripped first — being listed there is not being described."""
    block = table_block(text)
    lines = text.splitlines()
    if block is not None:
        start, end = block
        lines = lines[:start] + lines[end:]
    described: set[str] = set()
    for line in lines:
        m = re.match(r"\| `([a-z0-9_/-]+)` \|", line)
        if m:
            described.add(m.group(1))
        m = re.match(r"\*\*[^*]*[Tt]ool[^*]*\.\*\* `([a-z0-9_/-]+)`", line)
        if m:
            described.add(m.group(1))
    return described


def _listed(text: str, anchor: str, terminator: str) -> set[str] | None:
    """The backticked names between an anchor phrase and its terminator,
    read on whitespace-collapsed text (the doc wraps its lines)."""
    flat = re.sub(r"\s+", " ", text)
    i = flat.find(anchor)
    if i < 0:
        return None
    j = flat.find(terminator, i)
    if j < 0:
        return None
    return set(re.findall(r"`([a-z0-9_/-]+)`", flat[i:j]))


def check_prose(text: str) -> list[str]:
    """The group sections and the read-only lists, held against the registry."""
    problems: list[str] = []
    registered = {name for name, _ in registry_tools()}
    hand = {t.name for t in hand_tools()}
    described = prose_described(text)
    for name in sorted(hand - described):
        problems.append(
            f"design/mcp-server.md: {name} is a registered MCP tool but the group sections "
            "never describe it; add its row or paragraph (issue #930)")
    for name in sorted(described - registered):
        problems.append(
            f"design/mcp-server.md: the group sections describe {name}, which is not a "
            "registered MCP tool; remove the row or register the tool")
    writers = registry_writers()
    listed_writes = _listed(text, "The writes are:", ", and every picture tool that writes a file.")
    if listed_writes is None:
        problems.append("design/mcp-server.md: the read-only section's write list "
                        "('The writes are: ... and every picture tool that writes a file.') is missing")
    else:
        for name in sorted(writers - listed_writes):
            problems.append(
                f"design/mcp-server.md: {name} writes (its handler calls the server's write "
                "gate) but the read-only section's write list never names it")
        for name in sorted(listed_writes - writers):
            problems.append(
                f"design/mcp-server.md: the read-only section lists {name} as a write, but "
                "its handler never calls the server's write gate")
    look_only, conditional = img_classification()
    listed_looks = _listed(text, "Among the picture tools, these only look:",
                           " — plus the conditional ones")
    if listed_looks is None:
        problems.append("design/mcp-server.md: the read-only section's look-only picture "
                        "list ('Among the picture tools, these only look: ...') is missing")
    else:
        for name in sorted(look_only - listed_looks):
            problems.append(
                f"design/mcp-server.md: img_{name} only looks (the server's IMG_LOOK_ONLY) "
                "but the read-only section's look-only list never names it")
        for name in sorted(listed_looks - look_only):
            problems.append(
                f"design/mcp-server.md: the read-only section lists {name} as a look-only "
                "picture tool, but the server's IMG_LOOK_ONLY does not hold it")
    listed_cond = _listed(text, "plus the conditional ones, which write only when "
                          "their arguments ask for an output:",
                          "Everything else under `img_`")
    if listed_cond is None:
        problems.append("design/mcp-server.md: the read-only section's conditional picture "
                        "list is missing")
    else:
        from depthdriver.imaging.cli import TOOLS as IMG_TOOLS
        img_names = {name for _group, name, _help, _setup, _run in IMG_TOOLS}
        listed_cond &= img_names
        for name in sorted(conditional - listed_cond):
            problems.append(
                f"design/mcp-server.md: img_{name} writes only when its arguments ask for "
                "an output (the server's _img_writes branches on it) but the read-only "
                "section's conditional list never names it")
        for name in sorted(listed_cond - conditional):
            problems.append(
                f"design/mcp-server.md: the read-only section lists {name} as a conditional "
                "picture tool, but the server's _img_writes does not branch on it")
    return problems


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
