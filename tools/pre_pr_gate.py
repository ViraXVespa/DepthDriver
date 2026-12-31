#!/usr/bin/env python3
"""The pre-PR landing gate: the preventable set, run locally before
a branch becomes a PR.

    python tools/pre_pr_gate.py [--base REF] [--issue N]

The discipline checks are deterministic and knowable before a PR
opens, yet the loop ran open -> red -> fix -> green (PR #1980; the
triage wave's first eight PRs — issue #1994). The gate runs that
set through the repo's own entry points, exactly as CI invokes
them, reporting PASS / MISS in the failing tool's own remediation
words. The procedure lives in protocol/worker-discipline.md.

Scope limit: genuine test failures are signal, not discipline — no
unit suite, e2e or wheel smoke here; a test-red PR is a normal working state.
Checks not run are named at the end, with reasons. Verdicts: PASS /
MISS (ran, failed) / NOT RUN (could not run here); exit 0 only when
all pass, 1 on a MISS, 2 on a NOT RUN. The header names the
GameRight install judging (#586).

The GameRight-grammar checks (prove, changelog, code-map) are
consumed through `gameright status landing-check` over the
tree's own declaration, design/landing.yaml (issues #2013,
#2055). The rest of the set — the claim, the commit-message scan,
the scoped guards, the store carriage — a static declaration
cannot name
(each is computed from the branch, the interpreter, or the
change's own files), so the gate runs those as direct steps; the
declaration names them as such in its direct: section, where the
coverage read landing-check prints accounts for them.

The store-carriage leg (issue #3224) is the youngest of those
direct steps. The type-drift read (issue #2893) measures a
game's type copies against the shipped starter template, but it
ran only from a game's seat, pointed at that game — a
DepthDriver landing that changed the template's vocabulary
never opened a consuming store, so three landings' carriage
reached the isekai store late and by hand, or was found missing
by the consuming desk's next leg (issues #3074, #3084, #3214).
The leg runs that read in the landing's own course: owed only
when the branch's range touches the template tree, over each
store named in design/carriage-stores.yaml, measured against
this tree's own template — the template as the branch leaves
it. Its place in a carried run is the claim's: the store is an
input this tree's byte-identity cannot vouch for, so a
byte-identical tree still reads the leg live.

That split is the file's whole nature (issue #2233): the local
runner for the declaration's direct: steps, plus the one
landing-check invocation that consumes the declared checks.
Nothing the gate delegates is re-implemented here — a GameRight
incapacity, in particular, is judged exactly once, in
check_declared, where that invocation lives; the direct steps
never judge an install. (Before the #2013 swap the step runner
carried its own incapacity conversion for the checks it ran
directly; that second judgment is retired.)

A gate run also holds one of this host's gate slots for the
whole run (issue #2349). The landing path runs finishing passes
in parallel, every pass running this gate, and uncapped gates
on a small box stretch until they read as hangs — the cap (at
most two heavy runs at once) stood as a convention nothing
enforced. The slot makes it mechanism: an flock-held file per
slot, so the cap is host-wide across worktrees and a killed
gate frees its slot with the process. A gate that waits prints
that it is waiting, and keeps printing it on a heartbeat —
silence is what made contention read as a hang. The slot
changes only WHEN the checks may run concurrently on this
host, never what they check.

Re-gating is delta-scoped (issue #2602). A green run writes a
marker — a state file in the worktree's git directory, keyed
by branch, carrying the run's head and tree — and only a green
run writes it. The next run reads the marker: a tree
byte-identical to the marker's owes no tree-bound check a run
at all (the verdict carries; the claim, whose input is the
board rather than the tree, is still read live), and any other
advance is judged over the union range since the marker's
head — the branch's own advance plus everything the base
brought in — instead of the whole set from the top. The
discipline is adopted from GameRight's re-gate (GR #1480):
the marker advances only on green, an unreadable marker is
named and answered with a full run, never silently reset.
One check stands outside the union range: the changelog
entry, which the entry law judges against the run's
governing base — the change's own diff — since files the
base brought in stand on both sides of the change and a
union range reads them as the change's carriage
(issue #2971); declaration_for carries the split.
What the scoping changes is the question's width, never its
standard: the range-scoped checks keep their own selection,
and the one whole-tree reader in the set (code-map) still
runs whole on any non-empty delta. The queue side of the
same issue — the gate's own class in the heavy queue, admitted
at seat speed — lives in the queue, not here.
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
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import affected_tests  # noqa: E402
import check_pr  # noqa: E402
import message_scan  # noqa: E402
import roadmap_check  # noqa: E402

PASS, MISS, NOT_RUN = "PASS", "MISS", "NOT RUN"
APP_BUNDLE_STEP = "studio app bundle is current"
TIMEOUT = 900
DECLARATION = REPO / "design" / "landing.yaml"
CARRIAGE_REGISTRY = REPO / "design" / "carriage-stores.yaml"
CARRIAGE_TEMPLATE_DIR = (REPO / "depthdriver" / "templates" / "project"
                         / "depthdriver" / "types")
TEMPLATE_PREFIX = "depthdriver/templates/project/"
DECLARED = ("prove", "changelog", "code-map")  # the gate's checks the declaration covers
LANDING_TIMEOUT = len(DECLARED) * TIMEOUT + 120  # the declared entries' budgets, plus slack
_ENTRY_OK = re.compile(r"^ok (\S+) — .* in ([\d.]+)s \(")
_ENTRY_MISS = re.compile(r"^MISS (\S+) — .* in ([\d.]+)s \(")
_ENTRY_UNRUNNABLE = re.compile(r"^UNRUNNABLE (\S+) — (.*); this entry did not run")
INCAPABLE = re.compile(r"no such command|unknown command|invalid choice", re.I)
EXCLUDED = (
    ("unit tests", "signal, not discipline; the full suite is #859's "
     ">25-minute run; CI's shards judge it"),
    ("e2e suites", "browser suites, opt-in locally; CI gates them on the "
     "change's inputs"),
    ("wheel build + install smoke", "a packaging smoke; CI's guards job runs it"),
    (APP_BUNDLE_STEP, "an npm ci + vite build (~1m44s), no fast form; CI runs "
     "it when the app changes"),
)
GATE_SLOTS = 2  # the house cap: at most two heavy suite runs on this host at once
GATE_SLOT_POLL = 5.0  # seconds between attempts on a held slot set
GATE_SLOT_HEARTBEAT = 30.0  # seconds between "still waiting" lines


def _slot_dir() -> Path:
    return Path.home() / ".cache" / "dd-pre-pr-gate"


def _try_lock(handle) -> bool | None:
    """One non-blocking lock attempt on an open slot file: True
    when the lock is held, False when another gate holds it,
    None when this platform has no lock primitive at all (the
    cap cannot hold there, and the caller says so)."""
    try:
        import fcntl
    except ImportError:
        try:
            import msvcrt
        except ImportError:
            return None
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


class GateSlot:
    """One of this host's gate slots, held for a whole gate run
    (issue #2349; the module docstring carries the why). The slot
    file names its holder (pid + start time) so a waiting gate —
    or a human reading the directory — can see whose runs hold
    the host. Release is closing the file: flock frees the slot
    on every exit path, including a kill, so no stale slot can
    outlive its gate."""

    def __init__(self, handle, waited: float):
        self._handle = handle
        self.waited = waited

    @classmethod
    def acquire(cls, slots: int = GATE_SLOTS, slot_dir: Path | None = None,
                poll: float = GATE_SLOT_POLL,
                heartbeat: float = GATE_SLOT_HEARTBEAT) -> "GateSlot":
        directory = slot_dir if slot_dir is not None else _slot_dir()
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            print("pre_pr_gate: the gate-slot directory cannot be made — "
                  "running without the host cap (issue #2349).", flush=True)
            return cls(None, 0.0)
        started = time.monotonic()
        announced = False
        last_beat = started
        while True:
            for i in range(slots):
                handle = open(directory / f"slot-{i}", "a+b")
                locked = _try_lock(handle)
                if locked is None:
                    print("pre_pr_gate: no file-lock primitive on this "
                          "platform — running without the host cap "
                          "(issue #2349).", flush=True)
                    handle.close()
                    return cls(None, 0.0)
                if locked:
                    handle.seek(0)
                    handle.truncate()
                    handle.write(f"{os.getpid()} {time.time():.0f}\n".encode())
                    handle.flush()
                    waited = time.monotonic() - started
                    if announced:
                        print(f"pre_pr_gate: gate slot acquired after "
                              f"{waited:.0f}s of waiting — running now.",
                              flush=True)
                    return cls(handle, waited)
                handle.close()
            now = time.monotonic()
            if not announced:
                print(f"pre_pr_gate: all {slots} gate slot(s) on this host "
                      "are held — waiting for one to free. This wait is "
                      "the host cap working (issue #2349), not a hang.",
                      flush=True)
                announced = True
            elif now - last_beat >= heartbeat:
                print(f"pre_pr_gate: still waiting for a gate slot "
                      f"({now - started:.0f}s).", flush=True)
                last_beat = now
            time.sleep(poll)

    def release(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def __enter__(self) -> "GateSlot":
        return self

    def __exit__(self, *exc) -> bool:
        self.release()
        return False


MARKER_NAME = "dd-pre-pr-gate.json"


@dataclass
class Plan:
    """How a run is scoped (issue #2602): "full" over the named
    base; "delta" over the union range since the last green
    verdict's head; "carried", when the tree is byte-identical
    to the last green run's and no tree-bound check is owed a
    run at all. `reason` is the sentence the run prints about
    its own scoping — every road back to a full run is named,
    never silent."""
    mode: str
    base: str
    reason: str = ""
    marker_head: str | None = None
    marker_tree: str | None = None
    marker_path: Path | None = None


def marker_path() -> Path | None:
    """The green-verdict marker's home: the worktree's own git
    directory, so the marker belongs to this tree, is never
    committed, and dies with the worktree. None when git cannot
    name it — the run then scopes as if no marker stood."""
    proc = subprocess.run(["git", "rev-parse", "--git-path", MARKER_NAME],
                          cwd=REPO, capture_output=True, text=True)
    if proc.returncode:
        return None
    path = Path(proc.stdout.strip())
    return path if path.is_absolute() else REPO / path


def load_marker(path: Path | None) -> tuple[dict | None, str | None]:
    """(marker, problem): an absent marker is (None, None); a
    present one that cannot be read as its written shape is a
    problem in plain words — never a silent reset, which would
    quietly widen the next run's question (the re-gate
    discipline, GR #1480)."""
    if path is None or not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None, (f"the gate marker at {path} cannot be read as its "
                      "written shape (a JSON object carrying branch, head "
                      "and tree)")
    if not isinstance(data, dict) or not all(
            str(data.get(k) or "") for k in ("branch", "head", "tree")):
        return None, (f"the gate marker at {path} carries no branch, "
                      "head and tree")
    return data, None


def plan_run(marker: dict | None, problem: str | None, branch: str,
             head: str, tree: str, ancestor: bool, clean: bool,
             base_ref: str, path: Path | None) -> Plan:
    """The scoping decision, from the marker and the tree's
    facts alone (the caller reads the facts from git). Every
    road that is not a sound delta ends at a full run with its
    reason, and a green full run rewrites the marker."""
    if problem:
        return Plan("full", base_ref, f"full run — {problem}; a green "
                    "verdict rewrites it.", marker_path=path)
    if marker is None:
        return Plan("full", base_ref, "full run — no green marker stands "
                    "for this branch; a green verdict writes one "
                    "(issue #2602).", marker_path=path)
    if marker["branch"] != branch:
        return Plan("full", base_ref, f"full run — the standing marker "
                    f"names branch {marker['branch']}, not {branch}.",
                    marker_path=path)
    if not clean:
        return Plan("full", base_ref, "full run — the working tree "
                    "carries uncommitted or untracked changes, whose "
                    "verdict no marker may carry.", marker_path=path)
    if not ancestor:
        return Plan("full", base_ref, "full run — the marker's head is "
                    "not an ancestor of HEAD (a rebase or a reset moved "
                    "the branch under it).", marker_path=path)
    if tree == marker["tree"]:
        return Plan("carried", base_ref,
                    "byte-identical tree — the green verdict at "
                    f"{marker['head'][:12]} carries; no tree-bound check "
                    "is owed a run (issue #2602).",
                    marker["head"], marker["tree"], path)
    return Plan("delta", marker["head"],
                "delta re-gate — the last green verdict stands at "
                f"{marker['head'][:12]}; this run judges the union range "
                "since it, the branch's own advance plus everything the "
                "base brought in (issue #2602).",
                marker["head"], marker["tree"], path)


def store_marker(path: Path | None, branch: str, head: str, tree: str,
                 base_sha: str) -> bool:
    """Advance the marker to a green verdict's head. Called only
    on a fully green run; a failed write returns False and the
    caller says so — the verdict stands, the next run simply
    re-earns the scoping."""
    if path is None:
        return False
    try:
        path.write_text(json.dumps(
            {"branch": branch, "head": head, "tree": tree,
             "base": base_sha,
             "at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
            indent=2) + "\n", encoding="utf-8")
    except OSError:
        return False
    return True


def _is_ancestor(ancestor: str, head: str) -> bool:
    proc = subprocess.run(["git", "merge-base", "--is-ancestor",
                           ancestor, head],
                          cwd=REPO, capture_output=True, text=True)
    return proc.returncode == 0


def _working_tree_clean() -> bool:
    proc = subprocess.run(["git", "status", "--porcelain"], cwd=REPO,
                          capture_output=True, text=True)
    return proc.returncode == 0 and not proc.stdout.strip()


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
    """A claim: the `claimed` label plus an assignee."""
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


def _incapable(gr_version: str | None) -> str:
    return (f"GameRight ({gr_version or 'unversioned'}) cannot run "
            "this check — install a current one (docs/GAMERIGHT.md)")


def timed(name, cmd, env=None, fix=None) -> Result:
    """Run one direct step: a zero exit passes; a nonzero exit is a
    MISS carrying the output's tail. A direct step never judges a
    GameRight install — incapacity is judged once, where the
    landing-check invocation lives (check_declared)."""
    rc, out, secs = _run(cmd, env)
    if rc is None:
        return Result(name, NOT_RUN, secs, [f"timed out after {TIMEOUT}s"])
    if rc == 0:
        return Result(name, PASS, secs)
    tail = [ln for ln in out.strip().splitlines() if ln.strip()][-6:]
    return Result(name, MISS, secs, tail, fix)


def landing_argv(gr: str, config: Path) -> list[str]:
    """The seam to GameRight, after the swap (issue #2013): the one
    GameRight invocation the gate makes — `status landing-check`
    over the tree's own declaration. The per-check grammar mapping
    this seam used to build (prove + changelog argv) now lives in
    design/landing.yaml as declared data. Nothing pins a version —
    `gr` is whatever the finder resolves at run time; an install
    that cannot answer is NOT RUN (check_declared's probe)."""
    return [gr, "status", "landing-check", "--root", ".",
            "--config", str(config)]


_CHECK_ENTRY = re.compile(r"^  ([a-z][\w-]*):$")


def _substitute_declaration(text: str, range_ref: str,
                            entry_ref: str) -> str:
    """The declaration copy's text: origin/main replaced by the
    range ref throughout — except inside the changelog entry,
    whose lines take the entry ref. Entry headers are the
    two-space names under checks:; the section ends at the next
    column-0 line."""
    out: list[str] = []
    in_checks = False
    entry: str | None = None
    for line in text.splitlines(keepends=True):
        if line.strip() == "checks:":
            in_checks = True
        elif in_checks and line and not line[0].isspace():
            in_checks = False
            entry = None
        if in_checks:
            m = _CHECK_ENTRY.match(line.rstrip("\n"))
            if m:
                entry = m.group(1)
        ref = entry_ref if entry == "changelog" else range_ref
        out.append(line.replace("origin/main", ref))
    return "".join(out)


def declaration_for(range_ref: str, tmp_path: Path,
                    entry_ref: str) -> Path:
    """The declaration landing-check runs: the committed file when
    both refs are the default origin/main; otherwise a copy with
    the refs substituted, so the declared ranges measure the same
    change set the gate's other checks measure. The two refs
    differ on a delta re-gate (issue #2602): the range ref is the
    last green verdict's head, and the range-scoped checks judge
    the union range since it — the branch's advance plus
    everything the base brought in. The changelog entry is judged
    against the entry ref, the run's governing base: the entry
    law judges what the change itself carries, and files the
    base brought in stand on both sides of that change, so a
    union range handed to the changelog check reads the base's
    landed assignment entries as the change's carriage
    (issue #2971). The board's changelog check, handed the base
    diff, is the reading this keeps the gate's identical to."""
    if range_ref == "origin/main" and entry_ref == "origin/main":
        return DECLARATION
    text = DECLARATION.read_text(encoding="utf-8")
    tmp = tmp_path / "landing.yaml"
    tmp.write_text(_substitute_declaration(text, range_ref, entry_ref),
                   encoding="utf-8")
    return tmp


def parse_landing(out: str) -> dict[str, Result]:
    """landing-check's rendered verdict -> the gate's Results, one
    per entry it reported. A MISS carries the entry's fix (the
    declaration's fix:, printed verbatim by landing-check) and its
    bounded output tail; an UNRUNNABLE entry is the gate's NOT RUN.
    An entry landing-check did not report is absent here — the
    caller names it NOT RUN, never a pass."""
    results: dict[str, Result] = {}
    lines = out.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m = _ENTRY_OK.match(line)
        if m:
            results[m.group(1)] = Result(m.group(1), PASS, float(m.group(2)))
            i += 1
            continue
        m = _ENTRY_MISS.match(line)
        if m:
            name, secs = m.group(1), float(m.group(2))
            fix: str | None = None
            detail: list[str] = []
            i += 1
            while i < len(lines):
                inner = lines[i]
                if inner.startswith("Fix: "):
                    fix = inner[len("Fix: "):]
                    i += 1
                elif inner.startswith("output"):
                    i += 1
                    while i < len(lines) and lines[i].startswith("  "):
                        detail.append(lines[i][2:])
                        i += 1
                    break
                else:
                    break
            results[name] = Result(name, MISS, secs, detail, fix)
            continue
        m = _ENTRY_UNRUNNABLE.match(line)
        if m:
            results[m.group(1)] = Result(m.group(1), NOT_RUN, 0.0,
                                         [m.group(2).strip()])
            i += 1
            continue
        i += 1
    return results


def check_declared(gr: str | None, gr_version: str | None, base_ref: str,
                   tmp_path: Path, entry_ref: str) -> dict[str, Result]:
    """The declaration-covered checks (DECLARED), run once through
    `status landing-check`. Every covered check comes back with a
    verdict: no install, an install that cannot answer the command,
    an invocation that times out, a declaration landing-check
    refuses, or an entry it never reports is a named NOT RUN for
    each affected check — never a pass, never a version verdict.
    The invocation's PATH leads with the found install's directory,
    so the declaration's bare `gameright` resolves to that install."""
    if gr is None:
        return {name: Result(name, NOT_RUN, 0.0,
                             ["no GameRight install found"])
                for name in DECLARED}
    config = declaration_for(base_ref, tmp_path, entry_ref)
    env = {"PATH": str(Path(gr).parent) + os.pathsep
           + os.environ.get("PATH", "")}
    rc, out, secs = _run(landing_argv(gr, config), env,
                         timeout=LANDING_TIMEOUT)
    if rc is None:
        return {name: Result(name, NOT_RUN, 0.0,
                             [f"status landing-check timed out after "
                              f"{LANDING_TIMEOUT}s"])
                for name in DECLARED}
    if INCAPABLE.search(out):
        return {name: Result(name, NOT_RUN, 0.0, [_incapable(gr_version)])
                for name in DECLARED}
    parsed = parse_landing(out)
    tail = [ln for ln in out.strip().splitlines() if ln.strip()][-6:]
    return {name: parsed[name] if name in parsed else Result(
                name, NOT_RUN, 0.0,
                ["status landing-check reported no verdict for this "
                 "check — its own words follow", *tail])
            for name in DECLARED}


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


def check_messages(base_ref: str) -> Result:
    """The branch's own commit messages, scanned for the strings
    that must not travel in them (tools/message_scan.py — the
    CI-skip directive class and the house-private names, issue
    #2133). A hit names the commit and the class, never the string —
    the subject stands with its refused spans redacted to their
    class names, since the scan's output is itself a surface the
    string must not reach."""
    started = time.monotonic()
    try:
        log = git("log", "--format=%H%x1f%B%x1e", f"{base_ref}..HEAD")
    except RuntimeError as exc:
        return Result("commit messages", NOT_RUN, 0.0, [str(exc)])
    bad: list[str] = []
    for record in log.split("\x1e"):
        sha, sep, body = record.strip("\n").partition("\x1f")
        if not sep:
            continue
        hits = message_scan.scan_message(body)
        if hits:
            subject = body.strip().splitlines()[0] if body.strip() else ""
            named = message_scan.redact(subject)
            bad.append(f"{sha[:12]} {named} — carries " + "; ".join(hits))
    secs = time.monotonic() - started
    if bad:
        return Result("commit messages", MISS, secs, bad,
                      "rewrite the named commit message(s) without the "
                      "refused string — describe it, never quote it "
                      "(issue #2133)")
    return Result("commit messages", PASS, secs)


def template_touched(files: list[str]) -> bool:
    """Whether the branch's range touches the shipped template
    tree — the one fact that owes the carriage leg a run. A
    landing that touches no template file pays nothing."""
    return any(f.startswith(TEMPLATE_PREFIX) for f in files)


def _checkout_root() -> Path:
    """The main checkout's root — the anchor the registry's
    sibling store paths resolve against. A worktree's own root
    sits deeper than the checkout's, so the anchor is read from
    git (the common dir's parent), not from this file's tree;
    git unable to name it falls back to this tree."""
    proc = subprocess.run(["git", "rev-parse", "--path-format=absolute",
                           "--git-common-dir"], cwd=REPO,
                          capture_output=True, text=True)
    if proc.returncode or not proc.stdout.strip():
        return REPO
    return Path(proc.stdout.strip()).parent


def _store_path(raw: str, anchor: Path) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = anchor / path
    return Path(os.path.normpath(path))


def carriage_stores(registry: Path, anchor: Path) -> tuple[list[dict], str | None]:
    """The registry's stores, read and judged at the door: the
    entries that stand in form ({name, root}, the root resolved
    against the anchor), or a problem in plain words when the
    registry cannot be read as its written shape — never a
    silent empty list, which would read as every store carried."""
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from depthdriver import yamlio
    try:
        doc = yamlio.load(registry)
    except Exception:
        return [], f"the carriage registry at {registry} cannot be read"
    if not isinstance(doc, dict) or not isinstance(doc.get("stores"), list):
        return [], (f"the carriage registry at {registry} carries no "
                    "stores list — it names no consuming store")
    stores: list[dict] = []
    for index, item in enumerate(doc["stores"], start=1):
        if (not isinstance(item, dict)
                or not isinstance(item.get("name"), str) or not item["name"]
                or not isinstance(item.get("game"), str) or not item["game"]):
            return [], (f"the carriage registry's entry {index} does not "
                        "name its store — a name and a game path — so it "
                        "stands in no form the leg can read")
        stores.append({"name": item["name"],
                       "root": _store_path(item["game"], anchor)})
    if not stores:
        return [], (f"the carriage registry at {registry} names no "
                    "consuming stores — the leg has nothing to read")
    return stores, None


def check_carriage(files: list[str], registry: Path = CARRIAGE_REGISTRY,
                   template_dir: Path = CARRIAGE_TEMPLATE_DIR,
                   anchor: Path | None = None) -> Result | None:
    """The store-carriage leg (issue #3224): owed only by a
    branch whose range touches the shipped template tree — any
    other branch returns None and pays nothing. For each
    consuming store named in the registry the leg runs the
    standing type-drift read (depthdriver.typedrift, issue
    #2893) over the store's game, measured against this tree's
    own template. A drifted copy is a MISS naming the store and
    each missing declaration in the read's own words; a named
    store not standing on this machine is a named absence and
    the leg is NOT RUN — the read did not run over it here, and
    an unrun read is never a pass over a stale copy."""
    if not template_touched(files):
        return None
    started = time.monotonic()
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from depthdriver import CONFIG_NAME
    from depthdriver.config.load import load_game
    from depthdriver.typedrift import type_drift
    stores, problem = carriage_stores(
        registry, anchor if anchor is not None else _checkout_root())
    if problem:
        return Result("store carriage", NOT_RUN,
                      time.monotonic() - started, [problem])
    detail: list[str] = []
    drifted = False
    absent = False
    for store in stores:
        root = store["root"]
        if not root.is_dir():
            absent = True
            detail.append(f"{store['name']}: not standing on this machine "
                          f"({root}) — a named absence; the carriage read "
                          "did not run over it")
            continue
        if not (root / CONFIG_NAME).is_file():
            absent = True
            detail.append(f"{store['name']}: {root} carries no "
                          f"{CONFIG_NAME} — not a store standing there; "
                          "the carriage read did not run over it")
            continue
        drift = type_drift(load_game(root), template_dir=template_dir)
        if drift["fail"]:
            drifted = True
            detail.append(f"{store['name']} ({root}): {drift['message']}")
            for row in drift["rows"]:
                for word in row["drift"]:
                    detail.append(f"  {row['type']}: {word}")
        else:
            detail.append(f"{store['name']}: {drift['message']}")
        for word in drift.get("record_refusals") or []:
            detail.append(f"  record: {word}")
    secs = time.monotonic() - started
    if drifted:
        return Result("store carriage", MISS, secs, detail,
                      "bring the named store's copy forward — a file act "
                      "on the game, in the open — and re-run the gate; "
                      "or name the drift standing, with its ground, on "
                      "the landing record (issue #3224)")
    if absent:
        return Result("store carriage", NOT_RUN, secs, detail)
    return Result("store carriage", PASS, secs, detail)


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
        branch = git("branch", "--show-current").strip()
        head = git("rev-parse", "HEAD").strip()
        tree = git("rev-parse", "HEAD^{tree}").strip()
        base_sha = git("rev-parse", base_ref).strip()
    except RuntimeError as exc:
        print(f"pre_pr_gate: {exc}", file=sys.stderr)
        return 2
    if args.base is not None:
        # A caller-named base governs the whole run; the marker
        # neither scopes it nor advances on it (issue #2602).
        plan = Plan("full", base_ref)
    else:
        path = marker_path()
        marker, problem = load_marker(path)
        ancestor = bool(marker) and _is_ancestor(marker["head"], head)
        plan = plan_run(marker, problem, branch, head, tree, ancestor,
                        _working_tree_clean(), base_ref, path)
    try:
        files = affected_tests.changed_files(plan.base)
    except RuntimeError as exc:
        print(f"pre_pr_gate: {exc}", file=sys.stderr)
        return 2
    if plan.mode == "carried":
        return _run_carried(plan, branch, head, tree, base_sha, args, files)
    with GateSlot.acquire():
        rc = _run_gate(plan.base, files, branch, args, plan,
                       entry_ref=base_ref)
    if args.base is not None:
        return rc
    if rc == 0:
        if store_marker(plan.marker_path, branch, head, tree, base_sha):
            print(f"pre_pr_gate: green marker advanced to {head[:12]} — "
                  "the next run re-gates from here.")
        else:
            print("pre_pr_gate: the verdict is green but the marker "
                  "could not be written; the next run re-earns the "
                  "full set.")
    elif plan.mode == "delta":
        print("pre_pr_gate: the marker does not advance on a red "
              f"verdict — the next run re-gates from "
              f"{plan.marker_head[:12]}.")
    return rc


def _run_carried(plan: Plan, branch: str, head: str, tree: str,
                 base_sha: str, args: argparse.Namespace,
                 files: list[str]) -> int:
    """The empty delta (issue #2602): HEAD's tree is byte-identical
    to the last green run's, so every tree-bound check's inputs are
    unchanged and its verdict carries — no slot is taken and no
    check re-runs. The claim's input is the board, not the tree,
    so it is read live: a claim released since the green run
    still fails here. The carriage leg's second input is the
    store, not the tree — a store carried backward since the
    green run is not this tree's byte-identity to vouch for —
    so where the branch's range touches the template tree the
    leg is read live here too, the claim's own treatment
    (issue #3224)."""
    issue = args.issue or issue_from_branch(branch)
    print("pre_pr_gate: the preventable set for this branch, run locally "
          "before it becomes a PR.\n"
          f"pre_pr_gate: {plan.reason}\n"
          "pre_pr_gate: the claim is read live — its input is the "
          "board, not the tree.")
    results: list[Result] = []
    r = check_claim(issue)
    report(r)
    results.append(r)
    carriage = check_carriage(files)
    if carriage is not None:
        report(carriage)
        results.append(carriage)
    if tally(results) == 0:
        if store_marker(plan.marker_path, branch, head, tree, base_sha):
            print(f"pre_pr_gate: OK — the preventable set passes "
                  f"(carried from {plan.marker_head[:12]}; marker "
                  f"advanced to {head[:12]}).")
        else:
            print(f"pre_pr_gate: OK — the preventable set passes "
                  f"(carried from {plan.marker_head[:12]}).")
        return 0
    print("pre_pr_gate: FAILED — the live-read checks above do not "
          "all stand; the tree-bound verdict still carries, and "
          "this run re-reads them once they are restored.")
    return tally(results)


def _run_gate(base_ref: str, files: list[str], branch: str,
              args: argparse.Namespace, plan: Plan | None = None,
              entry_ref: str = "origin/main") -> int:
    gr = roadmap_check.find_gameright()
    version = roadmap_check.tooling_version(gr) if gr else None
    issue = args.issue or issue_from_branch(branch)
    print("pre_pr_gate: the preventable set for this branch, run locally before it "
          "becomes a PR.\n"
          "pre_pr_gate: test failures are signal, not discipline — no unit suite "
          "here, and a test-red PR is a normal working state.\n"
          f"pre_pr_gate: base {base_ref} · {len(files)} changed file(s) · "
          + (f"GameRight {version} at {gr}" if gr else "no GameRight install found")
          + ((f" · {stamp}" if (stamp := roadmap_check.coupling_stamp(gr))
              else "") if gr else "")
          + (f"\npre_pr_gate: {plan.reason}" if plan is not None and plan.reason
             else ""))
    results: list[Result] = []

    def collect(r: Result) -> None:
        results.append(r)
        report(r)

    # A direct step: the claim names this branch's own issue, which
    # no static declaration can know.
    collect(check_claim(issue))
    # A direct step: the branch's own commit messages, which no
    # static declaration can know either.
    collect(check_messages(base_ref))
    with tempfile.TemporaryDirectory(prefix="dd-pre-pr-gate-") as tmp:
        tmp_path = Path(tmp)
        declared = check_declared(gr, version, base_ref, tmp_path,
                                  entry_ref)
        collect(declared["prove"])
        collect(declared["code-map"])
        # Direct steps: the scoped guards are computed from this
        # change's own files, with chain semantics a declaration
        # has no form for.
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
        # A direct step: the store-carriage leg is computed from
        # this change's own files — owed only when the range
        # touches the shipped template tree (issue #3224).
        carriage = check_carriage(files)
        if carriage is not None:
            collect(carriage)
        collect(declared["changelog"])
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
