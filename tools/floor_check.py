#!/usr/bin/env python3
"""Fail when any Python file in the tree uses syntax newer than the
declared floor (pyproject.toml's requires-python).

PR CI runs its unit shards on the newest Python only; the floor
interpreter's legs run on pushes to main and in the nightly. A call
like Path.read_text(newline=) — the newline parameter is 3.13's — in
tools/index_doc.py therefore passed every PR gate and failed a day
later in the nightly (issue #1687; the instance is #1684). Worse, on
any machine between the floor and the newest Python the same break
presents as a local environment quirk, so it gets routed around
instead of reported. This guard is the PR-time gate that names it:

- Every .py file is parsed with the floor's grammar
  (ast.parse(feature_version=...)): grammar-level syntax newer
  than the floor — PEP 695 type statements and type parameters —
  fails here. (PEP 701's f-string relaxations are lexical: a newer
  host parser cannot re-impose the old tokenising, so those ride
  on the floor leg and the nightly, like the unresolved calls.)
- The hand-kept tables of stdlib calls and kwargs added after the
  floor are gone (issue #1854): they duplicated what running the code
  on the floor interpreter already catches — the release pass's floor
  leg and the full floor runs. Calls newer than the floor ride on
  those runs.

Run by tools/check_pr.py; run it by hand with `python tools/floor_check.py`.
"""
from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "node_modules", "e2e-shots", "__pycache__"}

def floor_version() -> tuple[int, int]:
    """The declared floor, from pyproject.toml's requires-python."""
    doc = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    m = re.search(r">=\s*(\d+)\.(\d+)", doc["project"]["requires-python"])
    if not m:
        raise ValueError("requires-python names no >= floor")
    return int(m.group(1)), int(m.group(2))


def check_source(source: str, name: str, floor: tuple[int, int]) -> list[str]:
    """The floor problems in one file's source (empty = floor-clean)."""
    label = ".".join(str(v) for v in floor)
    try:
        tree = ast.parse(source, filename=name, feature_version=floor)
    except SyntaxError as e:
        return [f"{name}:{e.lineno or 0}: syntax the {label} grammar "
                f"rejects ({e.msg}) — newer than the floor, Python {label}"]
    return []


def check_file(path: Path, floor: tuple[int, int]) -> list[str]:
    return check_source(path.read_text(encoding="utf-8"),
                        str(path.relative_to(REPO)), floor)


def python_files() -> list[Path]:
    return [p for p in sorted(REPO.rglob("*.py"))
            if not any(part in SKIP for part in p.relative_to(REPO).parts)]


def main() -> int:
    try:
        floor = floor_version()
    except Exception as e:  # no readable floor, no verdict: fail closed
        print(f"floor_check: cannot read the floor from pyproject.toml: {e}")
        return 1
    label = ".".join(str(v) for v in floor)
    files = python_files()
    problems: list[str] = []
    for path in files:
        problems += check_file(path, floor)
    for problem in problems:
        print(f"floor_check: {problem}")
    if problems:
        print(f"floor_check: {len(problems)} use(s) newer than the floor "
              f"(Python {label})")
        return 1
    print(f"floor_check: {len(files)} Python files parse on the {label} grammar")
    return 0


if __name__ == "__main__":
    sys.exit(main())
