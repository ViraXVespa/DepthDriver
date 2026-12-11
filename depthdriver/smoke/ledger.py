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

A person's review of a case is not a ledger entry. It lives in the
notes store (`notes.record_review`, written by the studio review
route). This module has no `record_review`. A VL review is different:
it is machine output on the case entry, written by `review.record_review`
through `ledger.record` (issue #941).

The document also carries `generations` (issue #1111): the generation
accounting — every gated attempt a generation loop made on this machine,
in run order, each with its route, its ask, its place in the ask, and
the gates' verdicts on it (depthdriver.smoke.genacct builds and reads
them). A case entry keeps only a run's latest word; an attempt is kept
forever, because a spread's failures are the measurement — discarding
them is how a picked key became a survivor instead of a rate. Ledgers
written before accounting landed carry no `generations`; readers treat
the absence as no attempts recorded, never as a zero rate.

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
from datetime import datetime
from pathlib import Path

from depthdriver.config.host import host_path, load_host
from depthdriver.config.schema import validate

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
    from depthdriver.core import profiles

    who = str((host.get("me") or {}).get("name") or "").strip()
    return {"by": who or None, "machine": socket.gethostname(),
            "profile": profiles.active_id(host)}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def validate_doc(doc: dict) -> list[str]:
    """Problems with a ledger document against schemas/smoke.schema.json —
    the one check the writer (record) and the readers (load) share."""
    return validate(doc, "smoke")


def load(path: Path | None = None) -> dict:
    path = path or ledger_path()
    if not path.is_file():
        return {"schema": SCHEMA, "cases": {}, "generations": []}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("cases"), dict):
        raise ValueError(f"{path.name}: not a smoke ledger (schema {SCHEMA})")
    doc.setdefault("schema", SCHEMA)
    problems = validate_doc(doc)
    if problems:
        raise ValueError(f"{path.name}: " + "; ".join(problems[:3]))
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
    problems = validate_doc(doc)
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
    problems = validate_doc(doc)
    if problems:
        raise ValueError("generation attempt: " + "; ".join(problems[:3]))
    _save(doc, path)
    return saved


def load_generations(path: Path | None = None) -> list[dict]:
    """Every recorded generation attempt, in run order."""
    return list(load(path)["generations"])
