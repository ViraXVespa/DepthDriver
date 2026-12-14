#!/usr/bin/env python3
"""The pre-PR landing gate: the preventable set, run locally before a
branch becomes a PR.

    python tools/pre_pr_gate.py [--base REF] [--issue N]

The discipline checks are deterministic and knowable before a PR
opens, yet the loop ran open -> red -> fix -> green — PR #1980 on a
stale demo and unrecorded growth, the triage wave's first eight PRs
on the same family (issue #1994). This gate runs that set through
the repo's own entry points exactly as CI invokes them (the
GameRight changelog and prove commands, check_pr.py's scoped
guards, the release check's demo-freshness form, the claim's
standing on the issue) and reports PASS / MISS per check with the
failing tool's own remediation words. The procedure lives in
protocol/worker-discipline.md.

Scope limit, by design: genuine test failures are signal, not
discipline — no unit suite, e2e suites or wheel smoke here, and a
test-red PR is a normal working state. Every check the gate does
not run is named at the end with its reason. Verdicts: PASS; MISS
(ran, failed); NOT RUN (applies, but could not run here). Exit 0
only when every check passes; 1 on a MISS; 2 when a check could
not run. The header names the GameRight install judging (#586).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import affected_tests  # noqa: E402
import check_pr  # noqa: E402
import roadmap_check  # noqa: E402

PASS, MISS, NOT_RUN = "PASS", "MISS", "NOT RUN"
APP_BUNDLE_STEP = "studio app bundle is current"
TIMEOUT = 900
INCAPABLE = re.compile(r"no such command|unknown command|invalid choice", re.I)
DEMO_CMD = [sys.executable, "-c",
            "import sys; sys.path.insert(0, 'tools'); import release_check; "
            "bad = release_check.stale_demo(); print('\\n'.join(bad)); "
            "sys.exit(1 if bad else 0)"]
EXCLUDED = (
    ("unit tests", "genuine failures are signal, not discipline — and the full suite "
                   "is #859's >25-minute run; CI's shards judge it"),
    ("e2e suites", "browser suites, opt-in locally; CI gates them on the change's "
                   "inputs"),
    ("wheel build + install smoke", "a packaging smoke, not a discipline check; "
                                    "CI's guards job runs it"),
    (APP_BUNDLE_STEP, "an npm ci + vite build (~1m44s here), no fast form; CI's "
                      "guards job runs it when the app changes"),
)


@dataclass
class Result:
    name: str
    verdict: str
    seconds: float = 0.0
    detail: list[str] = field(default_factory=list)
    fix: str | None = None


def git(*args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def issue_from_branch(name: str) -> int | None:
    m = re.match(r"dd-(\d+)(?:-|$)", name or "")
    return int(m.group(1)) if m else None


def claim_verdict(payload: dict) -> tuple[bool, str]:
    """A claim stands on the `claimed` label plus an assignee."""
    labels = {lbl.get("name") for lbl in payload.get("labels") or []}
    if "claimed" in labels and payload.get("assignees"):
        return True, "the issue carries the claim (label + assignee)"
    missing = [w for w, ok in (("the `claimed` label", "claimed" in labels),
                               ("an assignee", bool(payload.get("assignees")))) if not ok]
    return False, "the issue is missing " + " and ".join(missing)


def tally(results: list[Result]) -> int:
    if any(r.verdict == MISS for r in results):
        return 1
    return 2 if any(r.verdict == NOT_RUN for r in results) else 0


def _run(cmd, env=None, timeout=TIMEOUT):
    full = dict(os.environ)
    if env:
        full.update(env)
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=REPO, env=full, capture_output=True,
                              text=True, timeout=timeout)
        return proc.returncode, proc.stdout + proc.stderr, time.monotonic() - started
    except subprocess.TimeoutExpired:
        return None, "", time.monotonic() - started


def timed(name, cmd, env=None, fix=None, gr_version=None) -> Result:
    """Run one check. With gr_version set, a tooling incapacity (a
    stale install without the subcommand) is NOT RUN, not a MISS."""
    rc, out, secs = _run(cmd, env)
    if rc is None:
        return Result(name, NOT_RUN, secs, [f"timed out after {TIMEOUT}s"])
    if rc == 0:
        return Result(name, PASS, secs)
    if gr_version is not None and INCAPABLE.search(out):
        return Result(name, NOT_RUN, secs,
                      [f"the found GameRight ({gr_version or 'unversioned'}) cannot "
                       "run this check — install a current one (docs/GAMERIGHT.md)"])
    tail = [ln for ln in out.strip().splitlines() if ln.strip()][-6:]
    return Result(name, MISS, secs, tail, fix)


def check_claim(issue: int | None) -> Result:
    if issue is None:
        return Result("claim", NOT_RUN, 0.0, ["no issue named for this branch"],
                      "pass --issue N or branch dd-<issue>-<slug>")
    try:
        rc, out, secs = _run(["gh", "issue", "view", str(issue),
                              "--json", "assignees,labels"])
    except FileNotFoundError:
        rc, out, secs = 1, "", 0.0
    if rc != 0:
        return Result("claim", NOT_RUN, secs, ["gh could not read the issue here"])
    ok, why = claim_verdict(json.loads(out))
    if ok:
        return Result("claim", PASS, secs, [f"#{issue}: {why}"])
    return Result("claim", MISS, secs, [f"#{issue}: {why}"],
                  f"comment /claim on #{issue} first (AGENTS.md §1)")


def report(r: Result) -> None:
    print(f"{r.verdict:<7} {r.name} — {r.seconds:.1f}s", flush=True)
    for ln in r.detail:
        print(f"        {ln}", flush=True)
    if r.verdict == MISS and r.fix:
        print(f"        fix: {r.fix}", flush=True)



def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The pre-PR landing gate (issue #1994).")
    ap.add_argument("--base", default=None, help="diff base ref (default: origin/main)")
    ap.add_argument("--issue", type=int, default=None,
                    help="the claimed issue (default: from the branch name)")
    args = ap.parse_args(argv)
    base_ref = args.base or "origin/main"
    try:
        files = affected_tests.changed_files(base_ref)
        branch = git("branch", "--show-current").strip()
    except RuntimeError as exc:
        print(f"pre_pr_gate: {exc}", file=sys.stderr)
        return 2
    gr = roadmap_check.find_gameright()
    version = roadmap_check.tooling_version(gr) if gr else None
    issue = args.issue or issue_from_branch(branch)
    print("pre_pr_gate: the preventable set for this branch, run locally before it "
          "becomes a PR.\n"
          "pre_pr_gate: test failures are signal, not discipline — no unit suite "
          "here, and a test-red PR is a normal working state.\n"
          f"pre_pr_gate: base {base_ref} · {len(files)} changed file(s) · "
          + (f"GameRight {version} at {gr}" if gr else "no GameRight install found"))
    results: list[Result] = []

    def collect(r: Result) -> None:
        results.append(r)
        report(r)

    collect(check_claim(issue))
    with tempfile.TemporaryDirectory(prefix="dd-pre-pr-gate-") as tmp:
        tmp_path = Path(tmp)

        def gr_check(name, cmd, fix):
            if gr:
                collect(timed(name, cmd, fix=fix, gr_version=version))
            else:
                collect(Result(name, NOT_RUN, 0.0, ["no GameRight install found"]))

        gr_check("prove", [gr, "prove", "prove", "--root", ".", "--range",
                           f"{base_ref}...HEAD"] if gr else [],
                 "re-save grown baselines at the file's size and record each in "
                 "design/baseline-growth.json")
        collect(timed("demo freshness", DEMO_CMD))  # stale_demo names its own fix
        steps = check_pr.guard_steps(files, tmp_path, scoped=True)
        dropped = any(s[0] == APP_BUNDLE_STEP for s in steps)
        chain_failed = False
        for name, cmd, env in steps:
            if name == APP_BUNDLE_STEP:
                continue
            if name in check_pr.FRESH_INIT_CHAIN and chain_failed:
                collect(Result(name, NOT_RUN, 0.0,
                               ["skipped — an earlier fresh-init step failed"]))
                continue
            r = timed(name, cmd, env)
            collect(r)
            if name in check_pr.FRESH_INIT_CHAIN and r.verdict == MISS:
                chain_failed = True
        diff = tmp_path / "change.diff"
        diff.write_text(git("diff", "--name-status", f"{base_ref}...HEAD"),
                        encoding="utf-8")
        gr_check("changelog",
                 [gr, "doc", "changelog", "check", "--root", ".", "--diff", str(diff),
                  "--base-ref", base_ref] if gr else [],
                 "add one entry under changelog/unreleased/, named as the check "
                 "directs (changelog/README.md)")
    for name, why in EXCLUDED:
        if name != APP_BUNDLE_STEP or dropped:
            print(f"EXCLUDED {name}: {why}")
    misses = sum(r.verdict == MISS for r in results)
    not_run = sum(r.verdict == NOT_RUN for r in results)
    total = sum(r.seconds for r in results)
    if misses or not_run:
        print(f"pre_pr_gate: FAILED — {misses} miss(es), {not_run} not run, "
              f"{total:.1f}s of checks. Fix and re-run; no PR on a red gate.")
    else:
        print(f"pre_pr_gate: OK — the preventable set passes ({total:.1f}s).")
    return tally(results)


if __name__ == "__main__":
    sys.exit(main())
