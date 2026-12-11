"""Generation accounting (issue #1111): every gated generation attempt,
recorded against the gates that judged it, read back as a true success
rate.

The failure this answers: production quality was a spread-and-pick
economy — generate 6–16 candidates, judge them with hand-built
instruments, pick one, discard the rest. A picked key is a survivor,
not a measurement: the spread's failures left no record, so the
pipeline's per-generation success rate never appeared anywhere, and
systematic failure modes (hands and markers off-model, a defect
relocated to the neighbouring feature by the fix for the last one)
were invisible in aggregate.

The accounting lives in the smoke ledger — this machine's run record —
as its `generations` section (smoke/ledger.py). An attempt record
names its route (the workflow or driver that generated it), its ask
(one generation request; a spread or retry loop for one key is one
ask), its index within the ask, its seed when it had one, and the
verdict of every gate that judged it: which gate, whether it passed,
and on failure the measured problems in that gate's own words. The
failure classes are the gates' vocabularies, not free text:

    proportions   the key registration gate (imaging/keyreg)
    prop-scale    the pose-variant prop measures (imaging/posevar)
    markers       the marker gate (imaging/markergate)
    faces         the face-consistency gate
    colour        the colour-accuracy gate
    extraction    the figure-keying completeness read (imaging/figurekey)
    prop-set      the prop-set gate (imaging/propset)

An attempt no gate judged is recorded with `ok` None and counted as
unjudged. It is never folded into a pass rate: an ungated generation
posing as a pass is the claim this module exists to prevent.

`report` reads a window of attempts (all of them, or one route's, or
one subject's, or a time span) and returns the numbers: attempts,
first-attempt pass rate, passes by attempt index, and the
failure-mode histogram. `render` says them in plain words.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime

from depthdriver.core.notproven import GENACCT_NOT_PROVEN, not_proven

from . import ledger

# The failure classes, in the gates' own vocabularies. An outcome whose
# class is not one of these is refused at the build, in plain words —
# free-text classes would dissolve the histogram back into anecdotes.
FAILURE_CLASSES = ("proportions", "prop-scale", "markers", "faces",
                   "colour", "extraction", "prop-set")


# ------------------------------------------------------------------ outcomes

def gate_outcome(gate: str, class_: str, check: dict) -> dict:
    """One gate's verdict on one attempt, from the gate's own check
    piece ({ok, problems, ...} — the shape every imaging gate returns):
    {gate, class, ok, failures}, a failure per problem the gate named,
    each carrying the gate's words as the detail."""
    if class_ not in FAILURE_CLASSES:
        raise ValueError(f"unknown failure class {class_!r}: the classes are "
                         + ", ".join(FAILURE_CLASSES))
    ok = bool(check.get("ok"))
    return {"gate": gate, "class": class_, "ok": ok,
            "failures": [] if ok else [{"class": class_, "detail": str(p)}
                                        for p in check.get("problems") or []]}


def proportions_outcome(check: dict) -> dict:
    """The key registration gate's verdict (imaging/keyreg)."""
    return gate_outcome("proportions", "proportions", check)


def markers_outcome(check: dict) -> dict:
    """The marker gate's verdict (imaging/markergate)."""
    return gate_outcome("markers", "markers", check)


def extraction_outcome(check: dict) -> dict:
    """The figure-keying completeness read's verdict (imaging/figurekey)."""
    return gate_outcome("extraction", "extraction", check)


def propset_outcome(check: dict) -> dict:
    """The prop-set gate's verdict (imaging/propset)."""
    return gate_outcome("prop-set", "prop-set", check)


def faces_outcome(check: dict) -> dict:
    """The face-consistency gate's verdict, when that gate records."""
    return gate_outcome("faces", "faces", check)


def colour_outcome(check: dict) -> dict:
    """The colour-accuracy gate's verdict, when that gate records."""
    return gate_outcome("colour", "colour", check)


def posevar_outcomes(check: dict) -> list[dict]:
    """The pose-variant gate's verdict (imaging/posevar), split into its
    two gates: the figure's proportions and the held prop's scale. The
    check merges both gates' problems into one list; a problem belongs
    to the prop gate when it names the prop (the prop branch composes
    every one of its problems around the prop's name, or around the
    words 'the prop'), and to the proportions gate otherwise. When no
    prop was named, the one outcome is the proportions'."""
    problems = [str(p) for p in check.get("problems") or []]
    prop = (check.get("measurements") or {}).get("prop")
    if not prop:
        return [gate_outcome("proportions", "proportions",
                             {"ok": check.get("ok"), "problems": problems})]
    name = str(prop.get("name") or "prop")

    def is_prop(problem: str) -> bool:
        return (re.search(rf"\b{re.escape(name)}\b", problem) is not None
                or "the prop" in problem)

    prop_problems = [p for p in problems if is_prop(p)]
    fig_problems = [p for p in problems if not is_prop(p)]
    return [
        gate_outcome("proportions", "proportions",
                     {"ok": not fig_problems, "problems": fig_problems}),
        gate_outcome("prop-scale", "prop-scale",
                     {"ok": not prop_problems, "problems": prop_problems}),
    ]


# ------------------------------------------------------------------ records

def ask_id(route: str, ask: str, at: str) -> str:
    """The id one ask's attempts share: the route and a digest of the
    ask's words and moment. Two runs of the same words are two asks —
    the moment is part of the digest — and one loop's attempts, recorded
    together, share the id their caller minted once."""
    digest = hashlib.sha1(f"{route}\n{ask}\n{at}".encode("utf-8")).hexdigest()[:10]
    return f"{route}#{digest}"


def attempt_record(route: str, ask: str, index: int, outcomes: list[dict], *,
                   subject: str | None = None, seed: int | None = None,
                   picked: bool = False, at: str | None = None) -> dict:
    """One attempt record, in the ledger's `generations` shape. `ok` is
    the gates' joint verdict: True when every gate that judged the
    attempt passed, False when any failed, None when no gate judged it
    — recorded as unjudged, never as a pass. `failures` flattens the
    gates' failures to {gate, class, detail} for the histogram."""
    outcomes = list(outcomes)
    ok = None if not outcomes else all(o["ok"] for o in outcomes)
    failures = [{"gate": o["gate"], **f} for o in outcomes for f in o["failures"]]
    return {"at": at or ledger.now_iso(), "route": route, "subject": subject,
            "ask": ask, "index": int(index), "seed": seed, "ok": ok,
            "gates": outcomes, "failures": failures, "picked": bool(picked)}


def record_attempts(records: list[dict], path=None) -> int:
    """Append attempt records to the ledger. Returns how many landed."""
    for rec in records:
        ledger.record_generation(rec, path=path)
    return len(records)


def record_spread(route: str, ask: str, attempts: list[dict], *,
                  subject: str | None = None, path=None) -> list[dict]:
    """Record one ask's attempts in one call: `attempts` are
    {outcomes, seed?, picked?} in generation order; the ask id is
    minted once and shared. Returns the saved records."""
    at = ledger.now_iso()
    aid = ask_id(route, ask, at)
    records = [attempt_record(route, aid, i + 1, a["outcomes"],
                              subject=subject, seed=a.get("seed"),
                              picked=bool(a.get("picked")), at=at)
               for i, a in enumerate(attempts)]
    record_attempts(records, path=path)
    return records


# ------------------------------------------------------------------ the report

def _when(text) -> datetime | None:
    """An ISO date or datetime as an aware datetime: a naive value is
    read as local time, so a date-only bound and the ledger's offset-
    carrying stamps compare instead of raising."""
    if not text:
        return None
    when = datetime.fromisoformat(str(text))
    if when.tzinfo is None:
        when = when.astimezone()
    return when


def _core(attempts: list[dict]) -> dict:
    """The rate numbers over one flat list of attempt records."""
    judged = [a for a in attempts if a.get("ok") is not None]
    passed = [a for a in judged if a["ok"]]
    asks: dict[str, list[dict]] = {}
    for a in attempts:
        asks.setdefault(str(a.get("ask")), []).append(a)
    first_judged = 0
    first_passed = 0
    asks_passed = 0
    by_index: dict[int, int] = {}
    for rows in asks.values():
        rows.sort(key=lambda r: int(r.get("index") or 0))
        passing = [r for r in rows if r.get("ok") is True]
        if passing:
            asks_passed += 1
            first = min(int(r.get("index") or 0) for r in passing)
            by_index[first] = by_index.get(first, 0) + 1
        head = next((r for r in rows if int(r.get("index") or 0) == 1), None)
        if head is not None and head.get("ok") is not None:
            first_judged += 1
            if head["ok"]:
                first_passed += 1
    failures: dict[str, int] = {}
    for a in attempts:
        # Attempts per class, not problems per class: a gate that
        # itemizes three measures of one defect must not outweigh a
        # gate that names the same defect once.
        for class_ in {f["class"] for f in a.get("failures") or []}:
            failures[class_] = failures.get(class_, 0) + 1
    return {
        "attempts": len(attempts),
        "judged": len(judged),
        "unjudged": len(attempts) - len(judged),
        "passed": len(passed),
        "attempt_pass_rate": (len(passed) / len(judged)) if judged else None,
        "asks": len(asks),
        "asks_passed": asks_passed,
        "first_attempt": {"judged": first_judged, "passed": first_passed,
                          "rate": (first_passed / first_judged) if first_judged else None},
        "passes_by_index": {str(k): by_index[k] for k in sorted(by_index)},
        "picks": sum(1 for a in attempts if a.get("picked")),
        "failures": dict(sorted(failures.items(), key=lambda kv: (-kv[1], kv[0]))),
    }


def report(attempts: list[dict], *, route: str | None = None,
           subject: str | None = None, since: str | None = None,
           until: str | None = None) -> dict:
    """The success-rate report over a window of attempt records: one
    route's, one subject's, a time span's, or all of them. With no
    route named, a per-route breakdown rides along. Rates are over
    judged attempts and judged asks only — unjudged attempts are
    counted and named, never folded into a denominator."""
    lo, hi = _when(since), _when(until)
    # A date-only `until` names the whole day, not its first instant.
    hi_exclusive = False
    if hi is not None and until and "T" not in str(until):
        from datetime import timedelta

        hi = hi + timedelta(days=1)
        hi_exclusive = True
    rows = []
    for a in attempts:
        if route is not None and a.get("route") != route:
            continue
        if subject is not None and a.get("subject") != subject:
            continue
        at = _when(a.get("at"))
        if lo is not None and (at is None or at < lo):
            continue
        if hi is not None and (at is None or (at >= hi if hi_exclusive else at > hi)):
            continue
        rows.append(a)
    out = {"filters": {"route": route, "subject": subject,
                       "since": since, "until": until},
           **_core(rows)}
    if route is None:
        routes: dict[str, list[dict]] = {}
        for a in rows:
            routes.setdefault(str(a.get("route")), []).append(a)
        out["routes"] = {name: _core(routes[name]) for name in sorted(routes)}
    out["notProven"] = not_proven(GENACCT_NOT_PROVEN)
    return out


def _pct(rate: float | None) -> str:
    return "—" if rate is None else f"{rate:.0%}"


def _core_lines(core: dict) -> list[str]:
    lines = [
        f"Attempts: {core['attempts']} recorded, {core['judged']} judged, "
        f"{core['unjudged']} unjudged. {core['passed']} passed — "
        f"{_pct(core['attempt_pass_rate'])} of judged attempts.",
        f"Asks: {core['asks']}, of which {core['asks_passed']} produced a pass. "
        f"First-attempt pass rate: {_pct(core['first_attempt']['rate'])} "
        f"({core['first_attempt']['passed']} of {core['first_attempt']['judged']} "
        f"asks whose first attempt was judged).",
    ]
    if core["passes_by_index"]:
        parts = ", ".join(f"attempt {k}: {v}" for k, v in core["passes_by_index"].items())
        lines.append(f"Passes by attempt index (the first passing attempt of each passed ask): {parts}.")
    if core["picks"]:
        lines.append(f"Picks: {core['picks']} recorded.")
    if core["failures"]:
        parts = ", ".join(f"{k} {v}" for k, v in core["failures"].items())
        lines.append(f"Failures by class (attempts failing each class; one attempt "
                     f"can fail in more than one class): {parts}.")
    return lines


def render(rep: dict) -> str:
    """The report in plain words, for the CLI and any page that shows it."""
    f = rep["filters"]
    scope = ", ".join(x for x in (
        f"route {f['route']}" if f.get("route") else "all routes",
        f"subject {f['subject']}" if f.get("subject") else "all subjects",
        f"since {f['since']}" if f.get("since") else None,
        f"until {f['until']}" if f.get("until") else None,
    ) if x)
    lines = [f"Generation accounting — {scope}."]
    if rep["attempts"] == 0:
        lines.append("No generation attempts are recorded in this window. "
                     "That is an absence of record, not a zero rate.")
        return "\n".join(lines)
    lines.extend(_core_lines(rep))
    for name, core in (rep.get("routes") or {}).items():
        lines.append(f"Route {name}:")
        lines.extend("  " + line for line in _core_lines(core))
    return "\n".join(lines)
