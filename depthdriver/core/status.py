"""Working / Broken / Untested marks and notes: <game>/depthdriver/status.json (practice mode: <wip>/_sim/status.json).

Three kinds of row, all keyed by plain ids:
  workflows  a saved workflow id from workflows/catalog.yaml (each model choice is its own row)
  actions    "type/step/action", e.g. "enemy/description/generate"
  steps      "type/step", notes only
A row with no state is Untested. Untested things stay runnable; the studio asks "Did that work?" after a run.
"""
from __future__ import annotations

import json
from pathlib import Path

from depthdriver.config.load import Game
from depthdriver.config.schema import validate

from . import catalog, flow

SCHEMA = "dd.status/1"
SCOPES = ("workflows", "actions", "steps")
STATES = ("working", "broken", "untested")
MAX_NOTE = 2000


def now_minute() -> str:
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec="minutes")


class Status:
    def __init__(self, game: Game, path: Path) -> None:
        self.game = game
        self.path = path

    # ---- file ----------------------------------------------------------------------
    def load(self) -> dict:
        if not self.path.is_file():
            return {"schema": SCHEMA, "workflows": {}, "actions": {}, "steps": {}}
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        problems = validate(doc, "status")
        if problems:
            raise ValueError(f"{self.path.name}: " + "; ".join(problems[:3]))
        for scope in SCOPES:
            doc.setdefault(scope, {})
        return doc

    def save(self, doc: dict) -> None:
        for scope in SCOPES:  # drop empty rows so the file only holds real marks and notes
            doc[scope] = {k: v for k, v in sorted(doc.get(scope, {}).items()) if v.get("state") or v.get("notes")}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    # ---- keys ----------------------------------------------------------------------
    def check_key(self, scope: str, key: str) -> None:
        if scope not in SCOPES:
            raise ValueError("scope is workflows, actions or steps")
        if scope == "workflows":
            if catalog.workflow(key) is None:
                raise ValueError(f"no workflow called {key}")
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
