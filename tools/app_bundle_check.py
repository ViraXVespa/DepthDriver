#!/usr/bin/env python3
"""The studio app bundle's carriage judge (issue #2107).

    python tools/app_bundle_check.py

The bundle under depthdriver/studio/app/dist/ is a derived surface:
tools/build_app.py builds it from the app sources, byte-deterministically.
It stays committed (issue #1209: the laptop's deploy pull and the wheel
carry it, and Node never runs on the laptop), but it is no longer
hand-carried in app changes. App changes carry sources only; the rebuilt
bundle lands afterwards as its own carry pull request — the last step of
the app change's landing, the shape the fingerprint records' numbering
(issue #2238) and the growth ledger's render (issue #2256) already take:
the mechanical content lands alone, and the check learns the pure
mechanical diff. (The first shape for those surfaces was a workflow
pushing to main directly; branch protection's required status checks
decline a push that brings no checks, so the pull request is the route.)

This judge is the PR-path form of the bundle guard, run by
tools/check_pr.py when a change touches the app. It reads the change
against the merge-base with origin/main and judges its shape:

- Bundle files carried together with anything beyond the change's own
  changelog entry: refused, naming the split. The bundle is
  machine-carried and lands alone; a mixed change pays the merge
  adjudication the carriage exists to remove, and no reading of it can
  tell the build's output from a hand edit riding along.
- Bundle files alone (plus the changelog entry): the pure carry. The
  build runs — once, on this pull request — and the carried bundle must
  be exactly what the tree's app sources build, byte for byte.
- App sources without the bundle: in order, and the build is not paid.
  The run prints the carry the landing owes, so the debt is named on
  the change that incurs it; the landed read
  (.github/workflows/app-bundle.yml) names it on main until the carry
  lands.

One exception stands, recorded here because this judge is its record:
the studio cutover (issue #2477, pull request #2509) replaces the app
wholesale — its bundle and its sources are one surface, and no
sequence of ordinary acts lands it (the sources cannot merge ahead of
the bundle their own e2e serves; the bundle cannot land ahead of
sources that do not yet stand on main). HQ's ruling on #2477
(2026-12-19) allows the rebuilt bundle to ride that one pull request,
proved the way a carry is proved: the build runs, and the carried
bundle must be exactly what the change's sources build, byte for
byte. The allowance is keyed to the landing itself — the change must
carry the cutover's own changelog entry and retire the legacy web
tree, the two facts no other change can stand in — and it expires
with the landing: once the cutover is on main, neither fact can stand
in a later change, and the refusal below governs every change again.
It is not a general relaxation. When the cutover has landed, this
allowance is spent and comes out (its removal is recorded on #2477).

The unscoped read (a push to main, a local run without a base) keeps
the tree-whole freshness check, tools/build_app.py --check, exactly as
it stood: the committed bundle against what the committed source builds.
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
# every pull request carries one, the carry pull request included
# (the fingerprint numbering and the ledger render ride the same way).
FURNITURE = "changelog/unreleased/"

CARRY_OWED = (
    "app_bundle_check: this change carries app sources without the "
    "bundle — the bundle carry is owed at landing: after this change "
    "merges, run `python tools/build_app.py` on the landed main and "
    "land the rebuilt bundle as its own pull request (this check "
    "judges that pull request). The landed read "
    "(.github/workflows/app-bundle.yml) names the debt on main until "
    "the carry lands.")

# The cutover exception's key (issue #2477, pull request #2509; the
# ruling and its reasons stand in this module's head comment): the
# landing's own changelog entry, and the legacy tree it retires. Both
# must stand in the change for the allowance to apply, and the second
# can never stand again once the landing is on main — the tree is
# gone — so the allowance expires with the landing by construction.
CUTOVER_ENTRY = "changelog/unreleased/next-2477-studio-cutover.md"
LEGACY_TREE = "depthdriver/studio/web/"

CUTOVER_NOTE = (
    "app_bundle_check: this change is the studio cutover landing "
    "(issue #2477, pull request #2509), the one exception to the "
    "carriage rule recorded in this judge: the rebuilt bundle rides "
    "the landing, and it is exactly what the change's sources build, "
    "byte for byte. The allowance expires with this landing.")


def cutover_landing(parts: dict[str, list[str]]) -> bool:
    """Whether a classified change is the one excepted landing: it
    carries the cutover's own changelog entry and retires the legacy
    web tree. Anything less — either fact alone, or any other change
    however similar — is judged by the carriage rule as it stands."""
    return CUTOVER_ENTRY in parts["furniture"] and any(
        name.startswith(LEGACY_TREE) for name in parts["others"])


def classify(files: list[str]) -> dict[str, list[str]]:
    """The change's files by their part in the bundle's carriage:
    the bundle itself, the sources it derives from (the app outside
    dist/, and the generator), the change's own furniture, and
    everything else."""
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
    --check's terms; it is called only for the pure carry shape, so
    a sources change never pays for the build."""
    parts = classify(files)
    problems: list[str] = []
    notes: list[str] = []
    if parts["bundle"] and (parts["sources"] or parts["others"]) \
            and cutover_landing(parts):
        # The one excepted landing (see the head comment): the bundle
        # rides, proved the way a carry is proved — the build runs and
        # the carried bundle must be its exact output.
        rc, output = build()
        if rc != 0:
            problems.append(
                "app_bundle_check: this change is the studio cutover "
                "landing (issue #2477, pull request #2509), where the "
                "bundle rides under the recorded exception — but the "
                "carried bundle is not what the change's sources "
                "build, and the exception's proof is the carry's own: "
                "byte for byte. Rebuild with `python "
                "tools/build_app.py` and carry the result. The "
                "build's own read:")
            problems.extend(
                line for line in output.splitlines()
                if line.startswith("build_app:") or line.startswith("  "))
        else:
            notes.append(CUTOVER_NOTE)
    elif parts["bundle"] and (parts["sources"] or parts["others"]):
        problems.append(
            "app_bundle_check: this change carries the studio bundle "
            "together with other content — the bundle is "
            "machine-carried and lands alone. App sources land in "
            "their own pull request; the rebuilt bundle follows as "
            "its own carry pull request, carrying only "
            "depthdriver/studio/app/dist/ and its changelog entry. "
            "Split the change — bundle files: "
            + ", ".join(parts["bundle"])
            + "; other content: "
            + ", ".join(parts["sources"] + parts["others"]))
    elif parts["bundle"]:
        rc, output = build()
        if rc != 0:
            problems.append(
                "app_bundle_check: this change carries only the "
                "bundle, but the bundle is not what the app sources "
                "build — a carry is the build's own output, byte for "
                "byte. Rebuild with `python tools/build_app.py` and "
                "carry the result. The build's own read:")
            # The build's own report, not its chatter: build_app
            # names the differing files as indented lines under its
            # build_app: header, and those are the lines the verdict
            # carries.
            problems.extend(
                line for line in output.splitlines()
                if line.startswith("build_app:") or line.startswith("  "))
    elif parts["sources"]:
        notes.append(CARRY_OWED)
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
    if parts["bundle"] and (not (parts["sources"] or parts["others"])
                            or cutover_landing(parts)) \
            and shutil.which("npm") is None:
        # The carry shape (and the one excepted landing) is judged by
        # running the build, and the build runs where Node runs — the
        # VM, never the laptop (build_app.py's build story). A machine
        # without Node has no verdict to give on a carry; it says so
        # instead of guessing one.
        print("app_bundle_check: this change is a bundle carry, and "
              "judging it runs the build — Node.js and npm run on the "
              "VM, never on the laptop, and this machine has no npm. "
              "The carry is judged in CI instead.", file=sys.stderr)
        return 2
    problems, notes = judge(files, _build)
    for note in notes:
        print(note)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    if parts["bundle"]:
        print("app_bundle_check: the carried bundle is what the app "
              "sources build")
    return 0


if __name__ == "__main__":
    sys.exit(main())
