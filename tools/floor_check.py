#!/usr/bin/env python3
"""Fail when any Python file in the tree uses syntax or a stdlib call
newer than the declared floor (pyproject.toml's requires-python).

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
- The tables below name stdlib calls added after the floor, each
  with the version that added it, verified against docs.python.org
  (What's New in 3.12 / 3.13 and the library pages) on 2026-12-13.
  A use resolves through the file's imports, so a local name that
  merely spells the same (a variable called batched, ast.walk) is
  not flagged. Kwarg entries match on the method name: the receivers
  are conventional (a read_text with a newline kwarg is pathlib's),
  and the message names the owner.
- A method call on a value the imports cannot resolve (p.walk() on
  a variable) is not caught here; the PR floor leg in ci.yml runs
  the tool tests on the floor interpreter for the exercised paths,
  and the nightly's full floor matrix remains the backstop.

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

# Stdlib names added after the floor -> the version that added them
# (docs.python.org, verified 2026-12-13; see the module docstring).
GATED_NAMES: dict[str, str] = {
    "asyncio.create_eager_task_factory": "3.12",
    "asyncio.eager_task_factory": "3.12",
    "inspect.getasyncgenlocals": "3.12",
    "inspect.getasyncgenstate": "3.12",
    "inspect.markcoroutinefunction": "3.12",
    "itertools.batched": "3.12",
    "math.sumprod": "3.12",
    "os.path.isjunction": "3.12",
    "os.path.splitroot": "3.12",
    "pathlib.Path.is_junction": "3.12",
    "pathlib.Path.walk": "3.12",
    "random.binomialvariate": "3.12",
    "sys.last_exc": "3.12",
    "sys.monitoring": "3.12",
    "threading.setprofile_all_threads": "3.12",
    "threading.settrace_all_threads": "3.12",
    "types.get_original_bases": "3.12",
    "typing.TypeAliasType": "3.12",
    "typing.override": "3.12",
    "base64.z85decode": "3.13",
    "base64.z85encode": "3.13",
    "copy.replace": "3.13",
    "dbm.sqlite3": "3.13",
    "pathlib.PurePath.full_match": "3.13",
    "typing.ReadOnly": "3.13",
    "typing.TypeIs": "3.13",
    "warnings.deprecated": "3.13",
}

# (method, kwarg) -> (the stdlib owner, the version that added the
# kwarg): a call using a keyword the floor's method does not take.
GATED_KWARGS: dict[tuple[str, str], tuple[str, str]] = {
    ("read_text", "newline"): ("pathlib.Path.read_text", "3.13"),
    ("glob", "case_sensitive"): ("pathlib.Path.glob", "3.12"),
    ("glob", "recurse_symlinks"): ("pathlib.Path.glob", "3.13"),
    ("rglob", "case_sensitive"): ("pathlib.Path.rglob", "3.12"),
    ("rglob", "recurse_symlinks"): ("pathlib.Path.rglob", "3.13"),
    ("match", "case_sensitive"): ("pathlib.PurePath.match", "3.12"),
    ("relative_to", "walk_up"): ("pathlib.PurePath.relative_to", "3.12"),
    ("NamedTemporaryFile", "delete_on_close"):
        ("tempfile.NamedTemporaryFile", "3.12"),
    ("rmtree", "onexc"): ("shutil.rmtree", "3.12"),
    ("add_argument", "deprecated"): ("argparse.add_argument", "3.13"),
    ("add_parser", "deprecated"): ("argparse.add_parser", "3.13"),
}


def floor_version() -> tuple[int, int]:
    """The declared floor, from pyproject.toml's requires-python."""
    doc = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    m = re.search(r">=\s*(\d+)\.(\d+)", doc["project"]["requires-python"])
    if not m:
        raise ValueError("requires-python names no >= floor")
    return int(m.group(1)), int(m.group(2))


def _bindings(tree: ast.Module) -> dict[str, str]:
    """Local name -> dotted path, from the file's imports."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out[a.asname or a.name.split(".")[0]] = \
                    a.name if a.asname else a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for a in node.names:
                out[a.asname or a.name] = f"{node.module}.{a.name}"
    return out


def _dotted(node: ast.AST, bindings: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return bindings.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value, bindings)
        return f"{base}.{node.attr}" if base else None
    if isinstance(node, ast.Call):
        return _dotted(node.func, bindings)
    if isinstance(node, ast.Subscript):
        return _dotted(node.value, bindings)
    return None


def check_source(source: str, name: str, floor: tuple[int, int]) -> list[str]:
    """The floor problems in one file's source (empty = floor-clean)."""
    label = ".".join(str(v) for v in floor)
    try:
        tree = ast.parse(source, filename=name, feature_version=floor)
    except SyntaxError as e:
        return [f"{name}:{e.lineno or 0}: syntax the {label} grammar "
                f"rejects ({e.msg}) — newer than the floor, Python {label}"]
    problems: list[str] = []
    bindings = _bindings(tree)
    named: set[str] = set()

    def flag(dotted: str, lineno: int) -> None:
        if dotted not in named:
            named.add(dotted)
            problems.append(f"{name}:{lineno}: {dotted} needs Python "
                            f"{GATED_NAMES[dotted]}; the floor is {label}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:  # importing a gated name fails itself
                if a.name in GATED_NAMES:
                    flag(a.name, node.lineno)
        elif isinstance(node, ast.ImportFrom):
            if node.module and not node.level:
                for a in node.names:
                    target = f"{node.module}.{a.name}"
                    if target in GATED_NAMES:
                        flag(target, node.lineno)
        elif isinstance(node, ast.Attribute):
            dotted = _dotted(node, bindings)
            if dotted in GATED_NAMES:
                flag(dotted, node.lineno)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            dotted = bindings.get(node.id)
            if dotted in GATED_NAMES:
                flag(dotted, node.lineno)
        elif isinstance(node, ast.Call):
            func = node.func
            method = func.attr if isinstance(func, ast.Attribute) else \
                func.id if isinstance(func, ast.Name) else None
            if method:
                for kw in node.keywords:
                    hit = GATED_KWARGS.get((method, kw.arg or ""))
                    if hit:
                        owner, version = hit
                        problems.append(
                            f"{name}:{node.lineno}: {owner}({kw.arg}=...) "
                            f"needs Python {version}; the floor is {label}")
    return problems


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
    print(f"floor_check: {len(files)} Python files parse on the {label} "
          f"grammar and use no catalogued call newer than the floor")
    return 0


if __name__ == "__main__":
    sys.exit(main())
