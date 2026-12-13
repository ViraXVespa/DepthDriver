"""The smoke family, split out of studio/backend.py (#680): the
Smoke page's payload — this machine's live smoke ledger read as
coverage, with each entry's kept outputs attached — the notes a
person leaves on smoke results (comments, flags, resolutions), the
review and skip records, the known-issue attach and park state with
its live GitHub issue states, and the kept-output file resolution
the page reads pictures and previews through.

The methods live on SmokeMixin and Backend composes it, so the
routes and the practice backend meet them exactly where they always
did (the practice backend's overrides of the ledger and notes
documents land on the same names). ApiError is imported inside the
methods that raise it, the way studio/hardware.py does it: backend
imports this module at its top level, so a module-level import back
would be a cycle. The family's other names come from their true
homes — the host's `who`, the package's shared paths — and the
smoke packages it reads are imported inside the methods, as they
were. The kept-picture brightness helper travels with the move:
its only caller is this family's artifact builder.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from depthdriver import shared
from depthdriver.config.host import who


class SmokeMixin:
    """The smoke surface of the studio backend, held as
    a mixin so backend.py stays the one façade (Backend,
    ApiError, NotWired) while this surface's methods live
    in their own module, unchanged."""

    # ---- smoke ------------------------------------------------------------------
    def _smoke_doc(self) -> dict:
        """The smoke ledger document. One source for every surface that reads
        it (the Smoke page, the Build page's setup annotations)."""
        from depthdriver.smoke import ledger as smoke_ledger

        return smoke_ledger.load()

    # ---- smoke notes: a person's comments and flags on smoke results ---------
    def _smoke_notes_doc(self) -> dict:
        """The smoke notes document: comments and flags a person left on
        smoke results. A store of its own beside the ledger — the ledger is
        machine proof and stays machine-written; this is human judgment in
        its own words (see depthdriver/smoke/notes.py)."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError

        try:
            return smoke_notes.load()
        except ValueError as exc:
            raise ApiError(500, f"The smoke notes file is damaged: {exc}") from None

    def _save_smoke_notes_doc(self, doc: dict) -> dict:
        from depthdriver.smoke import notes as smoke_notes

        return smoke_notes.save(doc)

    # ---- smoke case definitions: derived once, re-derived on change -------
    # Deriving the smoke cases is the expensive part of every smoke
    # read — it re-reads the declarations, re-renders the fixture
    # drawings and re-hashes every workflow file — and a derivation
    # only changes when the files that define the cases change: the
    # declarations file (catalog/smoke.yaml) and the workflow files
    # under shared/workflows. The derivation is therefore cached on
    # the backend against a signature of those files (name, size and
    # mtime of each); an edit, an addition or a removal changes the
    # signature and the next read re-derives. The ledger and the
    # notes are NOT cached — other processes write them (the watcher,
    # the CLI) and they are re-read on every payload, so the numbers
    # a page shows stay live-true (issue #647).
    def _smoke_case_signature(self) -> tuple:
        from depthdriver.smoke import cases as smoke_cases

        def stamp(path: Path) -> tuple:
            try:
                st = path.stat()
            except OSError:
                return (str(path), 0, 0)
            return (str(path), st.st_size, st.st_mtime_ns)

        files = [stamp(smoke_cases.DECL_FILE)]
        wf_dir = shared("workflows")
        if wf_dir.is_dir():
            files += [stamp(p) for p in sorted(wf_dir.rglob("*")) if p.is_file()]
        return tuple(files)

    def _smoke_cases(self) -> list:
        from depthdriver.smoke import cases as smoke_cases

        signature = self._smoke_case_signature()
        cached = self._smoke_cases_cache
        if cached is not None and cached[0] == signature:
            return cached[1]
        derived = smoke_cases.derive_cases()
        self._smoke_cases_cache = (signature, derived)
        return derived

    def _smoke_case(self, case_id: str) -> None:
        from depthdriver.studio.backend import ApiError
        if not any(c.id == case_id for c in self._smoke_cases()):
            raise ApiError(404, f"no smoke case called {case_id}")

    def _smoke_note(self, doc: dict, case_id: str, note_id: str) -> dict:
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError

        note = next((n for n in smoke_notes.for_case(doc, case_id)
                     if n.get("id") == note_id), None)
        if note is None:
            raise ApiError(404, "no such note on this case")
        return note

    def smoke_note_add(self, case_id: str, body: dict) -> dict:
        """Leave a comment on one case's current result, optionally flagged
        ("this needs a look"). The note snapshots the run it was made on,
        so it stays about that run when the case runs again."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        try:
            note = smoke_notes.add(doc, case_id, str(body.get("text") or ""),
                                   flagged=bool(body.get("flagged")),
                                   by=str(body.get("by") or who() or "") or None,
                                   entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id)}

    def smoke_note_edit(self, case_id: str, note_id: str, body: dict) -> dict:
        """Change a note's words or lift/set its flag. What run it was made
        on, and when, never change."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        self._smoke_note(doc, case_id, note_id)
        try:
            note = smoke_notes.edit(doc, case_id, note_id,
                                    text=(str(body["text"]) if body.get("text") is not None else None),
                                    flagged=(bool(body["flagged"]) if body.get("flagged") is not None else None))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id)}

    def smoke_note_resolve(self, case_id: str, note_id: str, body: dict) -> dict:
        """Mark a note done: what it pointed at has been addressed. The
        resolution — what was done — is required, and rides on the note
        as history from then on; the note itself is never removed."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        self._smoke_note(doc, case_id, note_id)
        try:
            note = smoke_notes.resolve(doc, case_id, note_id,
                                       resolution=str(body.get("resolution") or ""),
                                       by=str(body.get("by") or who() or "") or None)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id)}

    def smoke_note_delete(self, case_id: str, note_id: str) -> dict:
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        self._smoke_note(doc, case_id, note_id)
        smoke_notes.remove(doc, case_id, note_id)
        self._save_smoke_notes_doc(doc)
        return {"notes": smoke_notes.for_case(doc, case_id)}

    def smoke_review(self, case_id: str, body: dict) -> dict:
        """Mark a case reviewed: a person has given its current run
        their eyes, so it leaves the needs-eyes queue for the Reviewed
        pool (issue #561). The record snapshots the run showing now —
        a later run queues for eyes afresh — and it lives in the notes
        store, beside the flags it sits alongside: human judgment in
        its own store, never in the ledger."""
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        record = smoke_notes.record_review(
            doc, case_id, by=str(body.get("by") or who() or "") or None, entry=entry)
        self._save_smoke_notes_doc(doc)
        return {"review": record}

    def smoke_skip(self, case_id: str, body: dict) -> dict:
        """Send a case to the back of the review queue without judging
        it (issue #561): the skip stamps the queue position and records
        no verdict — the case stays in Needs your eyes, last in line,
        until it is reviewed or runs again."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        try:
            record = smoke_notes.record_skip(
                doc, case_id, by=str(body.get("by") or who() or "") or None, entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"skip": record}
