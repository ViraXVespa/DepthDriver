"""Working / Broken marks and notes, held in the game's store.

The marks document (schema `dd.status/1`) lives behind the same Store seam
as subject records: in a files store it is the readable `status.json` beside
the subjects folder (practice mode: `<wip>/_sim/status.json`); in a SQLite
store it is a document in the database, and every change lands in the
store's change record, so `dd data changelog` covers marks too. Marks were
their own file store until 2026-12-07, when Vira folded them into the one
storage system (issue #193); a game whose marks still sit in a
pre-unification `status.json` beside a SQLite store has them moved in —
verified, the old file kept as a backup — the first time the store opens
(`Store.migrate_marks`).

Five kinds of row, all keyed by plain ids:
  workflows  a saved workflow id from workflows/catalog.yaml (each model choice is its own row)
  actions    "type/step/action", e.g. "enemy/description/generate"
  steps      "type/step", notes only
  kinds      a step kind id, e.g. "pixelate" — kind marks drive the Build list and the Working state (S3)
  instances  "type/step", a mark on that step instance, for position-specific results (S3)
A row with no state has no mark yet (the stored word for that is "untested"; surfaces say
"not marked"). A mark is a person's claim, not a test result — run proof lives in the smoke
ledger. Things with no mark stay runnable; the studio asks "Did that work?" after a run.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from depthdriver.config.load import Game
from depthdriver.config.schema import schema as _schema_doc
from depthdriver.config.schema import validate
from depthdriver import flow
from depthdriver import shipcatalog as catalog
from depthdriver.core import chain


class MarksLayout(Protocol):
    """The one layout member the marks read: the marks document's file home."""

    status: Path


class MarksStore(Protocol):
    """The store seam the marks live behind, stated as the shape this
    module needs: the layout's marks home and the document's two moves.
    The store is handed in by the caller (the CLI, the MCP server, the
    check composition); this module imports nothing of the store's own
    modules for it (issue #1794)."""

    lay: MarksLayout

    def load_marks(self) -> dict | None: ...
    def save_marks(self, doc: dict) -> None: ...

SCHEMA = "dd.status/1"
# The marks document's scopes are the status schema's own property set,
# read from it: the schema is the one list of record, so a scope added
# there is defaulted on load and pruned on save here without a second
# hand-kept copy drifting behind it in either direction (issue #1421).
# The `schema` property itself is the version key, not a scope.
SCOPES = tuple(k for k in _schema_doc("status")["properties"] if k != "schema")
STATES = ("working", "broken", "untested")
# A stored row only ever carries one of these two; "untested" is the absence
# of a state, never a stored word. The status JSON schema and the MCP mark
# tool take their state lists from here.
STORED_STATES = ("working", "broken")
MAX_NOTE = 2000


def now_minute() -> str:
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec="minutes")


class Status:
    def __init__(self, game: Game, store: MarksStore) -> None:
        self.game = game
        self.store = store
        # The marks document's file home: where the files backend keeps it,
        # and where a pre-unification game's marks are moved in from.
        self.path = store.lay.status

    # ---- the document ---------------------------------------------------------------
    def load(self) -> dict:
        doc = self.store.load_marks()
        if doc is None:
            return {"schema": SCHEMA, **{s: {} for s in SCOPES}}
        problems = validate(doc, "status")
        if problems:
            raise ValueError("the marks in the store are damaged: " + "; ".join(problems[:3]))
        for scope in SCOPES:
            doc.setdefault(scope, {})
        return doc

    def save(self, doc: dict) -> None:
        for scope in SCOPES:  # drop empty rows so the document only holds real marks and notes
            doc[scope] = {k: v for k, v in sorted(doc.get(scope, {}).items()) if v.get("state") or v.get("notes")}
        self.store.save_marks(doc)

    # ---- keys ----------------------------------------------------------------------
    def check_key(self, scope: str, key: str) -> None:
        if scope not in SCOPES:
            raise ValueError("scope is " + ", ".join(SCOPES[:-1]) + " or " + SCOPES[-1])
        if scope == "workflows":
            if catalog.workflow(key) is None:
                raise ValueError(f"no workflow called {key}")
            return
        if scope == "kinds":
            if key not in chain.kinds():
                raise ValueError(f"no step kind called {key}")
            return
        parts = key.split("/")
        want = 3 if scope == "actions" else 2
        if len(parts) != want:
            raise ValueError(f"{scope} keys look like {'type/step/action' if want == 3 else 'type/step'}")
        type_id, step = parts[0], parts[1]
        if type_id not in self.game.types:
            raise ValueError(f"no type called {type_id}")
        row = next((r for r in flow.plan(self.game, type_id) if r["id"] == step), None)
        if row is None:
            raise ValueError(f"{type_id} has no step called {step}")
        if scope == "actions" and parts[2] not in row["actions"] and not (step == "export" and parts[2] == "export"):
            raise ValueError(f"{row['label']} does not offer {parts[2]}")

    # ---- reads ---------------------------------------------------------------------
    def state(self, scope: str, key: str, doc: dict | None = None) -> str:
        doc = doc or self.load()
        return (doc.get(scope, {}).get(key) or {}).get("state") or "untested"

    # ---- writes --------------------------------------------------------------------
    def mark(self, scope: str, key: str, *, state: str | None = None, note: str | None = None, by: str | None = None) -> dict:
        """Set a state (untested clears it) and/or add a note. Returns the row."""
        self.check_key(scope, key)
        if state is not None and state not in STATES:
            raise ValueError("state is working, broken or untested")
        if scope == "steps" and state not in (None, "untested"):
            raise ValueError("steps take notes only")
        text = (note or "").strip()
        if len(text) > MAX_NOTE:
            raise ValueError(f"notes are at most {MAX_NOTE} characters")
        if state is None and not text:
            raise ValueError("give a state or a note")
        doc = self.load()
        row = dict(doc[scope].get(key) or {})
        stamp = now_minute()
        if state == "untested":
            for k in ("state", "at", "by"):
                row.pop(k, None)
        elif state:
            row.update({"state": state, "at": stamp})
            if by:
                row["by"] = by
            else:
                # A re-mark with no name is not the previous author's claim.
                row.pop("by", None)
        if text:
            entry = {"at": stamp, "text": text}
            if by:
                entry["by"] = by
            row["notes"] = list(row.get("notes") or []) + [entry]
        doc[scope][key] = row
        self.save(doc)
        return row

    def delete_note(self, scope: str, key: str, index: int) -> dict:
        self.check_key(scope, key)
        doc = self.load()
        row = dict(doc[scope].get(key) or {})
        notes = list(row.get("notes") or [])
        if not 0 <= index < len(notes):
            raise ValueError("no such note")
        notes.pop(index)
        row["notes"] = notes
        doc[scope][key] = row
        self.save(doc)
        return row


def migrate_pixel_marks(game: Game, store: MarksStore) -> list[str]:
    """Move old ``type/step/pixel`` action marks to the ``pixelate`` kind mark (S3): pixelate
    sits at the end of Finish, and the old marks counted as kind marks too. A kind mark that
    already has a state keeps it; the old row's notes are appended either way. Returns what
    moved, in plain words (empty when there is nothing to move)."""
    status = Status(game, store)
    doc = status.load()
    moved: list[str] = []
    for key in sorted(list(doc.get("actions", {}))):
        if len(key.split("/")) != 3 or key.split("/")[2] != "pixel":
            continue
        row = doc["actions"].pop(key)
        target = doc.setdefault("kinds", {}).setdefault("pixelate", {})
        state = row.get("state")
        if state and target.get("state"):
            kept = f" (kept kinds/pixelate as {target['state']})"
        else:
            kept = ""
            for field in ("state", "at", "by"):
                if row.get(field):
                    target[field] = row[field]
        target["notes"] = list(target.get("notes") or []) + list(row.get("notes") or [])
        moved.append(f"moved {key} -> kinds/pixelate{kept}")
    if moved:
        status.save(doc)
    return moved
