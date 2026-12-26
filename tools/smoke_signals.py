#!/usr/bin/env python3
"""The smoke watcher's two scripted signals (issues #2397, #2399):
scripted watches, no agent in the watching path.

Both watches are adoptions of the carried signal forms, per the
cards' 2026-12-22 re-derivations: the episode arithmetic is
GameRight's sustained-condition primitive (GR #1045,
``gameright.signal.sustained`` — condition + hold + latch +
evidence, firing once per episode), and a firing is carried to
the DepthDriver desk in the house's hook form (one JSON line,
{decision: silent|wake, ...evidence}; the hook wrappers beside
the standing gpu-smoke-fallback hook translate it). What is
local to this tool is only the sample-gathering, because the
carried form genuinely does not reach the smoke store: no
journal row carries the store's state (the signal system's
ingress stands at GitHub, the Surface Monitor and the Resource
Monitor, plus internal writers), so the reads below poll the
standing read routes. That half stands named on both cards'
faces, before this build, per the re-derivations' terms.

The interpreter is the coupling venv (``~/.venvs/gameright``,
the prescribed venv for consumed GameRight tooling,
coupling.toml): it carries gameright-signal. Under an
interpreter without it the tool refuses, naming the defect —
it never falls back to a hand-rolled episode arithmetic.

verdict (issue #2397) — the Author's flag on action:preview-run
(note 3117264b, placed 2026-12-15). One read of the studio
payload (/api/studio/smoke, through studio-smoke-read's route,
DD #2039: an SSH forward with the remote target written
127.0.0.1, reused when one already listens, closed when this
read opened it). The flagged row's state standing in JUDGED —
the judged verdicts of depthdriver/smoke/verdicts.py, stated
here because the coupling interpreter does not carry the
DepthDriver package; the suite pins this tuple against the
module — is the condition, with hold 0: a judged state is
already judged (the flagemit form, GR #1183). One firing per
verdict: the episode is keyed by the run's identity (the ledger
entry's at + fingerprint), so a new standing verdict is a new
episode, and the firing carries the store's record whole (the
case's ledger entry and the flag note). The flag's disposition
— no person_flag standing on the case, or another note in its
place — closes the watch in silence. An unreadable payload is
inconclusive: silent, never a guess (the gpu-smoke-signal
discipline).

reseat (issue #2399) — the watcher re-seat comparison, in the
substrate cadence's own accounting (protocol/smoke-watcher.md,
DD #1041). The cadence rewrites smoke-substrate-state.json on
the laptop every cycle with the full comparison; this watch
reads that file (one ssh read, base64 transport, the
gpu-smoke-signal pattern) and the missed re-seat stands in
exactly two forms:

- named, not re-seated: the file stands fresh (checked within
  two cycles) and its watcher verdict reads "stale, checkout
  dirty -- named, not re-seated" — re-seat-owed drift the
  cadence saw and cannot cure, left for a human. The sample's
  time is the cycle's own checked_at, so the primitive's hold
  (900s, one cycle) measures the condition's standing time,
  not this watch's poll phase: a boundary passed, uncured.
- the cadence dead: the file stands stale past two cycles, or
  does not stand. The comparison is then made live — the
  payload's watcher.code (the watch's announced stamp,
  trustworthy since DD #2322) against origin/main (git, in the
  shared checkout), under the cadence's own relevance rule (a
  depthdriver/, catalog/ or workflows/ change, or 100+
  commits) — and a standing sample's time is the read's own.

Heads differing alone never fire: drift that touches no
verdict code is the cadence's designed standing state, named
in its log and left standing. The debounced form self-cures
next cycle. A firing carries both heads and the PRs between
them (merge subjects over watcher-head..origin/main). A state
file whose cycle reads unreadable is inconclusive, as is any
failed read: silent, never a guess.

State: $SMOKE_SIGNALS_STATE_DIR (default
~/hooks/state/smoke-signals) holds one latch file per watch —
the primitive's latch record plus the episode key it fired
under; losing it re-opens episodes, as the primitive states.
Output: one JSON line on stdout. Exit 3 is a refusal (the
primitive unreachable); the hook wrappers log it and stay
silent, and a hand run sees the defect named.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# The judged verdicts (depthdriver/smoke/verdicts.py's JUDGED),
# stated here because the coupling interpreter does not carry
# the DepthDriver package; test_smoke_signals pins this tuple
# against the module so the transcription cannot drift silently.
JUDGED = ("pass", "fail", "unjudged")

FLAG_CASE = "action:preview-run"
FLAG_NOTE_ID = "3117264b"

CONDITIONS = [
    {"name": "flag-verdict", "kind": "smoke.verdict",
     "hold_seconds": 0},
    {"name": "watcher-reseat", "kind": "watcher.reseat_missed",
     "hold_seconds": 900},
]

# The substrate cadence's cycle (protocol/smoke-watcher.md):
# 15 minutes. A state file is fresh within two cycles; past
# that the cadence itself is the missed machinery.
CYCLE_SECONDS = 900
FRESH_SECONDS = 2 * CYCLE_SECONDS
COMMIT_BOUND = 100
RELEVANT_PREFIXES = ("depthdriver/", "catalog/", "workflows/")
DIRTY_VERDICT = "stale, checkout dirty -- named, not re-seated"
UNREADABLE_VERDICTS = ("unreadable", "announced stamp unreadable")

STATE_DIR = Path(os.environ.get(
    "SMOKE_SIGNALS_STATE_DIR",
    str(Path.home() / "hooks" / "state" / "smoke-signals")))
REPO = Path(os.environ.get(
    "SMOKE_SIGNALS_REPO", str(Path.home() / "workspace" / "DepthDriver")))
SSH = ["ssh", "-F", str(Path.home() / ".ssh" / "config"), "vira-laptop"]
SUBSTRATE_SUFFIX = r"\Muse\smoke-substrate-state.json"
LAPTOP_TZ = ZoneInfo("America/Chicago")

STUDIO_PORT = int(os.environ.get("SMOKE_SIGNALS_STUDIO_PORT", "28199"))
STUDIO_REMOTE_PORT = 8189


class Refusal(Exception):
    """A defect this tool names rather than works around."""


class Inconclusive(Exception):
    """A read that could not be made; the watch stays silent."""


# -- the carried primitive --------------------------------------

def _primitive():
    try:
        from gameright.signal import sustained
    except ImportError as exc:
        raise Refusal(
            "gameright.signal.sustained is not importable under "
            f"{sys.executable} — this tool runs under the coupling "
            "venv (~/.venvs/gameright, coupling.toml's prescribed "
            "venv, which carries gameright-signal); the episode "
            "arithmetic is the carried primitive's and is not "
            "rebuilt here") from exc
    return sustained


def _condition(name: str):
    sustained = _primitive()
    for condition in sustained.parse_conditions(CONDITIONS):
        if condition.name == name:
            return condition
    raise Refusal(f"no condition declared under {name!r}")


def step(watch: str, state: dict | None, *, standing: bool, at: float,
         evidence: dict, episode: str | None,
         new_episode_resets: bool) -> tuple[dict, dict | None]:
    """Fold one sample through the primitive. Returns (the next
    persisted state, the firing's record or None).

    ``state`` is {"latch": the primitive's record | None,
    "episode": the episode key last fired under}. With
    new_episode_resets (the verdict watch: each new verdict is
    its own occasion), a standing sample under a new episode
    key after a firing opens a fresh episode; without it (the
    re-seat watch: one miss is one episode until it cures), the
    latch holds across episode keys while the condition stands.
    """
    sustained = _primitive()
    condition = _condition(watch)
    state = dict(state or {})
    latch = state.get("latch")
    if (standing and new_episode_resets and latch and latch.get("fired")
            and episode is not None
            and state.get("episode") not in (None, episode)):
        latch = None  # the new verdict's episode opens
    observation = sustained.observe(
        condition, latch,
        sustained.Sample(standing=standing, at=float(at),
                         evidence=dict(evidence)))
    next_state = {"latch": observation.state,
                  "episode": episode if standing else state.get("episode")}
    if not standing:
        next_state["episode"] = None
    firing = observation.firing.record_dict() if observation.firing else None
    return next_state, firing


# -- verdict watch (issue #2397) ---------------------------------

def find_flag_row(payload: dict) -> dict | None:
    """The pinned case's row in the payload, or None when the
    payload carries no such row."""
    for key in ("actions", "workflows", "territory", "ops", "commands"):
        for row in payload.get(key) or []:
            if isinstance(row, dict) and row.get("case") == FLAG_CASE:
                return row
    return None


def verdict_sample(payload: dict) -> dict:
    """One read of the payload as a sample: {standing, at,
    evidence, episode} — or raises Inconclusive when the
    payload does not carry the case at all. ``at`` is the
    caller's read time; the caller fills it in."""
    row = find_flag_row(payload)
    if row is None:
        raise Inconclusive(
            f"the payload carries no row for {FLAG_CASE} — its "
            "derivation does not stand on the current cases")
    flag = row.get("person_flag")
    if not isinstance(flag, dict) or flag.get("id") != FLAG_NOTE_ID:
        # The watch's subject is gone (dispositioned) or another
        # flag stands in its place: silence, with the fact named.
        return {"standing": False, "episode": None,
                "evidence": {"case": FLAG_CASE,
                             "flag": "not standing",
                             "state": row.get("state")}}
    entry = row.get("entry") if isinstance(row.get("entry"), dict) else {}
    standing = row.get("state") in JUDGED
    episode = None
    if entry:
        episode = f"{entry.get('at')}|{entry.get('fingerprint')}"
    evidence = {"case": FLAG_CASE, "state": row.get("state"),
                "entry": entry, "flag": flag}
    return {"standing": standing, "episode": episode,
            "evidence": evidence}


# -- re-seat watch (issue #2399) ---------------------------------

def _checked_at_epoch(substrate: dict) -> float:
    raw = str(substrate.get("checked_at") or "").strip()
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
    except ValueError as exc:
        raise Inconclusive(
            f"the substrate state's checked_at ({raw!r}) is not "
            "in the cadence's stated form") from exc
    return parsed.replace(tzinfo=LAPTOP_TZ).timestamp()


def judge_relevant(names: list[str]) -> bool:
    return any(name.startswith(RELEVANT_PREFIXES) for name in names)


def reseat_sample(substrate: dict | None, substrate_age: float | None,
                  live: dict | None, prs: list[int]) -> dict:
    """The comparison as a sample. ``substrate`` is the cadence's
    state file parsed (None when it does not stand),
    ``substrate_age`` its age in seconds at the read, ``live``
    the fallback comparison {announced, origin_main, drift,
    relevant} (None when no live read stands), ``prs`` the PR
    numbers between the two heads, read by the caller."""
    if substrate is not None and substrate_age is not None \
            and substrate_age <= FRESH_SECONDS:
        watcher = substrate.get("watcher") or {}
        verdict = str(watcher.get("verdict") or "")
        if verdict in UNREADABLE_VERDICTS:
            raise Inconclusive(
                f"the cadence's own cycle reads {verdict!r} — it "
                "named its blindness and retries next cycle")
        standing = verdict == DIRTY_VERDICT
        evidence = {
            "ground": ("named, not re-seated" if standing
                       else "the cadence's standing comparison"),
            "watcher_stamp": watcher.get("announced_stamp"),
            "checkout_head": watcher.get("checkout_head"),
            "origin_main": watcher.get("origin_main"),
            "drift_commits": watcher.get("drift_commits"),
            "judge_relevant_files": watcher.get("judge_relevant_files"),
            "cadence_verdict": verdict,
            "checked_at": substrate.get("checked_at"),
            "prs_between": prs if standing else [],
        }
        episode = None
        if standing:
            episode = (f"{watcher.get('announced_stamp')}|"
                       f"{watcher.get('origin_main')}")
        return {"standing": standing, "at": _checked_at_epoch(substrate),
                "episode": episode, "evidence": evidence}
    # The cadence is dead (its state stale or absent): the
    # comparison is made live, under its own relevance rule.
    if live is None:
        raise Inconclusive(
            "the substrate state stands stale or absent and no "
            "live comparison could be read")
    announced = str(live.get("announced") or "")
    origin_main = str(live.get("origin_main") or "")
    differing = bool(announced) and not origin_main.startswith(announced)
    standing = bool(differing and (live.get("relevant")
                                   or (live.get("drift") or 0) >= COMMIT_BOUND))
    evidence = {
        "ground": "the cadence dead — its state file stands "
                  "stale past two cycles or absent",
        "substrate_age_seconds": substrate_age,
        "watcher_stamp": announced,
        "origin_main": origin_main,
        "drift_commits": live.get("drift"),
        "judge_relevant": bool(live.get("relevant")),
        "prs_between": prs if standing else [],
    }
    episode = f"{announced}|{origin_main}" if standing else None
    return {"standing": standing, "at": None,  # the caller's read time
            "episode": episode, "evidence": evidence}


def prs_between(repo: Path, frm: str, to: str) -> list[int]:
    """The PR numbers merged between two heads, from merge
    subjects over frm..to in the given checkout."""
    out = _git(repo, "log", "--format=%s", f"{frm}..{to}")
    numbers = set()
    for line in out.splitlines():
        match = re.search(r"Merge pull request #(\d+)", line) \
            or re.search(r"\(#(\d+)\)\s*$", line)
        if match:
            numbers.add(int(match.group(1)))
    return sorted(numbers)


# -- reads (thin, impure) -----------------------------------------

def _run(cmd: list[str], timeout: int) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Inconclusive(f"{cmd[0]} could not run: {exc}") from exc
    if done.returncode != 0:
        raise Inconclusive(
            f"{' '.join(cmd[:2])} exited {done.returncode}: "
            f"{(done.stderr or '').strip()[:200]}")
    return done.stdout


def _git(repo: Path, *args: str) -> str:
    return _run(["git", "-C", str(repo), *args], timeout=60)


def read_payload() -> dict:
    """The studio payload through studio-smoke-read's route
    (DD #2039): reuse a forward already listening; otherwise
    open one, read, and close only the forward this read opened.
    The remote target is written 127.0.0.1 — localhost returns
    empty replies on that host (TOOLS.md)."""
    url = f"http://127.0.0.1:{STUDIO_PORT}/api/studio/smoke"

    def fetch() -> dict:
        raw = _run(["curl", "--fail", "--silent", "--show-error",
                    "--max-time", "20", url], timeout=30)
        payload = json.loads(raw)
        if not isinstance(payload, dict) \
                or not isinstance(payload.get("watcher"), dict):
            raise Inconclusive("the payload is not the smoke payload")
        return payload

    try:
        return fetch()
    except Inconclusive:
        pass
    proc = subprocess.Popen(
        SSH[:3] + ["-N", "-o", "ExitOnForwardFailure=yes",
                   "-o", "BatchMode=yes",
                   "-L", f"{STUDIO_PORT}:127.0.0.1:{STUDIO_REMOTE_PORT}",
                   "vira-laptop"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                return fetch()
            except Inconclusive:
                if proc.poll() is not None:
                    break
                time.sleep(0.5)
        raise Inconclusive("the studio endpoint did not answer "
                           "through the forward in 30s")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def read_substrate() -> tuple[dict | None, float | None]:
    """The cadence's state file and its age in seconds, in one
    ssh read (base64 transport, the gpu-smoke-signal pattern).
    (None, None) when the file does not stand."""
    # EncodedCommand: the laptop's sshd hands the command line
    # to cmd, which would split a plain -Command string at its
    # pipes and semicolons; the encoded form carries no
    # metacharacters (the gpu-smoke-signal pattern).
    script = (
        f"$p = $env:USERPROFILE + '{SUBSTRATE_SUFFIX}'; "
        "$f = Get-Item $p -ErrorAction SilentlyContinue; "
        "if (-not $f) { 'ABSENT' } else { "
        "([DateTimeOffset]$f.LastWriteTimeUtc).ToUnixTimeSeconds(); "
        "[Convert]::ToBase64String([IO.File]::ReadAllBytes($f.FullName)) }")
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    out = _run(SSH + ["powershell", "-NoProfile", "-EncodedCommand", encoded],
               timeout=60)
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    if not lines or lines[0] == "ABSENT":
        return None, None
    try:
        written = float(lines[0])
        parsed = json.loads(base64.b64decode(lines[1]).decode("utf-8"))
    except (ValueError, IndexError) as exc:
        raise Inconclusive(f"the substrate state read did not parse: {exc}") \
            from exc
    if not isinstance(parsed, dict):
        raise Inconclusive("the substrate state is not an object")
    return parsed, max(0.0, time.time() - written)


def live_comparison(payload: dict) -> dict:
    """The fallback comparison's live half: the payload's
    announced stamp against origin/main in the shared checkout,
    with the drift and its relevance read by git."""
    announced = str((payload.get("watcher") or {}).get("code") or "")
    _git(REPO, "fetch", "origin", "main", "--quiet")
    origin_main = _git(REPO, "rev-parse", "origin/main").strip()
    if not announced or announced == "code unrecorded":
        raise Inconclusive("the payload announces no watcher code stamp")
    try:
        full = _git(REPO, "rev-parse", "--verify",
                    f"{announced}^{{commit}}").strip()
    except Inconclusive:
        full = announced
    if origin_main.startswith(announced) or full == origin_main:
        return {"announced": announced, "origin_main": origin_main,
                "drift": 0, "relevant": False}
    drift = int(_git(REPO, "rev-list", "--count",
                     f"{full}..{origin_main}").strip() or 0)
    names = _git(REPO, "diff", "--name-only",
                 f"{full}..{origin_main}").splitlines()
    return {"announced": announced, "origin_main": origin_main,
            "drift": drift, "relevant": judge_relevant(names)}


# -- the watches ---------------------------------------------------

def _state_path(watch: str) -> Path:
    return STATE_DIR / f"{watch}.json"


def _load_state(watch: str) -> dict | None:
    try:
        parsed = json.loads(_state_path(watch).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _save_state(watch: str, state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    _state_path(watch).write_text(
        json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")


def _decide(watch: str, sample: dict, *, new_episode_resets: bool) -> dict:
    at = sample.get("at")
    if at is None:
        at = time.time()
    next_state, firing = step(
        watch, _load_state(watch), standing=bool(sample["standing"]),
        at=float(at), evidence=sample["evidence"],
        episode=sample.get("episode"),
        new_episode_resets=new_episode_resets)
    _save_state(watch, next_state)
    if firing:
        return {"decision": "wake", "watch": watch,
                "reason": f"{watch}: the condition fired",
                "firing": firing, "evidence": sample["evidence"]}
    return {"decision": "silent", "watch": watch,
            "reason": f"{watch}: {'standing, hold not met or latched' if sample['standing'] else 'the condition does not stand'}",
            "evidence": sample["evidence"]}


def watch_verdict() -> dict:
    sample = verdict_sample(read_payload())
    sample["at"] = time.time()
    return _decide("flag-verdict", sample, new_episode_resets=True)


def watch_reseat() -> dict:
    substrate, age = read_substrate()
    fresh = substrate is not None and age is not None and age <= FRESH_SECONDS
    live = None
    prs: list[int] = []
    if fresh:
        watcher = substrate.get("watcher") or {}
        if str(watcher.get("verdict") or "") == DIRTY_VERDICT:
            frm = str(watcher.get("checkout_head")
                      or watcher.get("announced_stamp") or "")
            to = str(watcher.get("origin_main") or "")
            if frm and to and frm != to:
                prs = prs_between(REPO, frm, to)
        sample = reseat_sample(substrate, age, None, prs)
    else:
        live = live_comparison(read_payload())
        if live["drift"]:
            prs = prs_between(REPO, str(live["announced"]),
                              str(live["origin_main"]))
        sample = reseat_sample(substrate, age, live, prs)
    return _decide("watcher-reseat", sample, new_episode_resets=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("watch", choices=("verdict", "reseat"))
    args = parser.parse_args(argv)
    try:
        result = watch_verdict() if args.watch == "verdict" else watch_reseat()
    except Refusal as exc:
        print(f"refusal: {exc}", file=sys.stderr)
        return 3
    except Inconclusive as exc:
        result = {"decision": "silent", "watch": args.watch,
                  "reason": f"inconclusive read: {exc}", "evidence": {}}
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
