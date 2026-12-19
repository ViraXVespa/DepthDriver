#!/usr/bin/env python3
"""The studio app bundle's standing verify (issues #2107, #2517).

    python tools/app_bundle_check.py

The bundle under depthdriver/studio/app/dist/ is a derived surface:
tools/build_app.py builds it from the app sources, byte-deterministically.
It stays committed (issue #1209: the laptop's deploy pull and the wheel
carry it, and Node never runs on the laptop), and it rides in the same
change as its sources, a generated file under the repo's registry —
the carried form every other derived surface lives under.

This check is the PR-path form of the bundle's verify, run by
tools/check_pr.py when a change touches the app. It reads the change
against the merge-base with origin/main, and on any change that touches
the app — its sources, the bundle itself, or the generator — the build
runs and the carried bundle must be exactly what the change's sources
build, byte for byte. A stale bundle (sources moved, bundle not
rebuilt) and a hand-touched bundle (bundle moved, not the build's
output) fail the same way, in the open, on every app change: the
build's own read names the differing files. A change that touches
nothing of the app gets no verdict here and never pays for the build.

The carriage rule this check used to judge (issue #2107 — app changes
carrying sources only, the rebuilt bundle refused in any mixed change
and landed afterwards as its own carry pull request, with the one
recorded exception for the studio cutover landing, issue #2477) is
retired (issue #2517): the split made a required context certify a
bundle the change did not contain, and serving integrity was never
the split's to carry — the rebuild-diff carries it, standing here as
the verify on every change instead of by exception once. The landed
read (.github/workflows/app-bundle.yml) keeps the same check on main:
the committed bundle against what the committed source builds.

The unscoped read (a push to main, a local run without a base) is
that same tree-whole freshness check, tools/build_app.py --check.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import affected_tests  # noqa: E402

APP = "depthdriver/studio/app/"
DIST = "depthdriver/studio/app/dist/"
GENERATOR = "tools/build_app.py"
# A change's own changelog entry is its furniture, not its content:
# every pull request carries one, and it never makes a change an
# app change on its own.
FURNITURE = "changelog/unreleased/"

CURRENT = (
    "app_bundle_check: the carried bundle is what the change's "
    "sources build, byte for byte.")


def classify(files: list[str]) -> dict[str, list[str]]:
    """The change's files by their part in the app: the bundle itself,
    the sources it derives from (the app outside dist/, and the
    generator), the change's own furniture, and everything else."""
    parts: dict[str, list[str]] = {
        "bundle": [], "sources": [], "furniture": [], "others": []}
    for name in files:
        if name.startswith(DIST):
            parts["bundle"].append(name)
        elif name.startswith(APP) or name == GENERATOR:
            parts["sources"].append(name)
        elif name.startswith(FURNITURE):
            parts["furniture"].append(name)
        else:
            parts["others"].append(name)
    return parts


def judge(files: list[str],
          build) -> tuple[list[str], list[str]]:
    """(problems, notes) for one change. `build` runs the freshness
    build and returns (returncode, output) in tools/build_app.py
    --check's terms; it is called only when the change touches the
    app, so an unrelated change never pays for the build."""
    parts = classify(files)
    problems: list[str] = []
    notes: list[str] = []
    if not (parts["bundle"] or parts["sources"]):
        return problems, notes
    rc, output = build()
    if rc != 0:
        problems.append(
            "app_bundle_check: this change touches the studio app, "
            "and the bundle it carries is not what its sources "
            "build — the bundle rides with its sources and is the "
            "build's own output, byte for byte. Rebuild with "
            "`python tools/build_app.py` and carry the result in "
            "this change. The build's own read:")
        # The build's own report, not its chatter: build_app names
        # the differing files as indented lines under its build_app:
        # header, and those are the lines the verdict carries.
        problems.extend(
            line for line in output.splitlines()
            if line.startswith("build_app:") or line.startswith("  "))
    else:
        notes.append(CURRENT)
    return problems, notes


def _build() -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, "tools/build_app.py", "--check"],
        cwd=REPO, capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


def main(argv: list[str] | None = None) -> int:
    try:
        files = affected_tests.changed_files(None)
    except RuntimeError as exc:
        print(f"app_bundle_check: {exc}", file=sys.stderr)
        return 2
    parts = classify(files)
    if (parts["bundle"] or parts["sources"]) \
            and shutil.which("npm") is None:
        # Judging an app change runs the build, and the build runs
        # where Node runs — the VM, never the laptop (build_app.py's
        # build story). A machine without Node has no verdict to
        # give on the change; it says so instead of guessing one.
        print("app_bundle_check: this change touches the studio "
              "app, and judging it runs the build — and this "
              "machine has no npm. The change is judged in CI "
              "instead.", file=sys.stderr)
        return 2
    problems, notes = judge(files, _build)
    for note in notes:
        print(note)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
