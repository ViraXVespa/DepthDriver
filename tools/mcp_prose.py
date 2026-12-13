#!/usr/bin/env python3
"""The hand-written prose of design/mcp-server.md, held against the
registry — the prose half of the mcp_doc guard (tools/mcp_doc.py).

Only the inventory table in design/mcp-server.md is generated; the group
sections around it, with their argument and return detail, are
hand-written. Those sections are a hand mirror of the registry, and a
mirror guarded by review alone drifts (issue #930: whole tool families —
the reference tools, the video and audio tools, the link and pair-record
tools — were served for weeks before the prose named them, and the
read-only section's lists trailed the server's own classification). So
the check also holds the prose against the registry (composed in
tools/mcp_registry.py):

- every hand-registered tool must be *described* in the group sections —
  a row in a prose table, or the subject of a bold-lead tool paragraph —
  and every name so described must be a registered tool;
- the read-only section's write list must name exactly the tools whose
  handlers call the server's `_need_write` gate, its look-only picture
  list exactly `IMG_LOOK_ONLY`, and its conditional list exactly the
  names `_img_writes` branches on.

The `img` operations need no prose of their own: the Picture tools section
covers the family, and their arguments are the `dd img` tools' own.

Since the surface consolidated into root tools (issue #563), the group
sections describe the operations under the roots; a name counts as known
when it is a root or an operation, and the hand-registered operations are
what must each be described.

Split out of tools/mcp_doc.py for the file cap (issue #1624).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp_registry import hand_tools, img_classification, registry_ops, registry_tools, registry_writers  # noqa: E402

HEADER = "| Tool | What it does |"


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
    registered |= {op for _root, op, _description in registry_ops()}
    hand = {t.name for t in hand_tools()}
    described = prose_described(text)
    for name in sorted(hand - described):
        problems.append(
            f"design/mcp-server.md: {name} is a registered MCP operation but the group "
            "sections never describe it; add its row or paragraph (issue #930)")
    for name in sorted(described - registered):
        problems.append(
            f"design/mcp-server.md: the group sections describe {name}, which is not a "
            "registered MCP tool or operation; remove the row or register it")
    writers = registry_writers()
    listed_writes = _listed(text, "The writes are:", ", and every picture operation that writes a file.")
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
                f"design/mcp-server.md: the img operation {name} only looks (the server's IMG_LOOK_ONLY) "
                "but the read-only section's look-only list never names it")
        for name in sorted(listed_looks - look_only):
            problems.append(
                f"design/mcp-server.md: the read-only section lists {name} as a look-only "
                "picture tool, but the server's IMG_LOOK_ONLY does not hold it")
    listed_cond = _listed(text, "plus the conditional ones, which write only when "
                          "their arguments ask for an output:",
                          "Everything else under the `img` root")
    if listed_cond is None:
        problems.append("design/mcp-server.md: the read-only section's conditional picture "
                        "list is missing")
    else:
        from depthdriver.imaging.cli import TOOLS as IMG_TOOLS
        img_names = {name for _group, name, _help, _setup, _run in IMG_TOOLS}
        listed_cond &= img_names
        for name in sorted(conditional - listed_cond):
            problems.append(
                f"design/mcp-server.md: the img operation {name} writes only when its arguments ask for "
                "an output (the server's _img_writes branches on it) but the read-only "
                "section's conditional list never names it")
        for name in sorted(listed_cond - conditional):
            problems.append(
                f"design/mcp-server.md: the read-only section lists {name} as a conditional "
                "picture tool, but the server's _img_writes does not branch on it")
    return problems
