#!/usr/bin/env python3
"""Keep the published index equal to the commands, the feature tour, and the MCP tools.

One page is the index of what DepthDriver does (issue #562). The three
lists are not a second hand copy:

- commands come from the CLI parser (tools/cli_doc.py)
- the feature tour comes from docs/FEATURES.md, parsed the same way the
  showcase parses it (tools/build_showcase.py)
- MCP tools come from the registry (tools/mcp_doc.py)

The prose between the lists is this generator's. Nothing else is kept by hand.

Since the publish form (issue #2937) the page is not committed: the
committed docs/INDEX.md is a pointer at the published page, and the
page renders at the publish.

- `python tools/index_doc.py` checks the committed pointer stands as
  written here and that the page renders from its sources.
- `python tools/index_doc.py --write` rewrites the committed pointer.
- `python tools/index_doc.py --render PATH` writes the rendered page
  to PATH — the publish's copy.

Run by tools/check_pr.py (the check; never the write or the render).
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

PAGE = REPO / "docs" / "INDEX.md"


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _row(cells: tuple[str, ...]) -> str:
    for cell in cells:
        if "|" in cell or "\n" in cell:
            raise RuntimeError(f"index cell cannot go in a table: {cell!r}")
    return "| " + " | ".join(cells) + " |"


def render() -> str:
    """The index page, as the publish renders it."""
    cli_doc = load_tool("cli_doc")
    mcp_doc = load_tool("mcp_doc")
    showcase = load_tool("build_showcase")
    features = showcase.features()
    feature_lines = ["| | Feature | State |", "|---|---|---|"]
    feature_lines += [_row((row["emoji"], row["text"], row["state"])) for row in features]
    lines = [
        "# What DepthDriver does",
        "",
        "One index of the commands, the feature tour, and the tools an agent can call.",
        "Rendered at the publish from the CLI parser, docs/FEATURES.md and the MCP",
        "registry; the committed docs/INDEX.md is this page's pointer.",
        "",
        "The longer references, which this page does not replace:",
        "",
        "- Commands, with the prose around the table: [CLI.md](CLI.md)",
        "- The feature tour, with screenshots: [FEATURES.md](FEATURES.md)",
        "- MCP tools, with arguments and return values: [mcp-server.md](../design/mcp-server.md)",
        "- One-step setup on a macOS cloud machine: [macos-setup.md](macos-setup.md)",
        "- Attaching the server to Grok Build: [grok-build.md](grok-build.md) <!-- release-check: allow (the tool's own name; the page it names is DD #2650's subject) -->",
        "",
        "## Commands",
        "",
        *cli_doc.render_table(),
        "",
        "## Features",
        "",
        *feature_lines,
        "",
        "## MCP tools",
        "",
        *mcp_doc.render_table(),
        "",
    ]
    return "\n".join(lines)


POINTER = """# What DepthDriver does

One index of the commands, the feature tour, and the tools an agent can call.

This page renders at the publish from its sources — the CLI parser,
docs/FEATURES.md, and the MCP registry — and the committed file is its
pointer: [the published index](https://viraxvespa.github.io/DepthDriver/docs/INDEX.md).
Render it with `python tools/index_doc.py --render PATH`.

The longer references, which this page does not replace:

- Commands, with the prose around the table: [CLI.md](CLI.md)
- The feature tour, with screenshots: [FEATURES.md](FEATURES.md)
- MCP tools, with arguments and return values: [mcp-server.md](../design/mcp-server.md)
- One-step setup on a macOS cloud machine: [macos-setup.md](macos-setup.md)
"""


def check() -> int:
    if not PAGE.is_file():
        print("index_doc: docs/INDEX.md is missing; run python tools/index_doc.py --write")
        return 1
    # Read as bytes: no newline translation on any interpreter, so a
    # Windows checkout cannot hide CRLF. The page is LF. (read_text's
    # newline= kwarg exists only on 3.13+; the floor is 3.11 — #1684.)
    current = PAGE.read_bytes().decode("utf-8")
    if current != POINTER:
        print("index_doc: docs/INDEX.md is not the publish pointer as written in tools/index_doc.py")
        print("index_doc: run `python tools/index_doc.py --write` to restore the pointer")
        return 1
    render()
    print("index_doc: the pointer stands, and the page renders from the parser, "
          "the feature tour, and the MCP registry")
    return 0


def write() -> int:
    PAGE.write_text(POINTER, encoding="utf-8", newline="\n")
    print(f"index_doc: docs/INDEX.md pointer written ({PAGE.stat().st_size} bytes)")
    return 0


def render_to(out: Path) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(), encoding="utf-8", newline="\n")
    print(f"index_doc: the index page rendered to {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Check docs/INDEX.md's publish pointer, --write the pointer, or --render the page.")
    ap.add_argument("--write", action="store_true", help="rewrite the committed pointer instead of checking it")
    ap.add_argument("--render", type=Path, metavar="PATH", help="write the rendered index page to PATH (the publish's copy)")
    args = ap.parse_args()
    if args.render:
        return render_to(args.render)
    return write() if args.write else check()


if __name__ == "__main__":
    sys.exit(main())
