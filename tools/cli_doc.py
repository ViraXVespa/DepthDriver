#!/usr/bin/env python3
"""Keep the hand-kept command lists equal to the commands the parser defines.

The table in docs/CLI.md is generated from
`depthdriver.cli.main.build_parser()`: every top-level command's name and
the help string its parser carries. The doc once claimed to list every
`dd` command while omitting 7 of the 18 (including `data`, `mcp` and
`run`) because the table was a second, hand-kept copy of the parser. Now
the parser is the only copy that is kept by hand nowhere.

Since the publish form (issue #2937) the table is not committed: the
committed docs/CLI.md carries a marker-delimited pointer where the
table stands, and the table renders at the publish.

- `python tools/cli_doc.py` checks the committed file — the pointer
  stands, no command table stands committed, the table renders from
  the parser — AND the command list in cli/main.py's own module
  docstring against the parser (issue #1289: the docstring had drifted
  to 10 of 28 commands, a surviving second copy this check did not
  cover).
- `python tools/cli_doc.py --write` rewrites the docstring list in
  place (the table has no in-place form any more).
- `python tools/cli_doc.py --render PATH` writes CLI.md with the table
  spliced at the pointer — the publish's copy.

Only the table is generated; the prose around it in CLI.md is hand-written.
Run by tools/check_pr.py (the check; never the write or the render).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

CLI_MD = REPO / "docs" / "CLI.md"
MAIN_PY = REPO / "depthdriver" / "cli" / "main.py"
HEADER = "| Command | What it does |"
MARK_BEGIN = "<!-- generated-table:begin -->"
MARK_END = "<!-- generated-table:end -->"


def commands() -> list[tuple[str, str]]:
    """(name, help) for every top-level dd command, in parser order."""
    from depthdriver.cli.main import build_parser

    parser = build_parser()
    for action in parser._actions:  # argparse's own record of the subcommands
        choices = getattr(action, "_choices_actions", None)
        if choices:
            return [(c.dest, c.help or "") for c in choices]
    raise RuntimeError("build_parser() has no subcommand action")


def render_table() -> list[str]:
    lines = [HEADER, "|---|---|"]
    for name, help_text in commands():
        lines.append(f"| `dd {name}` | {help_text} |")
    return lines


def table_block(text: str) -> tuple[int, int] | None:
    """(start, end) line indexes of the command table in CLI.md, or None."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == HEADER:
            end = i + 1
            while end < len(lines) and lines[end].startswith("|"):
                end += 1
            return i, end
    return None


def docstring_commands(path: Path | None = None) -> list[str] | None:
    """The command names cli/main.py's module docstring enumerates, in
    its order, or None when the docstring does not enumerate any."""
    import ast

    tree = ast.parse((path or MAIN_PY).read_text(encoding="utf-8"))
    doc = ast.get_docstring(tree) or ""
    for line in doc.splitlines():
        line = line.strip()
        if line.startswith("The `dd` command:"):
            listed = line.split(":", 1)[1].strip().rstrip(".")
            return [name.strip() for name in listed.split(",") if name.strip()]
    return None


def check_docstring() -> int:
    listed = docstring_commands()
    if listed is None:
        print("cli_doc: cli/main.py's docstring enumerates no commands; nothing to check")
        return 0
    wanted = [name for name, _help in commands()]
    if listed == wanted:
        print(f"cli_doc: cli/main.py's docstring lists all {len(wanted)} dd commands, as the parser defines them")
        return 0
    for name in wanted:
        if name not in listed:
            print(f"cli_doc: {name} is a dd command but is missing from cli/main.py's docstring")
    for name in listed:
        if name not in wanted:
            print(f"cli_doc: cli/main.py's docstring lists {name}, which is not a dd command")
    if set(listed) == set(wanted):
        print("cli_doc: cli/main.py's docstring names every command but not in the parser's order")
    print("cli_doc: run `python tools/cli_doc.py --write` to regenerate the docstring list")
    return 1


def write_docstring() -> int:
    text = MAIN_PY.read_text(encoding="utf-8")
    wanted = ", ".join(name for name, _help in commands())
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith('"""The `dd` command:'):
            lines[i] = f'"""The `dd` command: {wanted}."""'
            MAIN_PY.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print("cli_doc: cli/main.py's docstring list regenerated from the parser")
            return 0
    print("cli_doc: cli/main.py's docstring enumerates no commands; not writing")
    return 0


def marker_block(text: str) -> tuple[int, int] | None:
    """(start, end) line indexes spanning the pointer's markers, or None."""
    lines = text.splitlines()
    begin = next((i for i, line in enumerate(lines) if line.strip() == MARK_BEGIN), None)
    if begin is None:
        return None
    end = next((i for i in range(begin + 1, len(lines)) if lines[i].strip() == MARK_END), None)
    return (begin, end + 1) if end is not None else None


def render_document(text: str) -> str | None:
    """CLI.md with the command table spliced at the pointer, or None
    when the pointer does not stand."""
    block = marker_block(text)
    if block is None:
        return None
    start, end = block
    lines = text.splitlines()
    return "\n".join(lines[:start] + render_table() + lines[end:]) + "\n"


def check() -> int:
    table_rc = check_table()
    docstring_rc = check_docstring()
    return 1 if (table_rc or docstring_rc) else 0


def check_table() -> int:
    text = CLI_MD.read_text(encoding="utf-8")
    if table_block(text) is not None:
        print("cli_doc: docs/CLI.md carries the command table committed; it renders "
              "at the publish — replace it with the pointer")
        return 1
    if marker_block(text) is None:
        print(f"cli_doc: no generated-table pointer ({MARK_BEGIN} … {MARK_END}) in docs/CLI.md")
        return 1
    wanted = render_table()
    print(f"cli_doc: the command table renders from the parser — all {len(wanted) - 2} "
          "dd commands, as the parser defines them — at the publish pointer")
    return 0


def write() -> int:
    return write_docstring()


def render(out: Path) -> int:
    text = CLI_MD.read_text(encoding="utf-8")
    rendered = render_document(text)
    if rendered is None:
        print("cli_doc: no generated-table pointer in docs/CLI.md; not rendering")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rendered, encoding="utf-8")
    print(f"cli_doc: docs/CLI.md rendered with its command table to {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Check docs/CLI.md's publish pointer and cli/main.py's docstring list, --write the docstring list, or --render CLI.md with its table spliced in.")
    ap.add_argument("--write", action="store_true", help="rewrite cli/main.py's docstring command list from the parser instead of checking it")
    ap.add_argument("--render", type=Path, metavar="PATH", help="write CLI.md with the command table spliced at the pointer to PATH (the publish's copy)")
    args = ap.parse_args()
    if args.render:
        return render(args.render)
    return write() if args.write else check()


if __name__ == "__main__":
    sys.exit(main())
