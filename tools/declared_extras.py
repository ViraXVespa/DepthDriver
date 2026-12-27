#!/usr/bin/env python3
"""The declared conditional dependency sets, derived and judged.

    python tools/declared_extras.py --sets [--json]
    python tools/declared_extras.py --check EXTRA
    python tools/declared_extras.py --suites EXTRA
    python tools/declared_extras.py --completeness

The Author's ruling (issue #2946, 2026-12-26): "Conditional deps
loading should be part of the tests (and prove?) CIs, too." The
settlement on GR #2090's face gives each half its form: the tests
CI exercises the sets (this tool's --check and --suites, run by
ci.yml's extras job per declared set, the matrix itself derived by
--sets), and prove judges the declaration's completeness statically
(this tool's --completeness, a guard in tools/check_pr.py). Neither
half keeps a list beside the declaration: every answer derives from
pyproject.toml's [project.optional-dependencies] at the read. The
load graph the suites derivation reads is tools/declared_loads.py.

--check EXTRA judges the environment it runs in: every
distribution the set declares stands installed, and every
top-level module the installed distribution names imports.
--suites EXTRA names the unit modules that exercise the set under
the set alone: the modules the importer scan names for its
components (outright, or through a product module importing one),
minus any module whose hard loads cross into another set
(the proportion suite is the specimen: a cv suite by the scan,
it borrows the studio suite's figure helper and so hard-loads the
studio's server; the full suite, whose environment carries
every set, is its carrying run). --completeness reads the product's own imports
(depthdriver/, dd.py) and fails by name on any import no declared
dep carries: not stdlib, not the package itself, and not a
top-level module of a core or extra distribution. A distribution
the judging environment has not installed answers from the
declaration's own mapping (pyproject.toml's
[tool.depthdriver.declared-modules], issue #2990), which names
the modules of the distributions whose normalised names cannot
answer for them; an installed one answers from its own metadata,
which is exact (opencv-python-headless -> cv2), and the
completeness read verifies the mapping against that metadata
wherever the metadata stands to be read — so the verdict judges
the declaration, never the judging environment's installed set.

One stated boundary: depthdriver/blender/ executes inside
Blender's interpreter, whose modules (bpy, bmesh, mathutils, and
that subtree's own sibling scripts) are the host application's,
not any package index's, so the completeness read does not judge
that subtree. A sibling script anywhere else in the product is
the tree's own, likewise.
"""
from __future__ import annotations

import argparse
import ast
import importlib
import importlib.metadata
import json
import re
import sys
from pathlib import Path

from declared_loads import (BLENDER, PRODUCT, REPO, _dist_name,
                            _installed_modules, _key, component_sets,
                            declaration, declared_modules, hard_loads,
                            import_names)


def check_set(extra: str) -> list[str]:
    """Problems with the named set in this environment: a declared
    distribution not installed, or one of its modules not importing.
    An empty list is the set loaded whole."""
    _, extras = declaration()
    if extra not in extras:
        return [f"{extra}: no such set stands declared in pyproject.toml"]
    problems = []
    for dist_name in extras[extra]:
        try:
            importlib.metadata.distribution(dist_name)
        except importlib.metadata.PackageNotFoundError:
            problems.append(f"{extra}: {dist_name} is declared but not installed")
            continue
        for module in sorted(import_names(dist_name)):
            try:
                importlib.import_module(module)
            except Exception as exc:  # an import can fail any way a module can
                problems.append(f"{extra}: {dist_name}'s module {module} "
                                f"does not import: {exc}")
    return problems


def _files_importing(module: str, root: Path) -> set[Path]:
    """Files under root whose source imports the module, in the
    affected_tests scan's forms."""
    patterns = [
        re.compile(rf"^\s*import\s+{re.escape(module)}\b", re.M),
        re.compile(rf"^\s*from\s+{re.escape(module)}\s+import\b", re.M),
        re.compile(rf"^\s*import\s+{re.escape(module)}\.", re.M),
        re.compile(rf"^\s*from\s+{re.escape(module)}\.[\w.]+\s+import\b", re.M),
    ]
    return {p for p in root.rglob("*.py")
            if any(rx.search(p.read_text(encoding="utf-8", errors="ignore"))
                   for rx in patterns)}


def _textual(extra: str, owner: dict[str, str]) -> set[str]:
    """The importer scan's candidates for the set: importers of its
    components, and importers of the product modules that import
    them (tools/affected_tests.py's scan, both hops)."""
    sys.path.insert(0, str(REPO / "tools"))
    import affected_tests
    suites: set[str] = set()
    for module, name in owner.items():
        if name != extra:
            continue
        suites |= affected_tests._importers(module)
        for path in _files_importing(module, PRODUCT):
            rel = path.relative_to(REPO).with_suffix("")
            suites |= affected_tests._importers(".".join(rel.parts))
    return {s for s in suites if s.startswith("tests.unit.")}


def suites_for(extra: str) -> set[str]:
    """The named set's leg in the tests CI: the scan's candidates
    whose hard loads stay inside the set (see the module docstring).
    Empty when the set's suites are not unit modules (the e2e set's
    stand in ci.yml's e2e jobs)."""
    owner = component_sets()
    suites: set[str] = set()
    for dotted in _textual(extra, owner):
        path = REPO.joinpath(*dotted.split(".")).with_suffix(".py")
        if hard_loads(path, owner) <= {extra}:
            suites.add(dotted)
    return suites


def _product_imports() -> dict[str, set[Path]]:
    """Every absolute top-level import in the product, name -> files.
    The blender subtree stands outside (see the module docstring);
    a sibling script is the tree's own, not an import of a dep."""
    found: dict[str, set[Path]] = {}
    for path in list(PRODUCT.rglob("*.py")) + [REPO / "dd.py"]:
        if BLENDER in path.parents:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if not (path.parent / f"{name}.py").is_file():
                    found.setdefault(name, set()).add(path)
    return found


def _mapping_problems(core: list[str],
                       extras: dict[str, list[str]]) -> list[str]:
    """The declared-modules table judged against the metadata this
    environment can read (issue #2990): a table entry the metadata
    contradicts, and a distribution whose metadata provides modules
    its normalised name cannot answer for with no entry standing.
    A distribution this environment cannot see is answered by the
    table and judged where it stands installed — the extras CI's
    per-set checks run in such environments."""
    table = declared_modules()
    problems = []
    for dist_name in core + [d for reqs in extras.values() for d in reqs]:
        installed = _installed_modules(dist_name)
        if installed is None:
            continue
        entry = table.get(_key(dist_name))
        if entry is not None and entry != installed:
            problems.append(
                f"{dist_name}: the declared-modules table names "
                f"{sorted(entry)} but its installed metadata provides "
                f"{sorted(installed)} — the table answers where the "
                "distribution does not stand installed, and there it "
                "must answer truly")
        elif entry is None and installed != {
                re.sub(r"[-_.]+", "_", dist_name.lower())}:
            problems.append(
                f"{dist_name}: its installed metadata provides "
                f"{sorted(installed)}, which its normalised name cannot "
                "answer for — carry them in pyproject.toml's "
                "[tool.depthdriver.declared-modules] so the read answers "
                "where the distribution does not stand installed")
    return problems


def completeness() -> list[str]:
    """The declaration's completeness, judged statically: every
    conditional import in the product carries a declared dep, and
    the declaration's own module mapping answers truly."""
    core, extras = declaration()
    allowed = set(sys.stdlib_module_names) | {"depthdriver"}
    for dist_name in core + [d for reqs in extras.values() for d in reqs]:
        allowed |= import_names(dist_name)
    problems = _mapping_problems(core, extras)
    for name, files in sorted(_product_imports().items()):
        if name not in allowed:
            problems.append(
                f"{name}: imported by {len(files)} product file(s) "
                f"(e.g. {sorted(files)[0].relative_to(REPO)}) but no declared "
                "dep carries it — declare it in the set that names its "
                "surface, or in the core dependencies; a declared dep "
                "that provides it under another name carries its modules "
                "in [tool.depthdriver.declared-modules]")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sets", action="store_true",
                    help="print the declared sets' names, one per line")
    ap.add_argument("--json", action="store_true",
                    help="with --sets, print the names as a JSON list")
    ap.add_argument("--check", metavar="EXTRA",
                    help="judge the named set's load in this environment")
    ap.add_argument("--suites", metavar="EXTRA",
                    help="print the unit modules exercising the named set")
    ap.add_argument("--completeness", action="store_true",
                    help="judge the declaration's completeness (the prove guard)")
    args = ap.parse_args(argv)
    if args.sets:
        _, extras = declaration()
        names = sorted(extras)
        print(json.dumps(names) if args.json else "\n".join(names))
        return 0
    if args.check:
        problems = check_set(args.check)
    elif args.suites:
        for module in sorted(suites_for(args.suites)):
            print(module)
        return 0
    elif args.completeness:
        problems = completeness()
    else:
        ap.print_help()
        return 2
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print("OK" if args.completeness else f"{args.check}: every declared "
          "component stands installed and imports")
    return 0


if __name__ == "__main__":
    sys.exit(main())
