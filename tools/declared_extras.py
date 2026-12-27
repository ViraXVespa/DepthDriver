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
the judging environment has not installed answers by its
normalised name (playwright, in the guards environment); an
installed one answers from its own metadata, which is exact
(opencv-python-headless -> cv2).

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
                            component_sets, declaration, hard_loads,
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


def completeness() -> list[str]:
    """The declaration's completeness, judged statically: every
    conditional import in the product carries a declared dep."""
    core, extras = declaration()
    allowed = set(sys.stdlib_module_names) | {"depthdriver"}
    for dist_name in core + [d for reqs in extras.values() for d in reqs]:
        allowed |= import_names(dist_name)
    problems = []
    for name, files in sorted(_product_imports().items()):
        if name not in allowed:
            problems.append(
                f"{name}: imported by {len(files)} product file(s) "
                f"(e.g. {sorted(files)[0].relative_to(REPO)}) but no declared "
                "dep carries it — declare it in the set that names its "
                "surface, or in the core dependencies")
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
