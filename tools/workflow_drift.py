#!/usr/bin/env python3
"""The GameRight workflow drift check: the checks this tree carries
are the checks its CI workflow runs.

`.github/workflows/gameright.yml` was generated once by
`gameright setup ci` (issue #2184; GameRight #738's consumer form)
and owned thereafter: its header denominates every deliberate
divergence from a fresh generation — the input gating (#894), the
skip verdicts (#1002), the push/concurrency shape (#1000), the
abolished pin (#1222), the prove job (#914), the coupling installs
(#2112). A fresh generation today renders none of those shapes
(measured on the day this check was built: an 816-line diff, the
generator emitting the published-install form throughout), so
whole-file regeneration at landing would silently revert them —
sharpest the coupling installs, without which CI cannot judge the
labelled changelog mode this tree adopted in #2180. That gap is
GameRight #806's. Until the generator can carry a coupled tree's
form, the property this tree can judge is the correspondence, and
the correspondence is what #738's tax actually was: a check-set
change hand-regenerating the workflow in its PR, and drift between
the declared checks and the workflow found by a reader, not a
check.

So this check renders a fresh generation (in place, the standing
file's bytes restored whatever happens) and judges:

- every check the generation wires — one per surface the tree
  carries — is run by the standing workflow, as a job of its own
  or through the prove umbrella's declared selection
  (design/prove_rules.yaml, the shape #914 denominated);
- every check the standing workflow wires as a job names a
  surface the tree still carries.

The byte-level difference from the fresh generation is printed
with its size and its denominations (the standing file's own
header), never silently and never as a failure the correspondence
does not support. The check runs as a scoped guard
(tools/check_pr.py, inputs in tools/affected_tests.py) and at
landing (.github/workflows/gameright-workflows.yml).

The tooling is located, never imported (docs/GAMERIGHT.md), via
tools/roadmap_check.py's finder, and every verdict names it. No
nameable install: plain words and a pass here, a failure when
WORKFLOW_DRIFT_REQUIRED=1 (the landing carry sets it), the
roadmap gate's doctrine (issue #996).
"""
from __future__ import annotations

import difflib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import roadmap_check  # noqa: E402  (the GameRight finder seam)

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "gameright.yml"
RULESET = REPO / "design" / "prove_rules.yaml"
REQUIRED = "WORKFLOW_DRIFT_REQUIRED"

# A check invocation in a workflow's run text: `gameright doc
# changelog check`, `gameright prove file-cap`, the umbrella
# `gameright prove prove`. The name is the surface's check.
CHECK_CMD = re.compile(r"gameright\s+(?:doc|prove)\s+([a-z][a-z0-9-]*)\b")
RUN_KEY = re.compile(r"^(\s*)(-\s+)?run:\s*(.*)$")
HEADER_ISSUE = re.compile(r"issue #(\d+)")


def run_text(workflow: str) -> str:
    """The text of a workflow's run steps, block scalars included —
    the commands it executes, without its comments' prose."""
    lines = workflow.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        m = RUN_KEY.match(lines[i])
        if not m:
            i += 1
            continue
        key_col = len(m.group(1)) + (2 if m.group(2) else 0)
        rest = m.group(3).strip()
        i += 1
        if rest and rest not in ("|", ">", "|-", ">-", "|+", ">+"):
            out.append(rest)
            continue
        block_indent: int | None = None
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            indent = len(line) - len(line.lstrip())
            if block_indent is None:
                if indent <= key_col:
                    break
                block_indent = indent
            if indent < block_indent:
                break
            out.append(line)
            i += 1
    return "\n".join(out)


def wired_checks(workflow: str) -> set[str]:
    """The checks a workflow's run steps invoke, by check name."""
    return set(CHECK_CMD.findall(run_text(workflow)))


def umbrella_selection(ruleset: str) -> set[str]:
    """The checks the prove umbrella selects: the names under the
    ruleset's `checks:` block, minus any entry that disables itself
    (`enabled: false` in its own block)."""
    names: set[str] = set()
    lines = ruleset.splitlines()
    i = 0
    while i < len(lines) and lines[i].rstrip() != "checks:":
        i += 1
    i += 1
    child_indent: int | None = None
    current: str | None = None
    enabled = True

    def settle() -> None:
        if current is not None and enabled:
            names.add(current)

    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            break
        m = re.match(r"([a-z][a-z0-9-]*):\s*$", line.strip())
        if child_indent is None or indent == child_indent:
            if m:
                settle()
                child_indent = indent
                current = m.group(1)
                enabled = True
                continue
        if current is not None and line.strip() == "enabled: false":
            enabled = False
    settle()
    return names


def correspondence(standing: str, fresh: str, ruleset: str
                   ) -> tuple[list[str], list[str], set[str]]:
    """(missing, extra, covered): the fresh generation's checks the
    standing workflow does not run; the checks the standing
    workflow runs as jobs that no detected surface names; and the
    full covered set when the correspondence holds."""
    detected = wired_checks(fresh)
    direct = wired_checks(standing)
    covered = set(direct)
    if "prove" in direct:
        covered |= umbrella_selection(ruleset)
    missing = sorted(detected - covered)
    extra = sorted(direct - detected)
    return missing, extra, covered


def diff_lines(standing: str, fresh: str) -> int:
    """The changed-line count between the standing file and the
    fresh generation, by git's diff (the measure the finding on
    issue #2184 was denominated in); a local unified-diff count
    where git cannot speak."""
    with tempfile.TemporaryDirectory(prefix="dd-workflow-drift-") as tmp:
        a, b = Path(tmp) / "standing", Path(tmp) / "fresh"
        a.write_text(standing, encoding="utf-8")
        b.write_text(fresh, encoding="utf-8")
        proc = subprocess.run(["git", "diff", "--no-index", "--numstat",
                               str(a), str(b)],
                              capture_output=True, text=True, timeout=60)
    if proc.returncode in (0, 1) and proc.stdout.strip():
        added, deleted, _path = proc.stdout.strip().split("\t", 2)
        return int(added) + int(deleted)
    return sum(1 for ln in difflib.unified_diff(
        standing.splitlines(), fresh.splitlines(), lineterm="")
        if ln[:1] in ("+", "-") and not ln.startswith(("+++", "---")))


def fresh_render(gr: str, root: Path) -> tuple[str | None, str]:
    """A fresh generation of the tree's workflow, rendered in place
    and the standing file restored byte for byte, whatever happens.
    (None, output) when the generation itself refuses."""
    standing = WORKFLOW.read_bytes()
    try:
        proc = subprocess.run(
            [gr, "setup", "ci", "--force", "--root", str(root)],
            capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            return None, (proc.stdout + proc.stderr).strip()
        return WORKFLOW.read_text(encoding="utf-8"), ""
    finally:
        WORKFLOW.write_bytes(standing)


def main(argv: list[str] | None = None) -> int:
    gr = roadmap_check.find_gameright()
    version = roadmap_check.tooling_version(gr) if gr else None
    if gr is None or version is None:
        words = ("workflow_drift: no nameable GameRight install found, "
                 "so the workflow's correspondence with the tree's "
                 "check surfaces cannot be judged here.")
        if os.environ.get(REQUIRED) == "1":
            print(f"{words} This run requires the check "
                  f"({REQUIRED}=1), so this is a failure.")
            return 1
        print(f"{words} It passes unjudged, the roadmap gate's "
              "doctrine; CI installs the tooling and judges it there.")
        return 0
    stamp = roadmap_check.coupling_stamp(gr)
    judge = f"gameright {version}" + (f" ({stamp})" if stamp else "")
    fresh, out = fresh_render(gr, REPO)
    if fresh is None:
        tail = "\n".join(out.splitlines()[-6:])
        print(f"workflow_drift: the generation itself refused, judged "
              f"by {judge}:\n{tail}")
        return 1
    standing = WORKFLOW.read_text(encoding="utf-8")
    ruleset = RULESET.read_text(encoding="utf-8") \
        if RULESET.is_file() else ""
    missing, extra, _covered = correspondence(standing, fresh, ruleset)
    if missing or extra:
        for name in missing:
            print(f"workflow_drift: the tree carries the {name} check "
                  f"surface, but no job in .github/workflows/gameright.yml "
                  f"runs it and the prove umbrella does not select it — "
                  f"wire it (a job, or the ruleset's selection), judged "
                  f"by {judge}.")
        for name in extra:
            print(f"workflow_drift: .github/workflows/gameright.yml "
                  f"runs a {name} job, but the tree carries no {name} "
                  f"surface for the generation to wire — the wiring "
                  f"is stale, judged by {judge}.")
        return 1
    detected = wired_checks(fresh)
    diff = diff_lines(standing, fresh)
    header = standing.split("name:", 1)[0]
    cited = sorted({int(n) for n in HEADER_ISSUE.findall(header)})
    print(f"workflow_drift: all {len(detected)} checks the generation "
          f"wires for this tree's surfaces are run by the standing "
          f"workflow, directly or through the prove umbrella's "
          f"selection, judged by {judge}.")
    print(f"workflow_drift: the standing file differs from that fresh "
          f"generation by {diff} diff lines — the denominated "
          f"hand-owned layer (issues "
          f"{', '.join('#' + str(n) for n in cited)} in its header; "
          f"the coupled-tree form the generator cannot yet render is "
          f"GameRight #806), named here, not judged a failure.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
