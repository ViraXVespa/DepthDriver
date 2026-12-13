"""Batch scheduling: order a sweep so ComfyUI loads each model as few times
as possible.

Loading a base model is the expensive part of a long sweep, so cases are
grouped by their base model (the footprint declared in the case data: the
catalog lists the base first), and within a base group by their auxiliary
models (VAE, encoders, ControlNet patches), so cases that share everything
sit next to each other.

The ordering is a pure per-case sort key — a case's place depends only on
its own footprint, its own coverage state and its id, never on which other
cases are in the batch. That
is what makes it compose with everything else: any filter (all, missing,
stale, named) selects a subset, and scheduling the subset gives exactly the
full order with the other cases removed. An interrupted sweep therefore
resumes without re-scrambling what is left: the cases still owed come out
in the same relative order they would have run in originally.

When the caller supplies coverage states, owed-ness comes before model
grouping: never-run, interrupted and timed-out cases first (nothing
about them is proven yet), then failed and stale cases, and only then
prompt-redo cases — a case whose last run proved the rigging but did
not record what was asked. A redo never jumps ahead of untested work.
"""
from __future__ import annotations


def footprint(case) -> tuple[str | None, frozenset]:
    """(base model, auxiliary models) for one case, from its declared data.
    The base is None when it is not known (an action whose family spans
    several bases); such cases group together rather than being guessed at."""
    return (case.base, frozenset(m for m in case.models if m != case.base))


# Owed-ness ranks, when coverage states are supplied: untested work first,
# work whose last run proved the rigging but recorded no prompt last.
_STATE_RANK = {"never": 0, "interrupted": 0, "timeout": 0, "fail": 1, "stale": 2,
               "no-prompt": 3, "unjudged": 4, "pass": 5, "skipped": 6,
               "missing": 6, "not-wired": 6, "workflow-only": 6, "uncovered": 6}


def _key(case, states: dict | None = None) -> tuple:
    base, aux = footprint(case)
    rank = _STATE_RANK.get((states or {}).get(case.id), 0) if states else 0
    return (rank, base or "", tuple(sorted(aux)), case.id)


def schedule(cases: list, states: dict | None = None) -> list:
    """The cases in run order. Without states: grouped by base model, then
    by auxiliaries, then by id. With a {case id: coverage state} map, owed
    states rank first (never-run ahead of prompt-redos — see the module
    note) and the footprint grouping orders cases inside each rank.
    Deterministic, and stable under taking subsets (see above)."""
    return sorted(cases, key=lambda c: _key(c, states))


def count_changes(ordered: list) -> dict:
    """How many model changes a run in this order causes: `base` counts the
    times the base model changes between neighbouring cases (each one is an
    unload/reload of the big weights), `aux` the times only the auxiliary
    set changes under an unchanged base. The first case loads from cold and
    is not counted as a change."""
    base = aux = 0
    prev = None
    for case in ordered:
        fp = footprint(case)
        if prev is not None:
            if fp[0] != prev[0]:
                base += 1
            elif fp[1] != prev[1]:
                aux += 1
        prev = fp
    return {"base": base, "aux": aux}


def describe_changes(changes: dict, unscheduled: dict, total: int) -> str:
    """The summary line, in plain words: what the ordering cost, and what the
    same cases in selection order would have cost."""
    if total <= 1:
        return "Model changes: none needed (a single case)."
    saved = unscheduled["base"] - changes["base"]
    saving = f" — grouping saved {saved} base-model reload{'s' if saved != 1 else ''}" if saved > 0 else ""
    return (f"Model changes: {changes['base']} base-model swap{'s' if changes['base'] != 1 else ''} "
            f"(selection order would have caused {unscheduled['base']}), "
            f"{changes['aux']} auxiliary change{'s' if changes['aux'] != 1 else ''}{saving}.")
