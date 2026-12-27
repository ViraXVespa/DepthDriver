#!/usr/bin/env python3
"""The load graph behind tools/declared_extras.py (issue #2946):
the declaration read from pyproject.toml, the modules a
distribution provides, and the sets a file hard-loads.

The modules a distribution provides are its installed metadata's
answer where it stands installed. Where it does not, the
declaration itself answers, from pyproject.toml's
[tool.depthdriver.declared-modules] table (issue #2990): the
modules of the distributions whose normalised names cannot answer
for them (opencv-python-headless -> cv2, Pillow -> PIL,
PyYAML -> yaml). A distribution standing in neither place answers
by its normalised name, which is all that can be said of it.

A hard load is a component standing unguarded at module level in
the file itself or, recursively, in a module it imports — what
importing the file cannot avoid. An import under a try that
catches ImportError is the code's own statement that the dep is
optional there and counts for nothing (depthdriver/imaging's cv2
is the standing case), as does one under TYPE_CHECKING, which
never runs. A suite's own file is read at any level for its direct
imports — a borrowed test helper's import-time loads run when the
borrowing test runs — and everything below that first hop is
import-time only.
"""
from __future__ import annotations

import ast
import importlib.metadata
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PRODUCT = REPO / "depthdriver"
BLENDER = PRODUCT / "blender"
_NAME = re.compile(r"\s*([A-Za-z0-9._-]+)")


def _dist_name(requirement: str) -> str:
    return _NAME.match(requirement).group(1)


def declaration(repo: Path = REPO) -> tuple[list[str], dict[str, list[str]]]:
    """(core distribution names, {extra: [distribution names]}),
    read from the tree's pyproject.toml at the call."""
    data = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    core = [_dist_name(r) for r in project.get("dependencies", [])]
    extras = {name: [_dist_name(r) for r in reqs]
              for name, reqs in project.get("optional-dependencies", {}).items()}
    return core, extras


def _key(name: str) -> str:
    """A distribution name's matching key (PEP 503's normalisation)."""
    return re.sub(r"[-_.]+", "-", name.lower())


def declared_modules(repo: Path = REPO) -> dict[str, set[str]]:
    """Distribution name -> the modules it provides, as the
    declaration itself states them in pyproject.toml's
    [tool.depthdriver.declared-modules] table (issue #2990): the
    distributions whose modules their normalised names cannot
    answer for. Keyed by the normalised distribution name."""
    data = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))
    table = (data.get("tool", {}).get("depthdriver", {})
             .get("declared-modules", {}))
    return {_key(name): set(modules) for name, modules in table.items()}


def _installed_modules(dist_name: str) -> set[str] | None:
    """The top-level modules a distribution's installed metadata
    names, or None when the distribution does not stand installed
    in this environment."""
    try:
        dist = importlib.metadata.distribution(dist_name)
    except importlib.metadata.PackageNotFoundError:
        return None
    top = dist.read_text("top_level.txt")
    if top:
        return {line.strip() for line in top.splitlines() if line.strip()}
    names = set()
    for path in dist.files or []:
        first = path.parts[0]
        if first.startswith(".") or first.endswith((".dist-info", ".egg-info")):
            continue
        # The grain is the top-level name: a dotted first part
        # (numpy.libs, a wheel's shared-library directory) is its
        # owner's segment, not a module of its own.
        names.add((first[:-3] if first.endswith(".py")
                   else first).split(".")[0])
    return names or {re.sub(r"[-_.]+", "_", dist_name.lower())}


def import_names(dist_name: str) -> set[str]:
    """The top-level modules a distribution provides: its installed
    metadata when it stands installed, else the declaration's own
    mapping where the table carries it (issue #2990), else its
    normalised name."""
    installed = _installed_modules(dist_name)
    if installed is not None:
        return installed
    mapped = declared_modules().get(_key(dist_name))
    if mapped is not None:
        return mapped
    return {re.sub(r"[-_.]+", "_", dist_name.lower())}


def component_sets() -> dict[str, str]:
    """Component module -> the set that declares it, from the
    declaration at the read."""
    _, extras = declaration()
    owner: dict[str, str] = {}
    for name, reqs in extras.items():
        for dist_name in reqs:
            for module in import_names(dist_name):
                owner[module] = name
    return owner


_IMPORTS: dict[Path, tuple[set[str], set[str]]] = {}
_LOADS: dict[Path, set[str]] = {}


def imports_of(path: Path) -> tuple[set[str], set[str]]:
    """(module-level, any-level) unguarded absolute imports named
    in a file. Module level is what importing the file executes:
    statements outside any function body, class bodies included."""
    if path in _IMPORTS:
        return _IMPORTS[path]
    tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    top: set[str] = set()
    anywhere: set[str] = set()

    def guarded_try(node: ast.Try) -> bool:
        for handler in node.handlers:
            if handler.type is None:
                return True
            names = {n.id for n in ast.walk(handler.type)
                     if isinstance(n, ast.Name)}
            if names & {"ImportError", "ModuleNotFoundError", "Exception"}:
                return True
        return False

    def visit(node: ast.AST, in_func: bool = False,
              guarded: bool = False) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, True, guarded)
                continue
            if isinstance(child, ast.If) and any(
                    (isinstance(n, ast.Name) and n.id == "TYPE_CHECKING")
                    or (isinstance(n, ast.Attribute)
                        and n.attr == "TYPE_CHECKING")
                    for n in ast.walk(child.test)):
                for part in child.orelse:
                    visit(part, in_func, guarded)
                continue
            if isinstance(child, ast.Try):
                inner = guarded or guarded_try(child)
                for part in child.body + child.handlers + child.orelse:
                    visit(part, in_func, inner)
                for part in child.finalbody:
                    visit(part, in_func, guarded)
                continue
            if not guarded:
                names: set[str] = set()
                if isinstance(child, ast.Import):
                    names = {a.name for a in child.names}
                elif isinstance(child, ast.ImportFrom) and child.level == 0 \
                        and child.module:
                    names = {child.module} | {
                        f"{child.module}.{a.name}" for a in child.names}
                anywhere.update(names)
                if not in_func:
                    top.update(names)
            visit(child, in_func, guarded)

    visit(tree)
    _IMPORTS[path] = (top, anywhere)
    return top, anywhere


def module_file(dotted: str) -> Path | None:
    parts = dotted.split(".")
    for cut in range(len(parts), 0, -1):
        cand = REPO.joinpath(*parts[:cut])
        if cand.with_suffix(".py").is_file():
            return cand.with_suffix(".py")
        if (cand / "__init__.py").is_file():
            return cand / "__init__.py"
    return None


def import_time_loads(path: Path, owner: dict[str, str],
                      seen: frozenset = frozenset()) -> set[str]:
    """The sets importing a file pulls, through module-level
    imports only, recursively (cached; a cycle on the current path
    contributes nothing further)."""
    if path in _LOADS:
        return _LOADS[path]
    if path in seen:
        return set()
    seen = seen | {path}
    found: set[str] = set()
    top, _ = imports_of(path)
    for dotted in top:
        if dotted.split(".")[0] in owner:
            found.add(owner[dotted.split(".")[0]])
        target = module_file(dotted)
        if target is not None and target != path:
            found |= import_time_loads(target, owner, seen)
    _LOADS[path] = found
    return found


def hard_loads(path: Path, owner: dict[str, str]) -> set[str]:
    """The sets a file hard-loads: the components its own imports
    name outright, plus the import-time loads of every module it
    imports, at any level."""
    found: set[str] = set()
    _, anywhere = imports_of(path)
    for dotted in anywhere:
        if dotted.split(".")[0] in owner:
            found.add(owner[dotted.split(".")[0]])
        target = module_file(dotted)
        if target is not None and target != path:
            found |= import_time_loads(target, owner)
    return found
