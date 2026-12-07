"""Batch scheduling: order a sweep so ComfyUI loads each model as few times
as possible.

Loading a base model is the expensive part of a long sweep, so cases are
grouped by their base model (the footprint declared in the case data: the
catalog lists the base first), and within a base group by their auxiliary
models (VAE, encoders, ControlNet patches), so cases that share everything
sit next to each other.

The ordering is a pure per-case sort key — a case's place depends only on
its own footprint and id, never on which other cases are in the batch. That
is what makes it compose with everything else: any filter (all, missing,
stale, named) selects a subset, and scheduling the subset gives exactly the
full order with the other cases removed. An interrupted sweep therefore
resumes without re-scrambling what is left: the cases still owed come out
in the same relative order they would have run in originally.
"""
from __future__ import annotations


def footprint(case) -> tuple[str | None, frozenset]:
    """(base model, auxiliary models) for one case, from its declared data.
    The base is None when it is not known (an action whose family spans
    several bases); such cases group together rather than being guessed at."""
    return (case.base, frozenset(m for m in case.models if m != case.base))


def _key(case) -> tuple:
    base, aux = footprint(case)
    return (base or "", tuple(sorted(aux)), case.id)


def schedule(cases: list) -> list:
    """The cases in run order: grouped by base model, then by auxiliaries,
    then by id. Deterministic, and stable under taking subsets (see above)."""
    return sorted(cases, key=_key)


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
