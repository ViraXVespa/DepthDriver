#!/usr/bin/env python3
"""Keep the hand-kept command lists equal to the commands the parser defines.

The table in docs/CLI.md is generated from
`depthdriver.cli.main.build_parser()`: every top-level command's name and
the help string its parser carries. The doc once claimed to list every
`dd` command while omitting 7 of the 18 (including `data`, `mcp` and
`run`) because the table was a second, hand-kept copy of the parser. Now
the parser is the only copy that is kept by hand nowhere:

- `python tools/cli_doc.py` checks the table in docs/CLI.md AND the
  command list in cli/main.py's own module docstring against the parser
  and fails when either differs (issue #1289: the docstring had drifted
  to 10 of 28 commands, a surviving second copy this check did not
  cover).
- `python tools/cli_doc.py --write` rewrites both in place.

Only the table is generated; the prose around it in CLI.md is hand-written.
Run by tools/check_pr.py (the check; never the write).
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


def check() -> int:
    table_rc = check_table()
    docstring_rc = check_docstring()
    return 1 if (table_rc or docstring_rc) else 0


def check_table() -> int:
    text = CLI_MD.read_text(encoding="utf-8")
    block = table_block(text)
    if block is None:
        print(f"cli_doc: no command table (a line reading {HEADER!r}) in docs/CLI.md")
        return 1
    start, end = block
    current = text.splitlines()[start:end]
    wanted = render_table()
    if current == wanted:
        print(f"cli_doc: docs/CLI.md lists all {len(wanted) - 2} dd commands, as the parser defines them")
        return 0
    current_names = {line.split("|")[1].strip() for line in current[2:]}
    wanted_names = {line.split("|")[1].strip() for line in wanted[2:]}
    for name in sorted(wanted_names - current_names):
        print(f"cli_doc: {name} is a dd command but has no row in docs/CLI.md")
    for name in sorted(current_names - wanted_names):
        print(f"cli_doc: docs/CLI.md lists {name}, which is not a dd command")
    if current_names == wanted_names:
        print("cli_doc: the rows are all there but a line differs from the parser's help text")
    print("cli_doc: run `python tools/cli_doc.py --write` to regenerate the table")
    return 1


def write() -> int:
    text = CLI_MD.read_text(encoding="utf-8")
    block = table_block(text)
    if block is None:
        print(f"cli_doc: no command table (a line reading {HEADER!r}) in docs/CLI.md; not writing")
        return 1
    start, end = block
    lines = text.splitlines()
    lines[start:end] = render_table()
    CLI_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"cli_doc: docs/CLI.md's table regenerated from the parser ({len(lines)} lines total)")
    return write_docstring()


def main() -> int:
    ap = argparse.ArgumentParser(description="Check (or --write) the generated command table in docs/CLI.md and the command list in cli/main.py's docstring.")
    ap.add_argument("--write", action="store_true", help="rewrite the table from the parser instead of checking it")
    args = ap.parse_args()
    return write() if args.write else check()


if __name__ == "__main__":
    sys.exit(main())
