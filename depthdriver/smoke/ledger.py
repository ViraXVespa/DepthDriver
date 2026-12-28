"""The smoke ledger: this machine's record of what was run, when, and how it
came out. It lives beside the host file (never in a repo — it names a machine
and its card), in the same style as the game's status.json: one JSON document
with a schema id, written atomically, holding only real entries.

An entry per case: when it ran, on which machine and profile, the verdict,
the key measurements, the wall time, the peak VRAM when the poll completed,
and the case's fingerprint at run time — the fingerprint is what makes
staleness a comparison instead of a guess. An entry also carries `artifacts`
(the kept outputs of its own run) and, while one is kept, `fail_artifacts`
plus `fail_at` (the most recent failing run's outputs — see
smoke/artifacts.py for the retention rule). Both are additive: readers that
predate them simply do not show the outputs. The same goes for `request`
and `fail_request`: what was actually asked of the model on the latest run
and on the kept failing run (prompt and negative verbatim, plus the seed,
size, workflow and settings that reached it), recorded by the runner from
what was sent — never reconstructed later. Entries from before recording
landed carry neither, and coverage reads those as owed a prompt redo.
An entry also carries `parts`: the parts the case's fingerprint was made
of at run time (see smoke/cases.py), so `dd smoke --why` can name the
part that changed when a case reads stale. Entries from before parts
were kept carry none, and --why says so rather than guessing.
The same goes for `inputs` and `fail_inputs`: the reference media the run
consumed (the card an edit rewrote, the guide a redraw followed, the
pictures a setup job fed an action), kept as copies beside the outputs
under the same retention rule, each with its `role` in plain words.
Entries from before input recording landed carry neither, and the Smoke
page says so in plain words rather than reconstructing what a run ate.

The document also carries `generations` (issue #1111): the generation
accounting — every gated attempt a generation loop made on this machine,
in run order, each with its route, its ask, its place in the ask, and
the gates' verdicts on it (depthdriver.smoke.genacct builds and reads
them). A case entry keeps only a run's latest word; an attempt is kept
forever, because a spread's failures are the measurement — discarding
them is how a picked key became a survivor instead of a rate. Ledgers
written before accounting landed carry no `generations`; readers treat
the absence as no attempts recorded, never as a zero rate.

An entry may also carry `review` — the reviewer's record of the run
(at, fingerprint, outcome, the answers and explanation) — or, when a
review was attempted and could not run, `review_error` with why.
record_review and record_review_error below are the writes (issue
#941): both guard on the entry still being the run the review judged,
by fingerprint, and a recorded review supersedes the failure record.

The shape is declared in schemas/smoke.schema.json and checked on both
write and read through the one validator below. The schema is additive
(entries may carry fields it does not name) and asks only for the fields
coverage itself reads, so a ledger written before the schema existed —
entries with no `request`, no kept-artifact fields — still loads cleanly,
while a verdict word the runner typo'd is refused at the write instead of
surfacing later as a mysterious coverage state.
"""
from __future__ import annotations

import json
import os
import socket
import sys
from datetime import datetime
from pathlib import Path

from depthdriver.config.host import host_path, load_host
from depthdriver.config.schema import schema, validate

SCHEMA = "dd.smoke/1"


def ledger_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("DD_SMOKE_FILE"):
        return Path(env["DD_SMOKE_FILE"]).expanduser()
    return host_path(env).parent / "smoke.json"


def machine_label(host: dict | None = None) -> str:
    """Who ran it, in the ledger's words: the host file's name for the person
    when set, the machine's hostname, and the active hardware profile."""
    host = host if host is not None else load_host()
    from depthdriver import hwprofiles as profiles

    who = str((host.get("me") or {}).get("name") or "").strip()
    return {"by": who or None, "machine": socket.gethostname(),
            "profile": profiles.active_id(host)}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def validate_doc(doc: dict) -> list[str]:
    """Problems with a ledger document against schemas/smoke.schema.json —
    the one check the writer (record) and the readers (load) share."""
    return validate(doc, "smoke")


def unknown_sections(doc: dict) -> list[str]:
    """The document's top-level sections this build's schema does not
    know — written by a newer build. The watcher advances to current
    main on its own clock while a deployed reader (the studio) advances
    only when a human deploys it, so a schema addition lands in the
    ledger before an older reader's schema knows its name (issue
    #1517). The sections are live accounting data, not damage: readers
    pass them by and name them, and writers keep them untouched."""
    known = schema("smoke").get("properties") or {}
    return sorted(key for key in doc if key not in known)


def _known_problems(doc: dict) -> list[str]:
    """Problems with the sections this build knows. A newer build's
    sections are not this build's to judge; everything the schema
    does know — including the entry a writer is saving — is checked
    in full, exactly as validate_doc checks it."""
    unknown = set(unknown_sections(doc))
    if not unknown:
        return validate_doc(doc)
    return validate_doc({key: value for key, value in doc.items()
                         if key not in unknown})


def load(path: Path | None = None) -> dict:
    path = path or ledger_path()
    if not path.is_file():
        return {"schema": SCHEMA, "cases": {}, "generations": []}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("cases"), dict):
        raise ValueError(f"{path.name}: not a smoke ledger (schema {SCHEMA})")
    doc.setdefault("schema", SCHEMA)
    problems = _known_problems(doc)
    if problems:
        raise ValueError(f"{path.name}: " + "; ".join(problems[:3]))
    unknown = unknown_sections(doc)
    if unknown:
        print(f"{path.name}: sections this build does not know "
              f"({', '.join(unknown)}) were written by a newer build — "
              "reading the rest; they are kept untouched",
              file=sys.stderr)
    doc.setdefault("generations", [])
    return doc


def _save(doc: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def record(case_id: str, entry: dict, path: Path | None = None) -> dict:
    """Add or replace one case's entry and save. Returns the saved entry.
    The entry is checked against the schema before anything is written, so
    a bad verdict word fails here, at the write, in plain words."""
    path = path or ledger_path()
    doc = load(path)
    doc["cases"][case_id] = entry
    problems = _known_problems(doc)
    if problems:
        raise ValueError(f"smoke entry for {case_id}: " + "; ".join(problems[:3]))
    _save(doc, path)
    return entry


def record_generation(attempt: dict, path: Path | None = None) -> dict:
    """Append one generation attempt (issue #1111) and save. Returns the
    saved attempt. The attempt is a genacct record: route, ask, index
    within the ask, and the gates' verdicts. Machine, person and profile
    are filled from this machine's label when the attempt does not carry
    them, the way a case entry names who ran it — an attempt the caller
    already labelled (an imported record) keeps its own words. The whole
    document is checked against the schema before anything is written,
    so a malformed attempt fails here, at the write, in plain words."""
    path = path or ledger_path()
    doc = load(path)
    saved = dict(attempt)
    label = machine_label()
    for key in ("by", "machine", "profile"):
        if saved.get(key) is None:
            saved[key] = label[key]
    doc["generations"].append(saved)
    problems = _known_problems(doc)
    if problems:
        raise ValueError("generation attempt: " + "; ".join(problems[:3]))
    _save(doc, path)
    return saved


def record_review(case_id: str, review: dict, path: Path | None = None) -> dict | None:
    """Write a review onto its case's entry and save. Returns the saved
    entry, or None when the review is not written: the entry must still
    be the run the review judged — if the case ran again while the
    review was in flight, the review is about a run that is no longer
    the freshest, and it is dropped rather than misfiled. A recorded
    review supersedes any review-failure record on the run: the review
    ran, so the failure is history, not the state."""
    path = path or ledger_path()
    doc = load(path)
    entry = (doc.get("cases") or {}).get(case_id)
    if entry is None or entry.get("fingerprint") != review.get("fingerprint"):
        return None
    entry.pop("review_error", None)
    entry["review"] = review
    return record(case_id, entry, path)


def record_review_error(case_id: str, error: dict, path: Path | None = None) -> dict | None:
    """Write a review that could not run onto its case's entry, as
    `review_error`, and save. Returns the saved entry, or None when it
    is not written: the entry must still be the run the review attempted
    (the same fingerprint guard as record_review). The case stays owed —
    this record is the failure's trace where the state is read (the
    entry the Smoke page and coverage read), not a verdict: without it
    a failed review vanished into the watcher log and the entry went on
    reading as merely unjudged."""
    path = path or ledger_path()
    doc = load(path)
    entry = (doc.get("cases") or {}).get(case_id)
    if entry is None or entry.get("fingerprint") != error.get("fingerprint"):
        return None
    entry["review_error"] = error
    return record(case_id, entry, path)


def load_generations(path: Path | None = None) -> list[dict]:
    """Every recorded generation attempt, in run order."""
    return list(load(path)["generations"])
