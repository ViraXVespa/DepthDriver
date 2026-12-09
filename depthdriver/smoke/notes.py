"""Smoke notes: a person's comments and flags on smoke results.

The ledger is machine proof — what ran, when, and what the checkers said.
This is the human record beside it: a comment a person left on a result
they eyeballed, and a flag — "this needs a look" — for the results the
checkers passed but a person can see are wrong. The audit's rule (single
source of truth, Finding 3) is that the two never share a store: the
ledger stays machine-generated, and human judgment lives under its own
words in its own file. status.json and the feedback folder are both
game-scoped stores; smoke results are this machine's, so their notes live
beside the ledger instead — smoke-notes.json next to smoke.json, in the
ledger's own style: one JSON document with a schema id, written
atomically, holding only real entries.

Each note snapshots the run it was made on (the ledger entry's time,
fingerprint and verdict at that moment), so a flag stays attached to the
run it judges when the case runs again — a later pass does not quietly
un-flag a result a person objected to. The note leaves only when the
person edits or removes it.

A note is closed out deliberately, by resolving it: whoever addressed
what it pointed at records a resolution — who, when, and a short account
of what was done (the fix, or the verdict that it is answered and why).
A resolved note stops counting as outstanding but stays on its entry as
history, resolution and all; resolving never deletes anything, and no
later run can un-resolve it, because the resolution belongs to the note,
not to the run state.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path

from . import ledger as ledger_mod

SCHEMA = "dd.smoke-notes/1"
MAX_TEXT = 2000


def notes_path(env: dict | None = None) -> Path:
    """Beside the ledger, wherever the ledger lives on this machine."""
    return ledger_mod.ledger_path(env).parent / "smoke-notes.json"


def load(path: Path | None = None) -> dict:
    path = path or notes_path()
    if not path.is_file():
        return {"schema": SCHEMA, "cases": {}}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("cases"), dict):
        raise ValueError(f"{path.name}: not a smoke notes file (schema {SCHEMA})")
    doc.setdefault("schema", SCHEMA)
    return doc


def save(doc: dict, path: Path | None = None) -> dict:
    path = path or notes_path()
    doc = {"schema": SCHEMA,
           "cases": {k: v for k, v in sorted(doc.get("cases", {}).items()) if v}}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return doc


def for_case(doc: dict, case_id: str) -> list[dict]:
    return list((doc.get("cases") or {}).get(case_id) or [])


def is_resolved(note: dict) -> bool:
    """A note is resolved once it carries a resolution (see resolve())."""
    return isinstance(note.get("resolution"), dict)


def is_outstanding(note: dict) -> bool:
    """A flagged note nobody has addressed yet — the ones still asking
    for a look. Resolving a note takes it out of this count for good."""
    return bool(note.get("flagged")) and not is_resolved(note)


def flagged_count(doc: dict) -> int:
    """How many flagged notes are still outstanding, across every case —
    the count every surface shows as "flagged for a look". A resolved
    flag is history, not a look still owed."""
    return sum(1 for notes in (doc.get("cases") or {}).values()
               for n in notes if is_outstanding(n))


def resolved_count(doc: dict) -> int:
    """How many notes have been resolved, across every case."""
    return sum(1 for notes in (doc.get("cases") or {}).values()
               for n in notes if is_resolved(n))


def run_snapshot(entry: dict | None) -> dict | None:
    """The run a note is about, in the ledger entry's own facts."""
    if not entry:
        return None
    return {"at": entry.get("at"), "fingerprint": entry.get("fingerprint"),
            "verdict": entry.get("verdict")}


def _clean_text(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise ValueError("write the comment first")
    if len(text) > MAX_TEXT:
        raise ValueError(f"comments are at most {MAX_TEXT} characters")
    return text


def add(doc: dict, case_id: str, text: str, *, flagged: bool = False,
        by: str | None = None, entry: dict | None = None) -> dict:
    """Append one note to a case and return it. `entry` is the case's
    current ledger entry, snapshotted onto the note.

    A flag is an act, not a comment (design §7.11): a flagged note may
    carry no words yet — the flag itself is the message, and words are
    added after through edit(). A comment still needs its words: an
    unflagged note with empty text is refused by _clean_text."""
    cleaned = "" if (flagged and not (text or "").strip()) else _clean_text(text)
    note = {"id": secrets.token_hex(4), "at": ledger_mod.now_iso(),
            "by": by or None, "text": cleaned, "flagged": bool(flagged),
            "run": run_snapshot(entry)}
    doc.setdefault("cases", {}).setdefault(case_id, []).append(note)
    return note


def _find(doc: dict, case_id: str, note_id: str) -> dict:
    for note in for_case(doc, case_id):
        if note.get("id") == note_id:
            return note
    raise ValueError("no such note on this case")


def edit(doc: dict, case_id: str, note_id: str, *, text: str | None = None,
         flagged: bool | None = None) -> dict:
    """Change a note's words and/or its flag. The run it was made on and
    when it was written never change; an edit is stamped as an edit."""
    note = _find(doc, case_id, note_id)
    if text is not None:
        # Empty words are allowed only while the note stays flagged —
        # a wordless flag is a flag, not a comment (see add()). Clearing
        # the words and the flag together would leave a note that says
        # nothing and means nothing, so that still goes through
        # _clean_text and is refused.
        stays_flagged = note.get("flagged") if flagged is None else bool(flagged)
        note["text"] = "" if (stays_flagged and not text.strip()) else _clean_text(text)
    if flagged is not None:
        note["flagged"] = bool(flagged)
    note["edited_at"] = ledger_mod.now_iso()
    return note


def _clean_resolution(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise ValueError("say what was done about it first — a note is only "
                         "marked done with an account of what addressed it")
    if len(text) > MAX_TEXT:
        raise ValueError(f"a resolution is at most {MAX_TEXT} characters")
    return text


def resolve(doc: dict, case_id: str, note_id: str, *, resolution: str,
            by: str | None = None) -> dict:
    """Mark a note done: someone addressed what it pointed at. The
    resolution — who, when, and what was done — is required and rides on
    the note from then on; the note itself, its flag and the run it was
    made on all stay, as history. Resolving an already-resolved note
    corrects its resolution rather than refusing: the note stays done."""
    note = _find(doc, case_id, note_id)
    note["resolution"] = {"at": ledger_mod.now_iso(), "by": by or None,
                          "text": _clean_resolution(resolution)}
    return note


def remove(doc: dict, case_id: str, note_id: str) -> None:
    notes = for_case(doc, case_id)
    kept = [n for n in notes if n.get("id") != note_id]
    if len(kept) == len(notes):
        raise ValueError("no such note on this case")
    doc.setdefault("cases", {})[case_id] = kept
