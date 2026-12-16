"""The store-owned picture registry (#1951).

A subject's pictures and their standing used to be recorded in two
places that knew nothing about each other: the Studio's block on the
record (`studio.stills` rows plus `studio.approvals`, which the export
read) and the agent registry (`sections.pictures.pictures`, which
sheets and anchors read). "Is this picture approved?" had two answers.

The registry on the record's top level — `pictures`, keyed by a stable
picture id minted at registration, never by file name — is the one
record now. Each entry names the subject it belongs to, its file, the
committed copy an approval kept when one was made, and its standing.
Every surface writes through this module — the Studio's stills family,
the data layer, sheets, anchors, MCP — and every reader (the export,
the body route, the dataset, the Studio's own lists) reads it here.

Records written before the registry existed are folded in by
`convert_legacy`, which the store runs as a record loads and again as
it saves: the studio stills and approvals and the pictures section's
rows become entries, and the old homes are removed — before the
January 1 release there are no aliases, and nothing a legacy record
carried is dropped.
"""
from __future__ import annotations

import uuid

STATES = ("pending", "approved", "rejected", "hidden")

# When two legacy registries state different standings for one file and
# neither act carries a stamp to order them by, the standing that drops
# the least wins: an approval recorded anywhere must not be lost.
_PRECEDENCE = {"approved": 3, "rejected": 2, "hidden": 1, "pending": 0}


def new_picture_id() -> str:
    """A fresh stable picture id, in the job id's form."""
    return uuid.uuid4().hex[:12]


def registry(doc: dict) -> dict:
    """The record's picture registry as it stands ({} when the record
    carries none). Read-only: writers go through `ensure`."""
    pics = doc.get("pictures")
    return pics if isinstance(pics, dict) else {}


def ensure(doc: dict) -> dict:
    """The record's picture registry, created empty when absent."""
    pics = doc.get("pictures")
    if not isinstance(pics, dict):
        pics = doc["pictures"] = {}
    return pics


def add_picture(doc: dict, fields: dict) -> dict:
    """Register one picture on the record and return its entry.

    `fields` names the file and whatever the registering surface keeps
    (its provenance, pose, view tags). The entry gains the registry's
    own fields: a minted id (a caller carrying an id — the conversion —
    keeps it), the subject it belongs to, its standing (pending unless
    the caller states one of the four), and its stamps.
    """
    from depthdriver.core.store import now

    pics = ensure(doc)
    entry = dict(fields)
    entry.setdefault("id", new_picture_id())
    entry["subject"] = doc.get("id")
    if entry.get("state") not in STATES:
        entry["state"] = "pending"
    entry.setdefault("at", now())
    pics[entry["id"]] = entry
    return entry


def record_picture(doc: dict, fields: dict) -> dict:
    """Register a picture, or return the entry already holding its file.

    Registration is by file: a job re-registering a picture it already
    registered changes nothing, the way the studio's register always
    behaved."""
    existing = find_by_file(doc, str(fields.get("file") or ""))
    if existing is not None:
        return existing
    return add_picture(doc, fields)


def find_by_file(doc: dict, file: str) -> dict | None:
    """The entry holding this file — by its registered file or by the
    committed copy an approval kept (the kept path is how a picture is
    named after its scratch copy is gone)."""
    if not file:
        return None
    for entry in registry(doc).values():
        if isinstance(entry, dict) and file in (entry.get("file"), entry.get("kept")):
            return entry
    return None


def judge(doc: dict, entry: dict, state: str, *, view: object = ...,
          step: object = ..., kept: object = ..., by: object = ...) -> dict:
    """Set one picture's standing: its state, and the view, step and
    kept copy the judgement names (left as they stand when not given).
    The judgement's stamp rides as `state_at`, and who made it as
    `state_by` (#1946): a named judge is recorded, an unnamed one
    clears any earlier name rather than leaving it on a state it did
    not make, and a judgement that never names its judge leaves the
    entry with no `state_by` at all — read as approver unknown, never
    as a guessed name."""
    from depthdriver.core.store import now

    if state not in STATES:
        raise ValueError(f"a picture's state is {', '.join(STATES)}, not {state!r}")
    entry["state"] = state
    entry["state_at"] = now()
    if view is not ...:
        entry["view"] = view
    if step is not ...:
        entry["step"] = step
    if kept is not ...:
        entry["kept"] = kept
    if by is not ...:
        if by:
            entry["state_by"] = by
        else:
            entry.pop("state_by", None)
    return entry


def approved(doc: dict) -> list[dict]:
    """The record's approved pictures, in registration order."""
    return [e for e in registry(doc).values()
            if isinstance(e, dict) and e.get("state") == "approved"]


def picture_file(entry: dict) -> str | None:
    """The file a picture stands on: the committed copy an approval
    kept when one was made, else the file it was registered with."""
    return entry.get("kept") or entry.get("file")


def _merged_state(candidates: list[tuple[str, str | None]]) -> str:
    """One standing from the legacy registries' statements about one
    file: the latest stamped act wins; unstamped, the standing that
    drops the least wins."""
    stamped = [(stamp, state) for state, stamp in candidates if stamp]
    if stamped:
        return max(stamped)[1]
    return max((s for s, _ in candidates), key=lambda s: _PRECEDENCE.get(s, 0))


def convert_legacy(doc: dict) -> bool:
    """Fold a record's legacy picture registries into the registry.

    The studio block's stills rows and approvals and the pictures
    section's rows become registry entries; the old homes are removed
    (the studio block itself stays — its steps, history and reference
    are not pictures). Returns True when the record changed. A record
    already carrying only the registry is untouched, so the store can
    run this on every load and save.
    """
    changed = False
    by_file: dict[str, dict] = {}
    states: dict[str, list[tuple[str, str | None]]] = {}

    def entry_for(file: str) -> dict:
        if file not in by_file:
            by_file[file] = {"file": file}
        return by_file[file]

    ui = doc.get("studio")
    if isinstance(ui, dict) and ("stills" in ui or "approvals" in ui):
        changed = True
        approvals = ui.get("approvals") or {}
        seen: set[str] = set()
        for row in ui.get("stills") or []:
            if not isinstance(row, dict) or not row.get("path"):
                continue
            seen.add(row["path"])
            entry = entry_for(str(row["path"]))
            for key, value in row.items():
                if key != "path":
                    entry.setdefault(key, value)
        for path, appr in approvals.items():
            if not isinstance(appr, dict):
                continue
            seen.add(path)
            entry = entry_for(str(path))
            if appr.get("kept"):
                entry["kept"] = appr["kept"]
            if appr.get("view") is not None:
                entry.setdefault("view", appr["view"])
            if appr.get("step") is not None:
                entry.setdefault("step", appr["step"])
            if appr.get("state") in STATES:
                states.setdefault(str(path), []).append((appr["state"], appr.get("at")))
        for path in seen:
            states.setdefault(path, [])
        ui.pop("stills", None)
        ui.pop("approvals", None)

    sections = doc.get("sections")
    if isinstance(sections, dict):
        section = sections.get("pictures")
        data = section.get("data") if isinstance(section, dict) else None
        if isinstance(data, dict) and "pictures" in data:
            changed = True
            for row in data.get("pictures") or []:
                if not isinstance(row, dict) or not row.get("file"):
                    continue
                entry = entry_for(str(row["file"]))
                for key, value in row.items():
                    if key not in ("file", "status"):
                        entry.setdefault(key, value)
                state = row.get("state") or row.get("status")
                if state in STATES:
                    states.setdefault(str(row["file"]), []).append((state, row.get("at")))
            data.pop("pictures", None)
            if not data and set(section) <= {"data"}:
                sections.pop("pictures", None)

    if not changed:
        return False
    for file, entry in by_file.items():
        if states.get(file):
            entry["state"] = _merged_state(states[file])
        add_picture(doc, entry)
    return True
