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
would be a cycle. The host's `who` travels the same deferred route
in the methods that attribute a note or a record: the façade's
namespace is where callers and tests patch it, so attribution reads
it there, not from a private import of its home. The family's other
names come from their true homes — the package's shared paths — and
the smoke packages it reads are imported inside the methods, as
they were. The kept-picture brightness helper travels with the
move: its only caller is this family's artifact builder.

The derivation the payload is computed from carries a freshness
clock (issue #1978): the cases are derived with the code of the
checkout they are stamped with — this process's own code while the
checkout stands where the process loaded it, and a fresh derivation
read from the checkout as it now stands (smoke/freshderive.py) once
the checkout has moved past it — so the page's figures are
current-code figures without a redeploy, and the payload names the
code they were computed with.

The clock carries a second hand (issue #2322): the ledger's terms
are the watch's, not the serving process's. The watcher and the
studio keep separate checkouts on a machine — the watch advances
its own, the studio's moves only when a hand deploys it — so a
serving derivation, however fresh against its own tree, judges the
watch's entries against fingerprints the watch never recorded
under, and every re-earned case reads stale forever. While a live
watch stands, the derivation is therefore the watch's code's: read
fresh from the checkout the watch's lock records beside its code
stamp, stamped with that code, and the payload names the serving
process's own code standing behind the watch's beside it. A fresh
read of the watch's code that cannot be made leaves the serving
code's figures standing, with the lag named against the watch's
code instead — the figures are never silently the wrong code's.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from depthdriver import shared


_BRIGHTNESS_MEAN_CACHE: dict[tuple[str, int, int], float] = {}

_UNSET = object()  # the loaded stamp's "not captured yet" marker

# How long a failed fresh derivation stands before the next smoke
# read retries it: a checkout caught mid-move is the common failure,
# and the move settles in seconds; a page that retried on every
# build would pay the derivation's cost on every beat until then.
_FRESH_RETRY_SECONDS = 60.0

# What the payload's watcher.code reads when the live watch's lock
# carries no code stamp (issue #2218): the absence, named in the
# payload itself — never a fallback, last-known, or neighbouring
# stamp standing in for the watch's code. One missing field once
# met two surfaces willing to invent answers for it (a stale scrub
# tip served as a live watch's code; a null that read as a
# malformed payload), and a heartbeat escalated the invention as
# the watch judging under old rules.
WATCHER_CODE_UNRECORDED = "code unrecorded"


def loaded_stamp() -> str | None:
    """The checkout stamp of the code this process loaded, through
    the smoke watch's probe (#833) — captured by the Backend when
    it is built, the moment the serving process's code is fixed
    (the substrate's rule, studio/substrate.py). None when the
    code did not come from a readable checkout: honest ignorance,
    the probe's rule."""
    from depthdriver.smoke.watch import checkout_head

    return checkout_head()


def _kept_picture_brightness_mean(path: Path) -> float | None:
    """A kept smoke picture's measured mean brightness (issue #1055), or
    None when the file does not decode — a corrupt kept file is a note
    on the page, never a failed payload. Cached on the file's own stamp
    (path, mtime, size): a kept slot is replaced wholesale when a new
    run lands, so a changed picture is a changed key and a stale number
    is never served for its successor."""
    try:
        stamp = path.stat()
    except OSError:
        return None
    key = (str(path), stamp.st_mtime_ns, stamp.st_size)
    if key in _BRIGHTNESS_MEAN_CACHE:
        return _BRIGHTNESS_MEAN_CACHE[key]
    from depthdriver.smoke.verdicts import picture_stats

    try:
        mean = float(picture_stats(path)["brightness_mean"])
    except (OSError, ValueError, KeyError):
        return None
    _BRIGHTNESS_MEAN_CACHE[key] = mean
    return mean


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
    #
    # The cache's other key is the checkout's head, and it is the
    # derivation's freshness clock (issue #1978). A derivation is a
    # fact about code as much as about files: the judge identities
    # it computes come from the code that runs it, and this process's
    # code was fixed when it loaded. While the checkout stands at
    # the head this process loaded (its loaded stamp, captured when
    # the backend was built), an in-process derivation IS a
    # current-code derivation. Once the checkout moves past it — a
    # deploy fast-forwards the tree under the serving process — the
    # in-process derivation would keep the superseded judges'
    # identities, and verdicts those judges gave would go on reading
    # as current passes in every figure built on it. So a moved head
    # re-derives fresh: the cases are read from the checkout as it
    # now stands, in a fresh process running its code (see
    # smoke/freshderive.py), and the figures become current-code
    # figures on the next read — no redeploy, no restart. The
    # derivation records the code it was computed with (its stamp);
    # the payload names that code, and when the fresh read cannot
    # be made the payload carries the lag instead — the process's
    # older code named beside the checkout it lags — so a surface
    # computing with old code says so on its face.
    #
    # The clock's second hand is the watch's code (issue #2322):
    # the ledger is the watch's record, made under the watch's
    # code, and the watch and the studio keep separate checkouts —
    # the watch advances its own on its own clock while the
    # studio's tree moves only when a hand deploys it. A derivation
    # keyed to the serving tree alone therefore judges the watch's
    # entries against fingerprints the watch never recorded under:
    # every case whose fingerprint inputs moved between the two
    # trees reads stale in the payload forever, however often the
    # watch re-earns it. So while a live watch stands, its recorded
    # code is the derivation's target: the cases are read fresh
    # from the checkout its lock records beside the stamp, and the
    # cache keys on that code and that tree's signature too. A
    # watch whose code is this process's own needs no fresh read —
    # the in-process derivation IS its code's. A fresh read that
    # cannot be made leaves the serving code's figures standing,
    # with the lag named against the watch's code.
    def _smoke_case_signature(self, root: Path | None = None) -> tuple:
        """The signature of the files that define the cases, in the
        tree a derivation reads: this process's own tree (root
        None), or the watch's checkout when the derivation is the
        watch's code's (issue #2322) — the same two sources
        (the declarations file, the workflow files), resolved
        inside the named tree the way the derivation itself
        resolves them there."""
        from depthdriver.smoke import cases as smoke_cases

        def stamp(path: Path) -> tuple:
            try:
                st = path.stat()
            except OSError:
                return (str(path), 0, 0)
            return (str(path), st.st_size, st.st_mtime_ns)

        if root is None:
            decl = smoke_cases.DECL_FILE
            wf_dir = shared("workflows")
        else:
            decl = root / "depthdriver" / "catalog" / "smoke.yaml"
            repo_wf = root / "workflows"
            wf_dir = repo_wf if (root / "dd.py").is_file() and repo_wf.is_dir() \
                else root / "depthdriver" / "workflows"
        files = [stamp(decl)]
        if wf_dir.is_dir():
            files += [stamp(p) for p in sorted(wf_dir.rglob("*")) if p.is_file()]
        return tuple(files)

    def _smoke_watch_record(self) -> dict | None:
        """The live watch's own record (the lock beside the ledger,
        through watch.status()), or None when no watch is running —
        the freshness clock's second hand reads the watch's code
        and checkout from it (issue #2322). The tests write lock
        files to move this hand, the way they write the ledger.
        Practice mode has no watch to report, the same rule as
        _watcher_state."""
        if self.simulated:
            return None
        from depthdriver.smoke import watch as smoke_watch

        return smoke_watch.status()

    def _smoke_checkout_head(self) -> str | None:
        """The checkout's head as it stands now, through the watch's
        probe — the freshness clock's moving hand. The tests patch
        this seam to move a checkout under a standing backend."""
        from depthdriver.smoke import watch as smoke_watch

        return smoke_watch.checkout_head()

    def _smoke_process_stamp(self) -> str | None:
        """The checkout stamp of the code this process loaded,
        captured when the backend was built (see loaded_stamp). A
        backend built without the capture — a test's partial double —
        captures lazily here; a serving backend never takes that
        path, its stamp is its build moment's."""
        stamp = getattr(self, "_smoke_loaded_stamp", _UNSET)
        if stamp is _UNSET:
            stamp = loaded_stamp()
            self._smoke_loaded_stamp = stamp
        return stamp

    def _derive_smoke_cases(self, head: str | None,
                            watch: dict | None = None) -> list:
        """Derive the cases for one payload generation, setting the
        derivation stamp (the code the cases were computed with)
        and the lag (named when that code lags the code it should
        be) as side state the payload reads. `head` is the serving
        checkout's head as it stands now; `watch` is the live
        watch's record (see _smoke_watch_record), or None when no
        watch is running. The routes, the watch's hand first
        (issue #2322):

        - a live watch whose recorded code is this process's own:
          derive in-process — that derivation IS the watch's
          code's, and its stamp is the watch's;
        - a live watch on other code: derive fresh from the
          checkout its record names beside the stamp — or from
          this checkout when its head stands at the watch's code,
          the one case where the serving tree IS the watch's code —
          and the stamp is the watch's code;
        - that fresh read fails, or the record names no checkout
          and this tree does not stand at the watch's code: derive
          in-process and record the lag against the watch's code —
          the figures are the serving code's, and the payload will
          say so beside the code they lag;
        - no live watch, or a watch that recorded no code: the
          clock's standing routes (issue #1978) — in-process while
          the checkout stands where this process loaded, fresh
          from the moved checkout, the lag named against its head
          when that read fails."""
        from depthdriver import REPO_DIR
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import freshderive

        if self.simulated:
            # Practice claims no checkout stamp (#833): its figures
            # are computed in-process and stamped as unreadable.
            self._smoke_derivation_stamp = None
            self._smoke_derivation_lag = None
            return smoke_cases.derive_cases()
        process = self._smoke_process_stamp()
        watch_code = (watch or {}).get("code")
        if not isinstance(watch_code, str) or not watch_code:
            watch_code = None
        if watch_code is not None:
            if watch_code == process:
                self._smoke_derivation_stamp = watch_code
                self._smoke_derivation_lag = None
                return smoke_cases.derive_cases()
            recorded = (watch or {}).get("checkout")
            root = Path(recorded) if isinstance(recorded, str) and recorded \
                else REPO_DIR if head == watch_code else None
            if root is not None:
                try:
                    derived = freshderive.derive_fresh(root)
                except freshderive.FreshDerivationError:
                    pass  # the lag route below names the failure
                else:
                    self._smoke_derivation_stamp = watch_code
                    self._smoke_derivation_lag = None
                    return derived
            self._smoke_derivation_stamp = process
            self._smoke_derivation_lag = {"computed_with": process,
                                          "watcher_code": watch_code}
            self._smoke_fresh_failed_at = time.monotonic()
            return smoke_cases.derive_cases()
        if head is None or head == process:
            self._smoke_derivation_stamp = head
            self._smoke_derivation_lag = None
            return smoke_cases.derive_cases()
        try:
            derived = freshderive.derive_fresh(REPO_DIR)
        except freshderive.FreshDerivationError:
            self._smoke_derivation_stamp = process
            self._smoke_derivation_lag = {"computed_with": process,
                                          "checkout": head}
            self._smoke_fresh_failed_at = time.monotonic()
            return smoke_cases.derive_cases()
        self._smoke_derivation_stamp = head
        self._smoke_derivation_lag = None
        return derived

    def _smoke_cases(self) -> list:
        watch = None if self.simulated else self._smoke_watch_record()
        watch_code = (watch or {}).get("code")
        if not isinstance(watch_code, str) or not watch_code:
            watch_code = None
        recorded = (watch or {}).get("checkout")
        watch_root = Path(recorded) if isinstance(recorded, str) and recorded \
            else None
        # The signature is taken in the tree the derivation will
        # read: the watch's tree when the derivation is the watch's
        # code's and must be read fresh from it, the serving tree
        # otherwise (the in-process routes read this tree's files,
        # and the moved-checkout route reads this tree as it
        # stands).
        watch_tree = watch_root if (watch_code is not None
                                    and watch_root is not None
                                    and watch_code != self._smoke_process_stamp()) \
            else None
        signature = self._smoke_case_signature(watch_tree)
        head = None if self.simulated else self._smoke_checkout_head()
        watch_key = (watch_code, str(watch_tree) if watch_tree else None)
        cached = self._smoke_cases_cache
        if cached is not None and cached[0] == signature and cached[1] == head \
                and cached[2] == watch_key:
            # A cached lag is a failed fresh read standing in for
            # the derivation; it earns a retry once its window
            # passes, so a checkout caught mid-move is re-read
            # rather than lagging until it moves again.
            if self._smoke_derivation_lag is None or (
                    time.monotonic() - self._smoke_fresh_failed_at
                    < _FRESH_RETRY_SECONDS):
                return cached[3]
        derived = self._derive_smoke_cases(head, watch)
        self._smoke_cases_cache = (signature, head, watch_key, derived)
        return derived

    def _smoke_code_behind_watcher(self) -> dict | None:
        """The serving process's own code standing behind the live
        watch's code, named for the payload (issue #2322): the
        watch records the cases under its code, and a studio whose
        loaded code is older than that code is serving behind the
        record it judges — the payload says so on its face, the
        way the watch names its own staleness, whether or not the
        figures themselves could be derived with the watch's code.
        None when there is no live watch, the watch recorded no
        code, this process's code cannot be read, or the two codes
        agree — nothing stands behind anything then."""
        if self.simulated:
            return None
        watch = self._smoke_watch_record()
        code = (watch or {}).get("code")
        if not isinstance(code, str) or not code:
            return None
        process = self._smoke_process_stamp()
        if process is None or code == process:
            return None
        return {"serving": process, "watcher_code": code}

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

    def _smoke_note_accounting(self, case_id: str, notes_doc: dict) -> dict:
        """The coverage layer's person verdict and flag for one case,
        computed by the coverage layer's own functions from the store
        as it stands after a note write — the same accounting the
        payload carries on the case's row, returned with the write's
        answer so a surface patching its held row from the answer
        shows exactly what a refetch would (issue #2005: the surfaces
        read the verdict off the row, so the write's answer carries
        it; before, each surface re-derived it from the notes and the
        two could disagree)."""
        from depthdriver.smoke import coverage as smoke_coverage
        from depthdriver.smoke import notes as smoke_notes

        doc = self._smoke_doc()
        case = next((c for c in self._smoke_cases() if c.id == case_id), None)
        row = {"state": smoke_coverage.case_state(case, doc) if case else None,
               "entry": (doc.get("cases") or {}).get(case_id),
               "notes": smoke_notes.for_case(notes_doc, case_id)}
        return {"person_fail": smoke_coverage.person_fail(row),
                "person_flag": smoke_coverage.person_flag(row)}

    def smoke_note_add(self, case_id: str, body: dict) -> dict:
        """Leave a comment on one case's current result, optionally flagged
        ("this needs a look"). The note snapshots the run it was made on,
        so it stays about that run when the case runs again."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError
        from depthdriver.studio.backend import who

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
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id),
                **self._smoke_note_accounting(case_id, doc)}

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
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id),
                **self._smoke_note_accounting(case_id, doc)}

    def smoke_note_resolve(self, case_id: str, note_id: str, body: dict) -> dict:
        """Mark a note done: what it pointed at has been addressed. The
        resolution — what was done — is required, and rides on the note
        as history from then on; the note itself is never removed."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError
        from depthdriver.studio.backend import who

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
        return {"note": note, "notes": smoke_notes.for_case(doc, case_id),
                **self._smoke_note_accounting(case_id, doc)}

    def smoke_note_delete(self, case_id: str, note_id: str) -> dict:
        from depthdriver.smoke import notes as smoke_notes

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        self._smoke_note(doc, case_id, note_id)
        smoke_notes.remove(doc, case_id, note_id)
        self._save_smoke_notes_doc(doc)
        return {"notes": smoke_notes.for_case(doc, case_id),
                **self._smoke_note_accounting(case_id, doc)}

    def smoke_review(self, case_id: str, body: dict) -> dict:
        """Mark a case reviewed: a person has given its current run
        their eyes, so it leaves the needs-eyes queue for the Reviewed
        pool (issue #561). The record snapshots the run showing now —
        a later run queues for eyes afresh — and it lives in the notes
        store, beside the flags it sits alongside: human judgment in
        its own store, never in the ledger."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import who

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
        from depthdriver.studio.backend import who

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

    # ---- smoke known issues: attached GitHub issues + the parked state ------
    # A review item's problem is sometimes already understood and filed:
    # the person attaches the GitHub issue that tracks its fix and parks
    # the case as a known issue (issue #622), so the queue stops asking
    # for eyes on it. The records live in the notes store beside the
    # reviews and skips; the issue *states* are not stored — they are
    # read from GitHub where this payload is built (see _issue_lookup),
    # so a parked case whose issue has closed reads as resurfaced and
    # the page puts it back in the queue for a fresh look at the fix.

    def smoke_known_attach(self, case_id: str, body: dict) -> dict:
        """Attach a GitHub issue to a case's current run. The attach is
        by number; where the issue's state can be read (see
        _issue_lookup) and no title was given, the issue's own title is
        recorded with it, so the record names what was attached."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError
        from depthdriver.studio.backend import who

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        title = str(body.get("title") or "").strip() or None
        try:
            number = smoke_notes.clean_issue_number(body.get("number"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        if title is None:
            found = self._issue_lookup(number)
            if found:
                title = found.get("title")
        try:
            record = smoke_notes.attach_issue(
                doc, case_id, number, title=title,
                by=str(body.get("by") or who() or "") or None, entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"known": record}

    def smoke_known_detach(self, case_id: str, body: dict) -> dict:
        """Detach one issue from a case. Detaching the last one removes
        the known-issue record whole — park and all — and the case is a
        queue case again."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        try:
            record = smoke_notes.detach_issue(doc, case_id, body.get("number"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"known": record}

    def smoke_known_park(self, case_id: str, body: dict) -> dict:
        """Park a case as a known issue: out of the active review queue
        while its attached issue(s) track the fix."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError
        from depthdriver.studio.backend import who

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        try:
            record = smoke_notes.park_known(
                doc, case_id, by=str(body.get("by") or who() or "") or None, entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"known": record}

    def smoke_known_unpark(self, case_id: str, body: dict) -> dict:
        """Return a parked case to the active review queue; its issues
        stay attached."""
        from depthdriver.smoke import notes as smoke_notes
        from depthdriver.studio.backend import ApiError

        self._smoke_case(case_id)
        doc = self._smoke_notes_doc()
        entry = (self._smoke_doc().get("cases") or {}).get(case_id)
        try:
            record = smoke_notes.unpark_known(doc, case_id, entry=entry)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self._save_smoke_notes_doc(doc)
        return {"known": record}

    def _github_repo(self) -> str:
        """The GitHub repo review items attach issues from — the host
        file's [github] repo, as owner/name. Empty when unset or not in
        that shape: attaching still works by number, but no issue state
        can be read, so nothing resurfaces on its own (the limit is
        stated where the setting is documented, docs/CONFIG.md)."""
        repo = str((self.host.get("github") or {}).get("repo") or "").strip()
        parts = repo.split("/")
        if len(parts) != 2 or not all(parts) or any(c.isspace() for c in repo):
            return ""
        return repo

    def _issue_lookup(self, number: int) -> dict | None:
        """An attached issue's live state and title — {"state", "title"}
        — read from GitHub's API for the configured repo, or None when
        no state can be read: no repo configured, practice mode (which
        never touches the network), an unreachable or refusing API, or
        no such issue. None means *unknown*, and unknown never
        resurfaces a parked case: only a read that says "closed" does.
        Reads are cached on the backend — hits for ten minutes, misses
        for one — because the payload that consumes them is rebuilt on
        the page's live beat, and the set of attached issues is small."""
        repo = self._github_repo()
        if not repo or self.simulated:
            return None
        now_mono = time.monotonic()
        cached = self._issue_cache.get(number)
        if cached and now_mono - cached[0] < cached[1]:
            return cached[2]
        found = self._fetch_issue(repo, number)
        self._issue_cache[number] = (now_mono, 600.0 if found else 60.0, found)
        return found

    def _fetch_issue(self, repo: str, number: int) -> dict | None:
        """One issue read against GitHub's API. Any failure — network,
        status, shape — reads as None (unknown); this runs inside the
        Smoke payload's build, where a GitHub problem must never become
        a page problem."""
        import urllib.request
        from urllib.error import URLError

        url = f"https://api.github.com/repos/{repo}/issues/{number}"
        req = urllib.request.Request(url, headers={
            "User-Agent": "DepthDriver", "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                doc = json.loads(resp.read().decode("utf-8"))
        except (OSError, URLError, ValueError):
            return None
        if not isinstance(doc, dict) or doc.get("state") not in ("open", "closed"):
            return None
        return {"state": doc["state"],
                "title": str(doc.get("title") or "").strip() or None}

    def _known_with_states(self, record: dict) -> dict:
        """A known-issue record as the page reads it: the stored record,
        copied, with each attached issue's live state beside it (None
        where no state can be read) and the record's resurfaced flag —
        parked, with at least one attached issue read as closed, so
        the case is back in the queue for a fresh look at the fix."""
        out = {**record,
               "issues": [{**issue,
                           "state": (self._issue_lookup(issue["number"]) or {}).get("state")}
                          for issue in record.get("issues") or []]}
        out["resurfaced"] = bool(record.get("parked")) and any(
            issue["state"] == "closed" for issue in out["issues"])
        return out

    def smoke(self) -> dict:
        """The Smoke page: this machine's live smoke ledger read as coverage —
        the same record `dd smoke` writes and the MCP smoke_coverage tool
        reads — with each entry's kept outputs attached, so what a verdict
        was based on can be looked at from the page. Machine-level, not
        game-level: the rigging being checked is this PC's, whichever game
        the studio happens to have open."""
        from depthdriver.studio.backend import ApiError
        try:
            doc = self._smoke_doc()
        except ValueError as exc:
            raise ApiError(500, f"The smoke ledger is damaged: {exc}") from None
        return self._smoke_payload(doc)

    def smoke_states(self) -> dict:
        """Each workflow's smoke state, read from the ledger for surfaces
        that annotate setups (the Build page's model picker):
        {workflow id: {"state", "at", "verdict"}}. The ledger stays the only
        record of what was tested — this reads it live and stores nothing.
        A damaged ledger degrades to "never run" here rather than breaking
        every page; the Smoke page itself reports the damage."""
        from depthdriver.smoke import coverage as smoke_coverage

        try:
            doc = self._smoke_doc()
        except ValueError:
            doc = {"schema": "dd.smoke/1", "cases": {}}
        cov = smoke_coverage.coverage(doc, cases=self._smoke_cases())
        return {r["id"]: {"state": r["state"],
                          "at": (r.get("entry") or {}).get("at"),
                          "verdict": (r.get("entry") or {}).get("verdict")}
                for r in cov["workflows"]}

    def _watcher_state(self) -> dict | None:
        """The smoke watch's own record of what it is doing, read from
        its lock beside the ledger (depthdriver/smoke/watch.py's
        status()): {"started", "activity"} for a live watch — the
        activity naming the case being run or reviewed right now, or
        that the watch is waiting — and None when no watch is running.
        A live watch from before activity recording holds a lock with
        no activity; the page words that absence as it stands rather
        than guessing. Practice mode has no watch to report: the banner
        owns that fact, and the page hides the line.

        The "code" is the lock's recorded stamp of the code the watch
        is running (issue #833), carried exactly as recorded. A lock
        that carries no stamp — the watch's code record was denied
        at its startup (issue #2218), or the watch predates code
        recording — reads as the named absence, WATCHER_CODE_UNRECORDED:
        the payload never serves a fallback or last-known stamp as
        the watch's code, so a reader can trust the field — a stamp
        is the watch's own, and anything else says so."""
        if self.simulated:
            return None
        from depthdriver.smoke import watch as smoke_watch

        doc = smoke_watch.status()
        if doc is None:
            return None
        code = doc.get("code")
        return {"started": doc.get("started"), "activity": doc.get("activity"),
                "code": code if isinstance(code, str) and code
                else WATCHER_CODE_UNRECORDED}

    def _blocked_set_asides(self) -> list:
        """The live watch's blocked set-asides (issue #1979), read
        from the same status() record _watcher_state reads:
        [{"case": the id, "setup": whether its block was a setup
        block}, ...]. Empty when no watch is running, in practice
        mode, or when the watch predates blocked set-aside
        recording — an old watch's set-asides stay invisible rather
        than guessed, the rule the fail set-asides already follow."""
        if self.simulated:
            return []
        from depthdriver.smoke import watch as smoke_watch

        live = smoke_watch.status()
        recorded = live.get("blocked_set_asides") if live else None
        if not isinstance(recorded, list):
            return []
        return [r for r in recorded
                if isinstance(r, dict) and isinstance(r.get("case"), str)]

    def _unrunnable_set_asides(self) -> list:
        """The live watch's unrunnable set-asides (issue #1981), read
        from the same status() record _blocked_set_asides reads:
        [{"case": the id, "error": the error the runner raised},
        ...]. Empty when no watch is running, in practice mode, or
        when the watch predates unrunnable set-aside recording, under
        the same rule as the blocked record."""
        if self.simulated:
            return []
        from depthdriver.smoke import watch as smoke_watch

        live = smoke_watch.status()
        recorded = live.get("unrunnable_set_asides") if live else None
        if not isinstance(recorded, list):
            return []
        return [r for r in recorded
                if isinstance(r, dict) and isinstance(r.get("case"), str)]

    def _timeout_set_asides(self) -> list:
        """The live watch's timeout set-asides (issue #1982): the ids
        of the cases the watch set aside after consecutive timeouts,
        read from the same status() record _blocked_set_asides
        reads. Empty under the same rules as the blocked record."""
        if self.simulated:
            return []
        from depthdriver.smoke import watch as smoke_watch

        live = smoke_watch.status()
        recorded = live.get("timeout_set_asides") if live else None
        if not isinstance(recorded, list):
            return []
        return [c for c in recorded if isinstance(c, str)]

    def _metered_reviews(self) -> list:
        """The live watch's VL-meter record (issue #2348): the
        review-owed cases whose review phase the specimen list's
        meter holds — [{"case": the id, "fingerprint": the standing
        entry's fingerprint}, ...] — read from the same status()
        record _blocked_set_asides reads. Empty when no watch is
        running, in practice mode, or when the watch predates meter
        recording, under the same rule as the set-aside records: an
        old watch's meter stays invisible rather than guessed."""
        if self.simulated:
            return []
        from depthdriver.smoke import watch as smoke_watch

        live = smoke_watch.status()
        recorded = live.get("metered") if live else None
        if not isinstance(recorded, list):
            return []
        return [r for r in recorded
                if isinstance(r, dict) and isinstance(r.get("case"), str)]

    def _documented_deferrals(self, doc: dict, cases: list) -> dict:
        """The documented-issue skip's standing (issue #2043):
        {case id: issue} for the cases the watch holds out of the
        drain right now — standing verdict FAIL, failure signature
        linked in the map beside the ledger (smoke/docissues.py),
        and the linked issue reading open through the same live
        lookup the known-issue records use. Computed from the store
        at payload build, not read from the watch: the deferral is a
        function of the ledger, the map and the issues' states, so
        the count stands whether or not a watch is running. An issue
        whose state cannot be read defers nothing here — unknown is
        not open — and practice mode, which never touches the
        network, defers nothing at all. A damaged map reads as no
        links: the page must not break on a hand-kept file, and the
        watch names the damage in its own log."""
        if self.simulated:
            return {}
        from depthdriver.smoke import docissues as smoke_docissues

        try:
            map_doc = smoke_docissues.load()
        except ValueError:
            return {}

        def state_of(number: int):
            found = self._issue_lookup(number)
            return (found or {}).get("state")

        return smoke_docissues.deferred(cases, doc, map_doc, state_of)

    def _smoke_payload(self, doc: dict) -> dict:
        from depthdriver.smoke import coverage as smoke_coverage
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import review as smoke_review

        cases = self._smoke_cases()
        # Practice claims no checkout stamp (#833): snapshots rebuild
        # identically. A serving payload is stamped with the code its
        # own figures were computed with — the derivation's stamp,
        # which the freshness clock keeps truthful: the checkout the
        # derivation ran under, not whatever head the checkout has
        # since moved to (issue #1978).
        cov = smoke_coverage.coverage(
            doc, self._smoke_notes_doc(), cases=cases,
            stamp=(lambda: None) if self.simulated
            else (lambda: self._smoke_derivation_stamp))
        # Which cases are fed media at all — a workflow case's fixture
        # pictures/mask/mesh, an action case's setup jobs — so the page can
        # tell a run that was fed nothing (recorded, empty) from a run
        # whose inputs were never recorded (an entry from before input
        # recording landed) and say the second in plain words.
        expects = {c.id: bool((c.run.get("pictures") or []) or c.run.get("mask")
                              or c.run.get("mesh") or c.run.get("setup"))
                   for c in cases}

        def rows(rs: list[dict]) -> list[dict]:
            out = []
            for r in rs:
                row = {**r, "expects_inputs": expects.get(r.get("case") or "", False),
                       "entry": self._smoke_entry(r.get("entry"))}
                # A known-issue record rides with its issues' live
                # states read in (and the resurfaced flag they decide):
                # the stored record itself never carries a state, so a
                # closed issue is seen the next time the page is built.
                if row.get("known"):
                    row["known"] = self._known_with_states(row["known"])
                out.append(row)
            return out

        # The headline counts gain one field the ledger cannot
        # carry (issue #1979): how many cases the live watch has set
        # aside this session because their setup blocked them. A
        # blocked verdict records nothing in the ledger, so the count
        # is read from the watch's own record — the same status() the
        # watcher line reads — and a stall of that species announces
        # itself here instead of presenting as frozen counts. No live
        # watch (or one from before blocked set-aside recording)
        # reads as zero: no session, no set-asides in force.
        counts = {**cov["counts"],
                  "setup_blocked": sum(1 for r in self._blocked_set_asides()
                                       if r.get("setup")),
                  # The documented-issue skip's class (issue #2043):
                  # cases held out of the drain because their standing
                  # failure is documented in an open issue. Their rows
                  # still carry their own states (stale, fail) — this
                  # count names the hold beside them, the way
                  # setup_blocked names its class beside the counts —
                  # never counted as earned, never silently dropped.
                  "documented": len(self._documented_deferrals(doc, cases)),
                  # The VL meter's class (issue #2348): reviews the
                  # live watch holds because their standing entries
                  # are not on DD #2340's specimen list. A review
                  # records nothing in the ledger while it is held,
                  # so the count is read from the watch's own record
                  # — the same status() the watcher line reads — and
                  # names the hold beside the reviews counts, the way
                  # documented names its class beside the headline
                  # counts. No live watch (or one from before meter
                  # recording) reads as zero: no session, no meter
                  # in force.
                  "metered": len(self._metered_reviews())}
        return {"simulated": self.simulated, "watcher": self._watcher_state(),
                # Ledger sections this build's schema does not know —
                # a newer build (the watcher) wrote them and this
                # studio predates them (issue #1517). The page names
                # them rather than refusing the whole ledger.
                "unknown_sections": smoke_ledger.unknown_sections(doc),
                "code": cov["code"],
                # The derivation's lag, when it stands (issue #1978):
                # the code these figures were computed with, named
                # beside the code it lags — the checkout's head, or
                # the watch's code when the lagging derivation is the
                # one the watch's record should have had (issue
                # #2322) — so the page words the figures as the older
                # code's rather than presenting them as current.
                # None when the figures are the code they should
                # be — the standing case.
                "code_lag": (None if self.simulated
                             else self._smoke_derivation_lag),
                # The serving process's own code standing behind
                # the live watch's code (issue #2322), named whether
                # or not the figures could be derived with the
                # watch's code: a reader can see the studio serves
                # older code than the code that recorded the ledger
                # it judges, instead of meeting the two stamps as
                # one unexplained contradiction.
                "code_behind_watcher": self._smoke_code_behind_watcher(),
                "counts": counts, "reviews": cov["reviews"],
                "flagged": cov["flagged"],
                "vl_flagged": cov["vl_flagged"],
                # The machine note authors, served from the one source
                # (smoke/review.py, issue #929) so a page tells a
                # machine's note from a person's by the names the API
                # hands it, not by a transcription of its own (issue
                # #1861: the serving half of the author-names loosening;
                # the pages' consumption is issue #2300).
                "machine_authors": {
                    "vl_flag": smoke_review.AUTHOR,
                    "corroboration": smoke_review.CORROBORATION_AUTHOR,
                },
                "reviewers": smoke_coverage.reviewer_reliability(doc),
                "covered": counts.get("pass", 0),
                "total": len(cov["workflows"]) + len(cov["actions"]),
                "workflows": rows(cov["workflows"]), "actions": rows(cov["actions"]),
                "territory": rows(cov["territory"]), "ops": rows(cov["ops"]),
                "models": cov["models"], "cases": cov["cases"],
                "skip_reasons": {c.id: c.skip for c in cases if c.skip},
                # The watcher's run order (issue #861). A row does not
                # carry the case's model footprint, so the page cannot
                # sort owed cases the way the watcher runs them.
                "owed_next": self._owed_next(doc, cases)}

    def _owed_next(self, doc: dict, cases: list) -> list[dict]:
        """The cases a smoke watch will run, in the order it will run
        them: the same selection and schedule as the watch's own
        owed_cases — the claim PR #1204 made for this list — including
        the watch's generation set-asides. A live watch records those
        in its lock (issue #1727); this reads them from the same
        status() the watcher line reads and applies the watch's own
        exclusion: a set-aside case whose state is still "fail" is
        not owed. A watch from before set-aside recording holds a
        lock with no such record; then the list is the selection
        without the exclusion, and that absence is the truth — an old
        watch's set-asides stay invisible rather than guessed. The
        blocked set-asides (issue #1979) ride the same record: the
        lock is the watch's present word for them, so a listed case
        is not owed here either — the watch will not run it this
        session, and a list that named it next would be a list the
        watch itself would not run. The unrunnable and timeout
        set-asides (issues #1981, #1982) ride the same record and
        exclude theirs the same way, for the same reason. The
        documented-issue deferrals (issue #2043) are not the lock's
        to carry — they are a function of the ledger, the link map
        and the issues' live states — so this list computes them
        the same way the payload's count does and excludes them on
        the same terms the watch excludes them."""
        from depthdriver.smoke import cli as smoke_cli
        from depthdriver.smoke import coverage as smoke_coverage
        from depthdriver.smoke import schedule as smoke_schedule
        from depthdriver.smoke import watch as smoke_watch

        picked = [c for c in (smoke_cli.select(cases, doc) or []) if not c.skip]
        states = {c.id: smoke_coverage.case_state(c, doc) for c in picked}
        set_asides: set[str] = set()
        if not self.simulated:
            live = smoke_watch.status()
            recorded = live.get("set_asides") if live else None
            if isinstance(recorded, list):
                set_asides = {str(c) for c in recorded}
        blocked = {r["case"] for r in self._blocked_set_asides()}
        unrunnable = {r["case"] for r in self._unrunnable_set_asides()}
        timed_out = set(self._timeout_set_asides())
        documented = set(self._documented_deferrals(doc, cases))
        runnable = [c for c in picked
                    if not (c.id in set_asides and states[c.id] == "fail")
                    and c.id not in blocked
                    and c.id not in unrunnable
                    and c.id not in timed_out
                    and c.id not in documented]
        ordered = smoke_schedule.schedule(runnable, states=states)
        return [{"case": c.id, "label": c.label} for c in ordered]

    def _smoke_entry(self, entry: dict | None) -> dict | None:
        if not entry:
            return None
        out = dict(entry)
        for key in ("artifacts", "fail_artifacts"):
            out[key] = [self._smoke_artifact(r) for r in entry.get(key) or []]
        # The review's kept packet picture (issue #1693) is enriched
        # like any other kept file, so the page can show the sheet
        # the reviewer was sent — or word its absence when the file
        # is gone. Reviews recorded before packet keeping carry no
        # reference and pass through untouched.
        review = entry.get("review")
        if isinstance(review, dict) and isinstance(review.get("packet_sheet"), dict):
            out["review"] = {**review,
                             "packet_sheet": self._smoke_artifact(review["packet_sheet"])}
        # The input records stay absent when the ledger entry has none:
        # absence is the signal that the run predates input recording,
        # and the page words it as such — an empty list would claim the
        # run was fed nothing, which is a different (recorded) fact.
        for key in ("inputs", "fail_inputs"):
            if key in entry:
                out[key] = [self._smoke_artifact(r) for r in entry.get(key) or []]
        return out

    def _smoke_artifact(self, ref: dict) -> dict:
        """One kept-output reference, enriched for the page: where it is
        served from, and whether the file is still there. A file a person
        removed by hand is a note on the page, never a broken picture."""
        from depthdriver.smoke import artifacts as smoke_artifacts

        path = smoke_artifacts.locate(ref)
        out = {**ref, "exists": path is not None,
               "url": smoke_artifacts.file_url(ref)}
        # A picture also carries its measured mean brightness (issue
        # #1055). A judged output's number already rides its entry's
        # measurements, but a run's GIVEN pictures are judged by nobody,
        # and the payload builder is the one place that holds every kept
        # picture's file — so it takes the same measurement here, on the
        # same instrument (smoke verdicts' picture_stats), and the page's
        # near-black label reads one field on any picture block, given
        # or made. A file that does not decode carries no number: the
        # page words the file itself, never a guessed brightness.
        if path is not None and ref.get("kind") == "image":
            mean = _kept_picture_brightness_mean(path)
            if mean is not None:
                out["brightness_mean"] = mean
        # A mesh also names its preview-grade copy: the viewer judges
        # shape from the light derivative, and the true file stays one
        # tap away at `url` (issue #708).
        preview_url = smoke_artifacts.preview_file_url(ref)
        if preview_url and out["exists"]:
            out["preview_url"] = preview_url
        return out

    def resolve_smoke_file(self, key: str, slot: str, name: str) -> Path:
        """A kept smoke output the page may read, named by its case, slot and
        file name; anything outside the kept store is refused."""
        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.studio.backend import ApiError

        try:
            return smoke_artifacts.resolve(key, slot, name)
        except ValueError as exc:
            raise ApiError(404, str(exc)) from None

    def resolve_smoke_preview(self, key: str, slot: str, name: str) -> Path:
        """A kept mesh's preview-grade copy, generated and cached on first
        ask (see depthdriver.mesh.preview). The kept file is only read.
        A mesh no preview can be made from serves as itself — the review
        must never break because a derivative failed."""
        import hashlib

        from depthdriver.mesh import preview as mesh_preview
        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.studio.backend import ApiError

        try:
            src = smoke_artifacts.resolve(key, slot, name)
        except ValueError as exc:
            raise ApiError(404, str(exc)) from None
        stat = src.stat()
        fingerprint = hashlib.sha256(
            f"{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest()[:12]
        dest = smoke_artifacts.preview_cache_path(key, slot, name, fingerprint)
        if not dest.is_file():
            try:
                mesh_preview.build_preview(src, dest)
            except Exception:
                return src
            for stale in dest.parent.glob(f"{src.stem}.*.glb"):
                if stale != dest:
                    stale.unlink(missing_ok=True)
        return dest
