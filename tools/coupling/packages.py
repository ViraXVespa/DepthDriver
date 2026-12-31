# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
from __future__ import annotations
import os
import re
import tomllib
from pathlib import Path


def _project_table(path: Path) -> dict | None:
    """A pyproject's [project] table, or None where the file is
    absent or unreadable — a tree's declaration is read, never
    executed, and an unreadable one simply does not stand."""
    if not path.is_file():
        return None
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return None
    project = data.get("project")
    return project if isinstance(project, dict) else None


def _req_name(spec: object) -> str:
    """The distribution name a requirement string names, in the
    comparison's spelling (PEP 503: runs of -_. fold to a single
    dash, case folds down)."""
    match = re.match(r"[A-Za-z0-9._-]+", str(spec).strip())
    if not match:
        return ""
    return re.sub(r"[-_.]+", "-", match.group(0)).lower()


def derive_packages(tree: Path) -> tuple[list[str] | None, list[str]]:
    """The package list the partner tree's own declaration names.

    (packages, notes): packages is the tree-relative package
    paths a consumer's path set is built from — the root project first, then the
    distributions its pins name, in pin order — or None where
    no derivation stands, with notes holding the plain line
    that says why. The tree states its distributions
    twice over: the pyprojects that carry them (the root's and
    each packages/*/'s — a name-to-path map) and the root
    project's dependency pins (the set an install of the root
    resolves, and so the set a consumer's path set must
    cover). The derivation is the pins read through the
    pyprojects: a distribution joining or leaving the tree
    enters or leaves the list with no hand carried anywhere.
    A dependency the tree does not carry is a third party's —
    the index resolves it, and it is no part of the list. A
    tree with no root project states no pin set; there
    the declared paths are the whole of its declaration, and
    the derivation is all of them.
    """
    declared: dict[str, str] = {}
    root_project = _project_table(tree / "pyproject.toml")
    root_name = ""
    if root_project is not None:
        name = root_project.get("name")
        if isinstance(name, str) and name.strip():
            root_name = _req_name(name)
            declared[root_name] = "."
    packages_dir = tree / "packages"
    if packages_dir.is_dir():
        for child in sorted(packages_dir.iterdir()):
            project = _project_table(child / "pyproject.toml")
            if project is None:
                continue
            name = project.get("name")
            if isinstance(name, str) and name.strip():
                declared[_req_name(name)] = f"packages/{child.name}"
    if not declared:
        return None, [
            f"the tree at {tree} declares no distributions of "
            "its own (no readable pyproject names one), so the "
            "declared package list stands unchecked"
        ]
    if not root_name:
        return sorted(declared.values()), []
    derived = ["."]
    for spec in root_project.get("dependencies") or []:
        name = _req_name(spec)
        if name in declared and declared[name] not in derived:
            derived.append(declared[name])
    return derived, []


def resolve_packages(partner: dict,
                     tree: Path) -> tuple[list[str], list[str]]:
    """The package list a consumption builds its path set from,
    and the lines it prints on the way.

    The tree's own derivation is the list; the declared list is
    the check read against it. A disagreement is one named
    line here, at setup — never a resolution failure in a
    later CI, which is where the hand-carried copy used to
    announce itself (issue #1004). Where no derivation stands,
    the declared list stands and the note says it stands
    unchecked.
    """
    carried = [str(entry).rstrip("/") or "."
               for entry in partner.get("packages") or []]
    derived, notes = derive_packages(tree)
    if derived is None:
        return carried, notes
    if set(derived) != set(carried):
        parts = []
        missing = [path for path in derived if path not in carried]
        extra = [path for path in carried if path not in derived]
        if missing:
            parts.append(f"the tree names {', '.join(missing)} "
                         "the declaration does not")
        if extra:
            parts.append(f"the declaration names {', '.join(extra)} "
                         "the tree does not")
        notes = ["the declared package list disagrees with the "
                 "tree's own declaration (" + "; ".join(parts) +
                 ") — the tree's set is installed"]
    return derived, notes


def _package_src_dirs(tree: Path, package_rel: str) -> list[Path]:
    """The source directories one derived package contributes
    to a path set: its own declaration's setuptools find
    ``where`` set (the src layout every suite package
    declares), or the package directory itself where no find
    stands. An explicit empty package list — the root
    metapackage's form — ships no code and contributes none.
    """
    package_dir = tree / package_rel
    path = package_dir / "pyproject.toml"
    if not path.is_file():
        return [package_dir]
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return [package_dir]
    setuptools_table = data.get("tool", {}).get("setuptools", {})
    packages = setuptools_table.get("packages")
    if isinstance(packages, list):
        return [package_dir] if packages else []
    where = None
    if isinstance(packages, dict):
        where = packages.get("find", {}).get("where")
    if isinstance(where, list) and where:
        return [package_dir / str(entry) for entry in where]
    return [package_dir]


def path_set(partner: dict, tree: Path) -> tuple[str, list[str]]:
    """The path form of a consumed partner (GR #2924): the
    os.pathsep-joined set of source directories a consumer
    puts on its import path to consume the partner tree as it
    stands — no install, no venv. The package set is the
    tree's own derivation (resolve_packages: the declared list
    is the check, the tree is the source), each package mapped
    to the source directories its own declaration names. The
    line is absolute, so a shim consumes it verbatim from any
    working directory.
    """
    packages, notes = resolve_packages(partner, tree)
    dirs: list[str] = []
    for package_rel in packages:
        for src_dir in _package_src_dirs(tree, package_rel):
            resolved = str(src_dir.resolve())
            if resolved not in dirs:
                dirs.append(resolved)
    notes = [
        note.replace("the tree's set is installed",
                     "the tree's set is the path set")
        for note in notes
    ]
    return os.pathsep.join(dirs), notes
