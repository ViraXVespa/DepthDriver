#!/usr/bin/env python3
"""Pick the unit tests a change touches, so a PR runs only those.

    python tools/affected_tests.py [--base REF] [--list] [--run] [--e2e-needed] [--all]

--base REF    diff base (default: the merge-base of HEAD with origin/main)
--list        print the selected test modules, one per line (default action)
--run         run the selected tests with unittest instead of listing them
--e2e-needed  print true when the change touches the studio or the e2e run itself
--all         select the whole unit suite
--pr          select what the PR path runs: the affected tests plus the
              always-run cross-cutting set (ALWAYS_RUN below)

A change to CI, to this selector, to a shared test helper, or to anything
unmapped selects the whole suite: that is the safe default, and it is also
what a change with no tests of its own gets (a brand-new module with no test
yet must not pass by running nothing).

The diff-based selection follows imports, so it structurally cannot pick a
test whose verdict depends on the tree as a whole rather than on the modules
it imports. Those tests are ALWAYS_RUN: the PR path (tools/check_pr.py)
unions them into every PR's selection, so a cross-cutting inconsistency is
caught on the PR instead of by the full suite on main after the merge.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
UNIT_DIR = REPO / "tests" / "unit"

# Anything here means "run everything": CI itself, this selector, the entry
# point that runs it, the package list, and shared test support.
FULL_TRIGGERS = (
    ".github/workflows/",
    "tools/affected_tests.py",
    "tools/check_pr.py",
    "pyproject.toml",
    "requirements.txt",
    "tests/helpers.py",
    "tests/fixtures/",
)


def all_test_modules() -> set[str]:
    return {"tests.unit." + p.stem for p in sorted(UNIT_DIR.glob("test_*.py"))}


# Tests whose verdict depends on the tree as a whole, not on the modules
# their own file imports: the roadmap source and the surfaces that read
# it (test_config, test_mcp, test_marks), the vocabularies every surface must
# agree on (test_vocabularies), the golden archive the practice story is
# replayed against (test_golden), the demo snapshot built from the whole
# studio (test_pages_demo), and this selector's expectations about the test
# tree itself (test_affected_tests). A change the diff-based selection maps
# elsewhere — or nowhere — can flip any of them: a test file gaining an
# import staled the selector's expectations in PR #378 and no PR ran the
# selector's tests, so the failure surfaced only in the full suite on the
# next PR. Membership is deliberate and small on purpose (the set runs on
# every PR): a module joins when its assertions range over the whole tree
# AND the selection cannot be trusted to pick it when it matters. The set
# is pinned by tests/unit/test_affected_tests.py.
ALWAYS_RUN = frozenset({
    "tests.unit.test_affected_tests",
    "tests.unit.test_config",
    "tests.unit.test_golden",
    "tests.unit.test_marks",
    "tests.unit.test_mcp",
    "tests.unit.test_pages_demo",
    "tests.unit.test_vocabularies",
})


def pr_modules(files: list[str]) -> set[str]:
    """The unit tests the PR path runs for a change: the affected tests
    plus ALWAYS_RUN, the cross-cutting set that always runs."""
    return select_tests(files) | set(ALWAYS_RUN)


def _importers(module: str) -> set[str]:
    """Unit test files whose source imports the given module, in any form:
    `import a.b.c`, `from a.b.c import x`, or `from a.b import c`."""
    out = set()
    parent, _, last = module.rpartition(".")
    patterns = [
        re.compile(rf"^\s*import\s+{re.escape(module)}\b", re.M),
        re.compile(rf"^\s*from\s+{re.escape(module)}\s+import\b", re.M),
    ]
    if parent:
        patterns.append(re.compile(
            rf"^\s*from\s+{re.escape(parent)}\s+import\s+[^#]*\b{re.escape(last)}\b", re.M))
    for path in UNIT_DIR.glob("test_*.py"):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if any(rx.search(text) for rx in patterns):
            out.add("tests.unit." + path.stem)
    return out


def select_tests(files: list[str]) -> set[str]:
    """Unit test modules the changed files touch; the whole suite when the
    change is unmapped, cross-cutting, or has no tests of its own."""
    if not files:
        return all_test_modules()
    selected: set[str] = set()
    for f in files:
        if any(f == t or f.startswith(t) for t in FULL_TRIGGERS):
            return all_test_modules()
        if f.startswith("tests/unit/test_") and f.endswith(".py"):
            selected.add("tests.unit." + Path(f).stem)
        elif f.startswith("tests/unit/"):
            return all_test_modules()
        elif f.startswith("tests/e2e/"):
            pass  # the e2e run itself; no unit tests
        elif f == "dd.py":
            selected.add("tests.unit.test_cli")
        elif f.startswith("depthdriver/studio/") or f.startswith("depthdriver/templates/"):
            selected |= _importers("depthdriver.studio")
            selected.add("tests.unit.test_studio")
        elif f.startswith("depthdriver/") and f.endswith(".py"):
            # Top-level package of the changed module, e.g. depthdriver/core.
            rel = Path(f).relative_to("depthdriver")
            pkg = "depthdriver" + ("." + ".".join(rel.parts[:-1]) if len(rel.parts) > 1 else "")
            selected |= _importers(pkg)
        elif (f.startswith("depthdriver/catalog/") or f.startswith("workflows/")
              or f.startswith("schemas/")):
            # Catalog data: every test that loads the catalog or the Build list.
            selected |= _importers("depthdriver.core.catalog")
            selected |= _importers("depthdriver.core.buildlist")
        elif f == "design/roadmap.yaml":
            # The roadmap source: every test that reads it through the reader.
            selected |= _importers("depthdriver.core.roadmap")
        elif f.startswith("profiles/"):
            selected |= _importers("depthdriver.core.catalog")
            selected.add("tests.unit.test_profiles")
        elif f.startswith(("docs/design/", "design/")):
            selected.add("tests.unit.test_bricks")  # the grep test reads the design docs
            if f.endswith("mcp-server.md"):
                selected.add("tests.unit.test_mcp_doc")  # the inventory guard reads that doc
        elif f.startswith("tools/"):
            candidate = UNIT_DIR / f"test_{Path(f).stem}.py"
            if candidate.is_file():
                selected.add(f"tests.unit.test_{Path(f).stem}")
            else:
                return all_test_modules()
        elif f.startswith(("docs/", ".github/", "README.md", "CONTRIBUTING.md", "AGENTS.md")):
            pass  # words only; the guards still run
        else:
            return all_test_modules()
    if not selected and any(f.startswith(("depthdriver/", "tools/", "tests/unit/")) for f in files):
        return all_test_modules()
    return selected


def e2e_needed(files: list[str]) -> bool:
    """True when the change touches the studio or the e2e run itself."""
    return any(f.startswith("depthdriver/studio/") or f.startswith("tests/e2e/")
               or f.startswith("depthdriver/templates/") or f == "dd.py" for f in files)


def changed_files(base: str | None = None) -> list[str]:
    """Changed files: the branch diff against base, plus uncommitted and
    untracked files, so the same command works before a push."""
    if base is None:
        r = subprocess.run(["git", "merge-base", "origin/main", "HEAD"],
                           cwd=REPO, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("no merge-base with origin/main (fetch it, or pass --base REF)")
        base = r.stdout.strip()
    out: set[str] = set()
    for args in (["diff", "--name-only", f"{base}...HEAD"],
                 ["diff", "--name-only"],
                 ["diff", "--cached", "--name-only"],
                 ["ls-files", "--others", "--exclude-standard"]):
        r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
        out.update(r.stdout.split())
    return sorted(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=None, help="diff base (default: merge-base with origin/main)")
    ap.add_argument("--list", action="store_true", help="print the selected test modules (default)")
    ap.add_argument("--run", action="store_true", help="run the selected tests instead of listing them")
    ap.add_argument("--e2e-needed", action="store_true", help="print true/false for the e2e gate")
    ap.add_argument("--all", action="store_true", help="select the whole unit suite")
    ap.add_argument("--pr", action="store_true",
                    help="select what the PR path runs: the affected tests plus the always-run cross-cutting set")
    args = ap.parse_args(argv)
    try:
        files = changed_files(args.base)
    except RuntimeError as exc:
        print(f"affected_tests: {exc}", file=sys.stderr)
        return 2
    if args.e2e_needed:
        print("true" if e2e_needed(files) else "false")
        return 0
    if args.all:
        modules = all_test_modules()
    elif args.pr:
        modules = pr_modules(files)
    else:
        modules = select_tests(files)
    if args.run:
        if not modules:
            print("affected_tests: no unit tests touch this change")
            return 0
        print("affected_tests: " + " ".join(sorted(modules)))
        return subprocess.run([sys.executable, "-m", "unittest", *sorted(modules), "-v"],
                              cwd=REPO).returncode
    for module in sorted(modules):
        print(module)
    return 0


if __name__ == "__main__":
    sys.exit(main())
