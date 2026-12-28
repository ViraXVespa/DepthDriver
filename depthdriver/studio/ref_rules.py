"""The References door's Situations: the subject's selection rules, in words.

Issue #767 (design §7, Job 6): the rules themselves are data-layer facts
(`depthdriver.data.refs` — a subject's `refs.ref_rules`, its type's
`ref_rules`); this module is only the studio's reading of them. The door
shows every Situation as the sentence `rule_words` writes for it and the
pictures it would feed from the pool right now, and the editor's preview
answers the same two things for a rule that is still being written — so
a rule's effect reads in words *before* it is saved, never after.
"""

from __future__ import annotations

from depthdriver import video_ingest
from depthdriver import shipcatalog as catalog
from depthdriver.data import (rule_feed, rule_words, set_ref_rules,
                              subject_ref_rules, subject_signatures,
                              type_ref_rules, use_words, validate_rule)
from depthdriver.style.compose import PICTURE_KINDS


def _shown(backend, doc: dict, rule: dict) -> dict:
    """One Situation as the door shows it: the rule, its sentence, and the
    pictures it would feed from this subject's pool right now."""
    feed = rule_feed(backend.store, doc["type"], doc["id"], rule,
                     extract_frames=video_ingest.extract_frames,
                     format_time=video_ingest.format_time)
    return {"rule": rule,
            "words": rule_words(backend.game, doc["type"], rule,
                                subject_signatures(doc)),
            "fed": [entry["name"] for entry in feed["fed"]],
            "empty": feed["empty"], "missing": feed["missing"]}


def rules_payload(backend, doc: dict) -> dict:
    """The Situations block of the References door: the subject's own rules
    and its type's (read-only here — a type's rules are the type's, edited
    in its declaration), plus the choices the editor offers: the type's
    steps, the kinds of run a picture can ride, and every workflow."""
    game = backend.game
    return {
        "subject": [_shown(backend, doc, rule)
                    for rule in subject_ref_rules(backend.store, doc["type"], doc["id"])],
        "type": [_shown(backend, doc, rule)
                 for rule in type_ref_rules(game, doc["type"])],
        "steps": [{"id": step["id"], "label": step.get("label") or step["id"]}
                  for step in game.types[doc["type"]].get("steps") or []],
        "kinds": [{"id": kind, "words": catalog.KIND_WORDS.get(kind, kind)}
                  for kind in PICTURE_KINDS],
        "workflows": [{"id": w["id"], "label": w.get("label") or w["id"]}
                      for w in catalog.workflows()],
    }


def save_rules(backend, subject_id: str, body: dict) -> dict:
    """Replace the subject's Situations with the editor's list, whole.

    The data layer validates every rule and refuses a repeat in plain
    words (an ApiError carries the words to the page); the answer is the
    subject's page, refreshed, so the door re-reads what was saved.
    """
    from depthdriver.studio.backend import ApiError

    doc = backend._load(subject_id)
    try:
        set_ref_rules(backend.store, doc["type"], doc["id"], body.get("rules"))
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return backend.show(subject_id)


def preview_rule(backend, subject_id: str, body: dict) -> dict:
    """Read a Situation that is still being written, in words.

    The answer is the sentence the saved rule will carry and the lines
    naming what it would feed from the subject's pool — including the
    honest lines: a named family that holds no picture yet, a picture
    whose file is not there. A draft that cannot be a rule yet answers
    {"error": words} instead, in the same plain words the save would
    refuse with, so the page can show them while she writes.
    """
    doc = backend._load(subject_id)
    try:
        rule = validate_rule(backend.game, doc["type"], body.get("rule"),
                             subject_signatures(doc))
    except ValueError as exc:
        return {"error": str(exc)}
    shown = _shown(backend, doc, rule)
    lines = []
    if shown["fed"]:
        lines.append("Would feed: " + ", ".join(shown["fed"]) + ".")
    else:
        lines.append("Would feed nothing yet — the families it names hold no pictures.")
    for name in shown["empty"]:
        lines.append(f"{use_words(backend.game, doc['type'], name)} holds no picture yet.")
    for path in shown["missing"]:
        lines.append(f"{path.rsplit('/', 1)[-1]} names a file that is not there, "
                     f"so it would be skipped.")
    return {"words": shown["words"], "lines": lines}
