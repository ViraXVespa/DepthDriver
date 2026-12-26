"""The References door's Families editor: the project's own family declarations.

Issue #770 (refs slice 6): reference families are two-tier data — the
shipped catalog plus the project's own `depthdriver/ref-families.yaml`,
which replaces a shipped family whole or adds its own. The declarations
themselves are data-layer facts (`depthdriver.data.refs`); this module is
only the studio's reading and writing of them. The editor saves one whole
family at a time through the same verb the CLI and the MCP tools use, so
what one surface writes every other reads. The shipped catalog is never
written — a shipped family can be replaced for this game, not edited.
"""

from __future__ import annotations

from depthdriver.data import (facet_ref_note, families_with_origin,
                              lift_facet_refs, remove_family, set_family)


def families_payload(backend) -> dict:
    """The Families block of the References door: every family in force
    with its origin, plus the project's types for the editor's picker."""
    game = backend.game
    return {
        "families": families_with_origin(game),
        "types": [{"id": type_id, "label": (spec.get("label") or type_id)}
                  for type_id, spec in sorted(game.types.items())],
    }


def save_family(backend, body: dict) -> dict:
    """Declare one family from the editor, whole. The data layer checks
    and normalises it and refuses in plain words (an ApiError carries the
    words to the page); the answer is the families payload, refreshed."""
    from depthdriver.studio.backend import ApiError

    try:
        saved = set_family(backend.game, body.get("family"))
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    out = families_payload(backend)
    out["saved"] = saved
    return out


def remove_family_decl(backend, body: dict) -> dict:
    """Take one family out of the project's own file. The answer is the
    families payload, refreshed, with the removal's outcome."""
    from depthdriver.studio.backend import ApiError

    try:
        removed = remove_family(backend.game, str(body.get("family") or ""))
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    out = families_payload(backend)
    out["removed"] = removed
    return out


def facet_note(backend, doc: dict) -> dict | None:
    """The subject's hand-written references note, when it carries one —
    the door's cue to offer the lift."""
    try:
        return facet_ref_note(backend.store, doc["type"], doc["id"])
    except ValueError:
        return None


def lift_facet(backend, subject_id: str, body: dict) -> dict:
    """Lift the subject's hand-written references note into its pool.
    The answer is the lift's own report — what was lifted, what was
    already there, what was skipped and why — so the page can say exactly
    what happened; the door itself re-reads on refresh."""
    from depthdriver.studio.backend import ApiError

    doc = backend._load(subject_id)
    try:
        report = lift_facet_refs(backend.store, doc["type"], doc["id"],
                                 by=body.get("by"))
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return {"report": report}
