#!/usr/bin/env python3
"""The roadmap gate: design/roadmap.yaml is sound and its renders are fresh.

The roadmap's source of truth is `design/roadmap.yaml` (GameRight's
roadmap system, adopted in issue #587). The check that guards it is the
tooling's own: `gameright doc roadmap check` validates the source and
fails when the generated surfaces (the root ROADMAP.md, the README
progress block, roadmap-badge.json) are stale against it. This wrapper
finds the installed tooling and runs that check against this repo; it
replaces the retired `dd build-list --roadmap --check` gate, which
guarded the old spec.yaml-generated docs/ROADMAP.md (issue #588).

GameRight is coupled tooling, never a DepthDriver runtime dependency
(docs/GAMERIGHT.md), so the executable is located, not imported:
`$GAMERIGHT_BIN`, then `gameright` on PATH, then the prescribed
per-user venv (`~/.venvs/gameright`). That venv is not an installed
copy: it holds editable installs of the coupled GameRight checkout
(the house coupling pattern, protocol/coupling.md — made by
`tools/coupling.py setup`), so the gate judges with the live tree,
and names that tree's version in its output plus, when the venv
carries its coupling marker, the tree's HEAD — every verdict carries
the tooling that produced it. An install whose version cannot be
named is reported like finding none: a verdict that cannot name its
tooling is the old pin's disease in a new shape (the stale index
edge of issue #586, answered by naming, not by pinning). When no
nameable install is found the gate says so in plain words and
passes — a machine without
the tooling cannot judge freshness.

CI is the one place that pass is not allowed. The workflows install
the tooling into the prescribed venv and set
`ROADMAP_CHECK_REQUIRED=1` on the check steps; with that flag set,
"cannot run here" — no install, or an install whose version cannot
be named — is a failure, not a pass, so a green CI check run means
this gate actually ran (issue #996: until that wiring landed, the
jobs running `tools/check_pr.py` never installed the tooling, and
the gate's green on every push and nightly examined nothing).

One failure is not a failure. The renders embed board-derived item
states (a closed cited issue derives its item done), so a merge
whose PR closes a cited issue stales the renders at the moment of
merge — and no PR CI can see it, because the closure does not exist
until the merge happens (issue #1310; the #1196/#778 sequence left
main red until an unrelated re-render happened to repair it). When
the check fails and every problem it names is a stale render, this
wrapper attributes the staleness before carrying the verdict: if
the source has not changed since the renders were committed and
cited issues have closed since that commit, the staleness is
closure-derived — the gate reports it as a named INFO with the
re-render owed and passes, because a render that was fresh when
committed is not broken by the merge that closed the work it
tracks. Anything else — a source edit newer than the renders, a
structural problem beside the stale surfaces, no closure to
explain the drift — keeps the check's failure, with the reason
named. The attribution reads commit times through `git` and closure
times through `gh`; where either cannot speak (no history, a dirty
tree, no `gh`), it does not guess: the failure stands.

One clean result is not a pass. When the check exits 0 but says the
whole roadmap is UNMEASURED because a cited issue could not be read,
the renders were compared to stored status and a closed issue never
reaches the public block (issue #956). That is the shape issue #1310's
closure excuse cannot see, because the check did not fail. The gate
fails it and names the fix: keep the item's stored status by hand
(the purge's unmeasured items, issue #1310) so the other items derive.
An offline run — no `gh`, no network — says the derivation was not
run for that reason and does not match, so a machine without the
board still passes the way it always has.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import venv_paths  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
REQUIRED_ENV = "ROADMAP_CHECK_REQUIRED"
SOURCE_REL = "design/roadmap.yaml"
RENDER_RELS = ("ROADMAP.md", "roadmap-badge.json")
TREE_RELS = (SOURCE_REL, "ROADMAP.md", "roadmap-badge.json", "README.md")


def required() -> bool:
    """Whether this run must judge. CI sets ROADMAP_CHECK_REQUIRED on
    the check steps: there, a gate that cannot run has failed, not
    passed — the vacuous green is the one verdict CI may not issue."""
    return os.environ.get(REQUIRED_ENV, "").strip().lower() not in ("", "0", "false", "no")


def find_gameright() -> str | None:
    """A GameRight executable, or None when none is installed.

    The prescribed venv is the coupled tree's view (see the module
    header): `tools/coupling.py setup` builds it as editable
    installs of the coupled GameRight checkout, so resolving it
    resolves the live tree, not a copy."""
    env = os.environ.get("GAMERIGHT_BIN")
    if env:
        return env
    on_path = shutil.which("gameright")
    if on_path:
        return on_path
    venv = venv_paths.venv_bin(Path.home() / ".venvs" / "gameright", "gameright")
    if venv.is_file():
        return str(venv)
    return None


def coupling_stamp(exe: str) -> str | None:
    """The coupled tree's stamp for a found executable, or None.

    When the executable is a venv's, the venv may carry the coupling
    marker `tools/coupling.py setup` wrote (which partner, where its
    checkout lives). The stamp names that checkout's live HEAD, so a
    verdict can be read against the exact tree that produced it. A
    venv without the marker — a leftover installed copy — earns no
    stamp: it is named by version alone, and `tools/coupling.py
    status` shows the difference."""
    venv = Path(exe).resolve().parent.parent
    marker = venv / "coupling.json"
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        tree = Path(str(data["path"]))
        run = subprocess.run(["git", "-C", str(tree), "rev-parse",
                              "--short", "HEAD"], capture_output=True,
                             text=True, timeout=30)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None
    if run.returncode != 0 or not run.stdout.strip():
        return None
    return f"coupled tree {data.get('partner', '?')} @ {run.stdout.strip()}"


def tooling_version(exe: str) -> str | None:
    """The version an executable reports, or None when it will not say."""
    try:
        run = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+\.\d+\.\d+)", run.stdout or "")
    return m.group(1) if m else None


# --- Closure attribution (issue #1310) -------------------------------------
#
# The check's problems, when it fails, arrive as a counted block:
#
#     N roadmap problem(s):
#     - ROADMAP.md is stale: run `gameright doc roadmap render`
#     - ...
#
# A stale-render problem line names one of the three generated
# surfaces. Any other problem line (a bad status, an unknown
# milestone, ...) is a defect in the source itself and can never be
# explained by a closure.

STALE_PROBLEM = re.compile(
    r"^- (?:ROADMAP\.md|roadmap-badge\.json|README\.md roadmap block) is stale: "
    r"run `gameright doc roadmap render`$")
PROBLEMS_HEADER = re.compile(r"^\d+ roadmap problem\(s\):$")


def stale_only_problems(output: str) -> list[str] | None:
    """The check's problem lines when every one of them is a stale
    render — the only failure shape a closure can explain. None when
    the output carries no problem block, or any problem that is not
    a stale surface."""
    lines = output.splitlines()
    for i, line in enumerate(lines):
        if PROBLEMS_HEADER.match(line):
            problems = []
            for follow in lines[i + 1:]:
                if not follow.startswith("- "):
                    break
                problems.append(follow)
            if problems and all(STALE_PROBLEM.match(p) for p in problems):
                return problems
            return None
    return None


def _when(text: str | None) -> datetime | None:
    """An ISO timestamp as an aware datetime, or None when unreadable."""
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _git(*args: str) -> str | None:
    """`git` output in this repo, or None when git cannot speak."""
    try:
        run = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return run.stdout if run.returncode == 0 else None


def last_commit_time(relpath: str) -> datetime | None:
    """When the newest commit touching a path landed, or None."""
    out = _git("log", "-1", "--format=%cI", "--", relpath)
    return _when(out) if out is not None else None


def tree_dirty() -> bool | None:
    """Whether the roadmap source or any render surface carries
    uncommitted changes — commit times cannot speak for a tree the
    check judged mid-edit. None when git cannot say."""
    out = _git("status", "--porcelain", "--", *TREE_RELS)
    if out is None:
        return None
    return bool(out.strip())


def repo_slug() -> str | None:
    """The GitHub owner/repo of this checkout's origin, or None."""
    url = _git("remote", "get-url", "origin")
    if not url:
        return None
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?\s*$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else None


def roadmap_items() -> list[dict]:
    """The source's items as written: id, cited issue, stored status
    ("planned" when the source omits it). The source is edited in one
    exact block style (its header says so), so a line scan reads it
    faithfully; this gate never imports the runtime to parse it."""
    text = (REPO / SOURCE_REL).read_text(encoding="utf-8")
    items, current = [], None
    for line in text.splitlines():
        m = re.match(r"^  - id: (\S+)\s*$", line)
        if m:
            current = {"id": m.group(1), "issue": None, "status": "planned"}
            items.append(current)
            continue
        if current is None:
            continue
        m = re.match(r"^    issue: (\d+)\s*$", line)
        if m:
            current["issue"] = int(m.group(1))
            continue
        m = re.match(r"^    status: (\S+)\s*$", line)
        if m:
            current["status"] = m.group(1)
    return items


def closed_at(number: int, slug: str) -> datetime | None:
    """When a GitHub issue closed, or None when it is not closed —
    still open, or unreadable (a deleted issue derives nothing: the
    check itself falls back to the item's stored status for it, so
    it can no more explain a stale render than an open one can)."""
    try:
        run = subprocess.run(
            ["gh", "issue", "view", str(number), "--repo", slug,
             "--json", "state,closedAt"],
            capture_output=True, text=True, timeout=60)
        data = json.loads(run.stdout) if run.returncode == 0 else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if data.get("state") != "CLOSED":
        return None
    return _when(data.get("closedAt"))


def closure_attribution() -> tuple[bool, list[str]]:
    """Whether the stale renders the check just failed on are stale
    only because cited issues closed after the renders were
    committed. Returns the verdict and the plain-words lines that
    carry it — on a False verdict, the line that names why the
    staleness is genuine (or why attribution could not run)."""
    if tree_dirty() is not False:
        return False, ["the working tree has uncommitted changes on the roadmap "
                       "source or its renders (or git cannot speak for it), so "
                       "commit times cannot say what the check judged"]
    # A render writes all three surfaces in one action, but a surface
    # whose content the render leaves unchanged gets no commit — the
    # badge is counts only, and a want-text edit re-renders ROADMAP.md
    # alone (the #1196 branch: badge committed 22:57, source 00:03,
    # ROADMAP.md 00:04). The render's time is therefore the NEWEST
    # surface commit, not the oldest: a source edit with no re-render
    # at all still leaves every surface older than the source.
    render_time = max((t for t in (last_commit_time(p) for p in RENDER_RELS)
                       if t is not None), default=None)
    source_time = last_commit_time(SOURCE_REL)
    if render_time is None or source_time is None:
        return False, ["this checkout has no commit history for the roadmap "
                       "source or its renders, so there is no commit for a "
                       "closure to postdate"]
    if source_time > render_time:
        return False, [f"{SOURCE_REL} last changed at {source_time.isoformat()}, "
                       f"after the renders were committed at {render_time.isoformat()} "
                       "— a source change without a re-render is genuinely stale"]
    slug = repo_slug()
    if slug is None or shutil.which("gh") is None:
        return False, ["the board cannot be read here (no GitHub origin, or no "
                       "`gh`), so no closure can be named"]
    flips = []
    for it in roadmap_items():
        if it["issue"] is None or it["status"] == "done":
            continue  # only an item not already done can flip to done
        closed = closed_at(it["issue"], slug)
        if closed is not None and closed > render_time:
            flips.append((it, closed))
    if not flips:
        return False, [f"no cited issue closed after the renders were committed "
                       f"at {render_time.isoformat()}, and the source is unchanged "
                       "since — the renders were already stale when committed"]
    lines = [f"the staleness above is closure-derived (issue #1310): the source "
             f"has not changed since the renders were committed at "
             f"{render_time.isoformat()}, and cited issues closed after that "
             f"commit —"]
    lines += [f"INFO item {it['id']} derives done: issue #{it['issue']} closed "
              f"at {closed.isoformat()}, after the renders were committed"
              for it, closed in flips]
    lines.append("a re-render is owed (`gameright doc roadmap render`) and the "
                 "next render picks these closures up; the gate passes, because "
                 "a merge closing a cited issue cannot stale a render that was "
                 "fresh when it was committed")
    return True, lines


def derivation_blanked(output: str) -> bool:
    """Whether a clean check left the whole roadmap UNMEASURED
    because a cited issue could not be read (issue #956).

    The check then exits 0 and compares the renders to stored
    status, so the public block can show work as not done while
    the board says it is closed. Issue #1310's closure excuse
    never runs on this shape: the check did not fail. An offline
    run names a different reason and does not match.
    """
    return "state NOT derived" in output and "could not be read" in output


def main() -> int:
    exe = find_gameright()
    if exe is None:
        if required():
            print("roadmap_check: GameRight tooling is not installed on this machine, and "
                  f"{REQUIRED_ENV} is set, so the roadmap gate must run here — a gate that "
                  "cannot run has failed, not passed. Install the tooling (docs/GAMERIGHT.md).")
            return 1
        print("roadmap_check: GameRight tooling is not installed on this machine, so the "
              "roadmap gate cannot run here. Install the tooling (docs/GAMERIGHT.md) to run "
              "it locally; CI installs it and runs this gate there.")
        return 0
    found = tooling_version(exe)
    if found is None:
        if required():
            print(f"roadmap_check: found GameRight at {exe}, but its version cannot be "
                  f"named — the gate only judges with tooling whose version it can name, "
                  f"and {REQUIRED_ENV} is set, so a gate that cannot run has failed, not "
                  "passed. Reinstall the tooling (docs/GAMERIGHT.md).")
            return 1
        print(f"roadmap_check: found GameRight at {exe}, but its version cannot be "
              "named — the gate only judges with tooling whose version it can name, "
              "so it cannot run here. Reinstall the tooling (docs/GAMERIGHT.md) to run "
              "it locally; CI installs it and runs this gate there.")
        return 0
    stamp = coupling_stamp(exe)
    print(f"roadmap_check: judging with GameRight {found} at {exe}"
          + (f" — {stamp}" if stamp else "")
          + " (docs/GAMERIGHT.md).", flush=True)
    run = subprocess.run([exe, "doc", "roadmap", "check", "--root", str(REPO)],
                         capture_output=True, text=True)
    sys.stdout.write(run.stdout or "")
    sys.stderr.write(run.stderr or "")
    if not run.returncode:
        if derivation_blanked(run.stdout or ""):
            print("roadmap_check: the check left the whole roadmap UNMEASURED "
                  "because a cited issue could not be read (issue #956). The "
                  "renders then agree with stored status, so a closed issue "
                  "never reaches the public block, and issue #1310's closure "
                  "excuse does not see it — the check did not fail. Keep that "
                  "item's stored status by hand (the purge's unmeasured items, "
                  "issue #1310) so the other items derive from the board.")
            return 1
        return 0
    if stale_only_problems(run.stdout or "") is not None:
        try:
            derived, lines = closure_attribution()
        except Exception as err:  # attribution must never mint a pass or a crash
            derived, lines = False, [f"the closure attribution could not run ({err})"]
        if derived:
            for line in lines:
                print(f"roadmap_check: {line}")
            return 0
        for line in lines:
            print(f"roadmap_check: not closure-derived: {line}")
    print("roadmap_check: the roadmap source or its renders are stale — "
          "`gameright doc roadmap check` above says which; fix the source through "
          "`gameright doc roadmap` and re-render with `gameright doc roadmap render`.")
    return run.returncode


if __name__ == "__main__":
    sys.exit(main())
