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

Beside the notes, this store carries the review queue's own human
records (issue #561): a **review** — a person has given a case's current
run their eyes, so it leaves the needs-eyes queue for the Reviewed
pool — and a **skip** — a person sent a case to the back of that queue
without judging it. Both snapshot the run they were made on, exactly
like a note: a later run is a new result, and neither record speaks for
it. A review settles the queue question, so recording one clears any
skip the case was carrying.

And the queue's third record (issue #622): a **known issue** — the
GitHub issues a person attached to a case's current run, and, once at
least one is attached, the option to park the case as a known issue:
out of the active queue while its fix is tracked by the attached
issue(s), instead of asking for fresh eyes on a result whose problem
is already understood and filed. The record snapshots its run like
the others, so a later run queues afresh; detaching the last issue
removes the record whole, park and all, and un-parking returns the
case to the queue with its issues still attached.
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
        return {"schema": SCHEMA, "cases": {}, "reviews": {}, "skips": {}, "known": {}}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("cases"), dict):
        raise ValueError(f"{path.name}: not a smoke notes file (schema {SCHEMA})")
    doc.setdefault("schema", SCHEMA)
    for key in ("reviews", "skips", "known"):
        if not isinstance(doc.get(key), dict):
            doc[key] = {}
    return doc


def save(doc: dict, path: Path | None = None) -> dict:
    path = path or notes_path()
    out = {"schema": SCHEMA,
           "cases": {k: v for k, v in sorted(doc.get("cases", {}).items()) if v}}
    for key in ("reviews", "skips", "known"):
        rows = {k: v for k, v in sorted((doc.get(key) or {}).items()) if v}
        if rows:
            out[key] = rows
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return out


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


# ---- the review queue's records: reviews and skips ------------------------
# A review and a skip are per-case records about one run, in the same
# shape: when, by whom, and the run snapshot they were made on. A record
# speaks only about the run it snapshots — the match rule is the one the
# notes' run lines use: a record made before the case had run (a flag
# can be left on a case with no run, and reviewed the same way) matches
# only while the case still has no run; after that, the recorded run's
# time and fingerprint must be the current entry's.

def _speaks_about(record: dict | None, entry: dict | None) -> bool:
    if not record:
        return False
    run = record.get("run")
    if run is None:
        return entry is None
    if entry is None:
        return False
    return run.get("at") == entry.get("at") and run.get("fingerprint") == entry.get("fingerprint")


def record_review(doc: dict, case_id: str, *, by: str | None = None,
                  entry: dict | None = None) -> dict:
    """Record that a person has given this case's current run their
    eyes: it leaves the needs-eyes queue for the Reviewed pool. The
    review is about the run showing now (snapshotted like a note), and
    it settles the case's queue position, so any skip it was carrying
    is cleared."""
    record = {"at": ledger_mod.now_iso(), "by": by or None,
              "run": run_snapshot(entry)}
    doc.setdefault("reviews", {})[case_id] = record
    (doc.get("skips") or {}).pop(case_id, None)
    return record


def record_skip(doc: dict, case_id: str, *, by: str | None = None,
                entry: dict | None = None) -> dict:
    """Send this case to the back of the review queue without judging
    it: no verdict is recorded, only the queue position — the stamp is
    what orders the skipped cases among themselves (the last skipped
    sits last). Skipping a case that was already reviewed for this run
    is refused: it has left the queue, and there is nothing to send
    back."""
    if review_of(doc, case_id, entry) is not None:
        raise ValueError("this case has been reviewed — it is no longer in the queue")
    record = {"at": ledger_mod.now_iso(), "by": by or None,
              "run": run_snapshot(entry)}
    doc.setdefault("skips", {})[case_id] = record
    return record


def review_of(doc: dict, case_id: str, entry: dict | None) -> dict | None:
    """The review recorded for this case's current run, if one was —
    a review of an earlier run is history, not a verdict on this one."""
    record = (doc.get("reviews") or {}).get(case_id)
    return record if _speaks_about(record, entry) else None


def skip_of(doc: dict, case_id: str, entry: dict | None) -> dict | None:
    """The skip recorded for this case's current run, if one was."""
    record = (doc.get("skips") or {}).get(case_id)
    return record if _speaks_about(record, entry) else None


# ---- known issues: attached GitHub issues and the parked state ------------
# A case's known-issue record holds the GitHub issues attached to its
# current run — each with its number, its title where one is known,
# and who attached it when — and the park: the stamp that takes the
# case out of the active review queue while the attached issue(s)
# track its fix. The record speaks only about the run it snapshots,
# like a review or a skip: a later run is a new result, and it queues
# for eyes afresh, unparked, whatever was attached to the old one.

def _clean_issue_number(number: object) -> int:
    if isinstance(number, bool):
        raise ValueError("give the issue's number")
    try:
        value = int(str(number).strip().lstrip("#"))
    except (TypeError, ValueError):
        raise ValueError("give the issue's number") from None
    if value <= 0 or str(number).strip().lstrip("#") != str(value):
        raise ValueError("give the issue's number")
    return value


def attach_issue(doc: dict, case_id: str, number: object, *, title: str | None = None,
                 by: str | None = None, entry: dict | None = None) -> dict:
    """Attach a GitHub issue to this case's current run and return the
    case's known-issue record. Attaching starts a fresh record when
    the case carries none for this run (one left from an earlier run
    is history and is replaced, as a review replaces). Attaching an
    issue that is already attached only fills in its title, where a
    new one is given — the first attach's stamp stands."""
    number = _clean_issue_number(number)
    title = (title or "").strip() or None
    if title is not None and len(title) > MAX_TEXT:
        raise ValueError(f"an issue title is at most {MAX_TEXT} characters")
    record = (doc.get("known") or {}).get(case_id)
    if record is None or not _speaks_about(record, entry):
        record = {"run": run_snapshot(entry), "issues": [], "parked": None}
        doc.setdefault("known", {})[case_id] = record
    for issue in record["issues"]:
        if issue.get("number") == number:
            if title:
                issue["title"] = title
            return record
    record["issues"].append({"number": number, "title": title,
                             "at": ledger_mod.now_iso(), "by": by or None})
    return record


def detach_issue(doc: dict, case_id: str, number: object) -> dict | None:
    """Detach one issue from a case and return the record that stands
    after — or None when the detached issue was the last one: the
    record goes with it, park and all, and the case is simply a queue
    case again (issue #622: detaching the last issue returns the item
    to the active queue)."""
    number = _clean_issue_number(number)
    record = (doc.get("known") or {}).get(case_id)
    if record is None:
        raise ValueError("no issues are attached to this case")
    kept = [i for i in record["issues"] if i.get("number") != number]
    if len(kept) == len(record["issues"]):
        raise ValueError(f"issue #{number} is not attached to this case")
    if kept:
        record["issues"] = kept
        return record
    del doc["known"][case_id]
    return None


def park_known(doc: dict, case_id: str, *, by: str | None = None,
               entry: dict | None = None) -> dict:
    """Park this case as a known issue: out of the active review queue
    while the attached issue(s) track its fix. Parking takes an
    attached issue — a case is only a *known* issue with the issue
    that knows it — and, like a skip, it is refused on a case that has
    been reviewed for this run: that one has left the queue already."""
    record = known_of(doc, case_id, entry)
    if record is None or not record.get("issues"):
        raise ValueError("attach an issue first — a case is parked as a known "
                         "issue only with the issue that tracks its fix")
    if review_of(doc, case_id, entry) is not None:
        raise ValueError("this case has been reviewed — it is no longer in the queue")
    record["parked"] = {"at": ledger_mod.now_iso(), "by": by or None}
    return record


def unpark_known(doc: dict, case_id: str, entry: dict | None = None) -> dict:
    """Return a parked case to the active review queue. The attached
    issues stay attached — only the park lifts — so the case can be
    parked again, or its issues detached, from the queue."""
    record = known_of(doc, case_id, entry)
    if record is None or not record.get("parked"):
        raise ValueError("this case is not parked as a known issue")
    record["parked"] = None
    return record


def known_of(doc: dict, case_id: str, entry: dict | None) -> dict | None:
    """The known-issue record for this case's current run, if one was
    made — a record from an earlier run is history, not this run's."""
    record = (doc.get("known") or {}).get(case_id)
    return record if _speaks_about(record, entry) else None
