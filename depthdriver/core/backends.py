"""Storage backends for the subject store: files or SQLite, behind `Store`.

This module is the persistence half of the seam the game-data design names
(docs/design/game-data.md §3.4). Every caller — `dd data`, the studio, the
MCP server, `dd check` — talks to `Store`; `Store` talks to one backend.
A game picks its backend in `depthdriver.toml`:

    [storage]
    backend = "sqlite"     # or "files"
    # file = "subjects.sqlite"   # optional; SQLite file name, in the content folder

**SQLite is the default for new stores.** When `[storage]` names no backend,
an existing file store (records on disk under `subjects/`) keeps being served
from its files — a game is never silently cut off from its data by the
default flipping — and a store that already has a SQLite database keeps using
it. Only a store with no data yet starts fresh, and it starts on SQLite.

The two backends hold exactly the same thing: one record document per
subject, plus the index rows (`id`, `type`, `name`, `updated`) the store
derives its listings from. The files backend keeps today's layout — one JSON
file per record under `subjects/<type>/<id>.json` and a `subjects/index.json`
— so a file store stays readable by hand and diffable in git. The SQLite
backend keeps the whole record as JSON text in one table (stdlib `sqlite3`;
no new dependencies), so every record shape the files backend accepts reads
back identically. It also keeps an append-only change record of every save,
which `dd data changelog` renders as the readable markdown history the files
store gets from git for free (see depthdriver/data/changelog.py). Migration
between the two is `dd data migrate-store`.

What does NOT live in either backend, in both cases: approved asset files and
lore source files (they sit under `subjects/<type>/<id>/` and
`subjects/lore/<id>.md` on disk), the Working / Broken marks (`status.json`,
its own small store), and generated artifacts (the export files, the Build
list, the GPU lock). Those stay files whichever backend a game picks.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

INDEX_SCHEMA = "dd.subjects.index/1"
SQLITE_SCHEMA = "dd.store.sqlite/1"
DEFAULT_DB_NAME = "subjects.sqlite"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _row(doc: dict) -> dict:
    return {"id": doc["id"], "type": doc["type"], "name": doc["name"], "updated": doc["updated"]}


MAX_CHANGE_LINES = 12


def _short(value: object) -> str:
    """A value on one short line, for the change record: quoted words, cut at 80."""
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    text = " ".join(str(text).split())
    return text if len(text) <= 80 else text[:77] + "..."


def _summarize(old: dict | None, new: dict) -> list[str]:
    """Plain-words lines for what one save changed, from the two documents.

    The SQLite backend stores these in its append-only change record (the
    files backend needs none: its history is the record files' git history).
    Coarse on purpose — facet fields, links, flags, steps — the level a
    person scanning a changelog reads at, not a full diff.
    """
    if old is None:
        return ["created"]
    lines: list[str] = []
    if old.get("name") != new.get("name"):
        lines.append(f"name: {_short(old.get('name'))} -> {_short(new.get('name'))}")
    ofacets, nfacets = old.get("facets") or {}, new.get("facets") or {}
    for fid in sorted(set(ofacets) | set(nfacets)):
        oval, nval = ofacets.get(fid), nfacets.get(fid)
        if oval == nval:
            continue
        if isinstance(oval, dict) and isinstance(nval, dict):
            for key in sorted(set(oval) | set(nval)):
                if oval.get(key) != nval.get(key):
                    lines.append(f"{fid}.{key}: {_short(oval.get(key))} -> {_short(nval.get(key))}")
        else:
            lines.append(f"{fid}: {_short(oval)} -> {_short(nval)}")
    def linkset(doc: dict) -> dict:
        return {(l.get("rel"), l.get("id")): l for l in doc.get("links") or []}
    olinks, nlinks = linkset(old), linkset(new)
    for rel, tid in sorted(set(nlinks) - set(olinks)):
        lines.append(f"linked {rel} -> {tid}")
    for rel, tid in sorted(set(olinks) - set(nlinks)):
        lines.append(f"unlinked {rel} -> {tid}")
    for key in sorted(set(olinks) & set(nlinks)):
        if olinks[key] != nlinks[key]:
            lines.append(f"link {key[0]} -> {key[1]} changed")
    odirty, ndirty = old.get("dirty") or {}, new.get("dirty") or {}
    for reason in ndirty.get("hard") or []:
        if reason not in (odirty.get("hard") or []):
            lines.append(f"flagged: {reason}")
    for reason in odirty.get("hard") or []:
        if reason not in (ndirty.get("hard") or []):
            lines.append(f"cleared flag: {reason}")
    def softset(doc: dict) -> set:
        return {(f.get("reason"), f.get("source")) for f in (doc.get("dirty") or {}).get("soft") or []}
    for reason, _src in sorted(softset(new) - softset(old)):
        lines.append(f"might need a look: {reason}")
    for reason, _src in sorted(softset(old) - softset(new)):
        lines.append(f"look flag cleared: {reason}")
    osections, nsections = old.get("sections") or {}, new.get("sections") or {}
    for step in sorted(set(osections) | set(nsections)):
        if osections.get(step) != nsections.get(step):
            lines.append(f"step {step} changed")
    for key, label in (("prompts", "prompts changed"), ("chain", "chain edits changed"),
                       ("review", "review changed"), ("assets", "assets changed")):
        if old.get(key) != new.get(key):
            lines.append(label)
    if old.get("exported_at") != new.get("exported_at") and new.get("exported_at"):
        lines.append("sent to the game")
    handled = {"name", "facets", "links", "dirty", "sections", "prompts", "chain", "review",
               "assets", "exported_at", "schema", "id", "type", "updated", "updated_by",
               "template_of", "draw_scale"}
    for key in sorted(set(old) | set(new)):
        if key not in handled and old.get(key) != new.get(key):
            lines.append(f"{key} changed")
    if not lines:
        lines.append("saved")
    if len(lines) > MAX_CHANGE_LINES:
        lines = lines[:MAX_CHANGE_LINES] + [f"and {len(lines) - MAX_CHANGE_LINES} more changes"]
    return lines


class FilesBackend:
    """Today's store: one JSON record per subject plus `index.json`."""

    kind = "files"

    def __init__(self, subjects: Path) -> None:
        self.subjects = Path(subjects)

    def close(self) -> None:
        """Nothing is held open; present so a caller can close either backend
        the same way (the smoke runner closing a scratch game's store)."""

    def _index_path(self) -> Path:
        return self.subjects / "index.json"

    def _path(self, type_name: str, subject_id: str) -> Path:
        return self.subjects / type_name / f"{subject_id}.json"

    def load_index(self) -> dict:
        path = self._index_path()
        if not path.is_file():
            return {"schema": INDEX_SCHEMA, "subjects": []}
        doc = _read(path)
        if doc.get("schema") != INDEX_SCHEMA or not isinstance(doc.get("subjects"), list):
            raise ValueError(f"invalid subject index: {path}")
        return doc

    def rows(self) -> list[dict]:
        return list(self.load_index()["subjects"])

    def read(self, subject_id: str) -> dict | None:
        for row in self.rows():
            if row["id"] == subject_id:
                path = self._path(row["type"], subject_id)
                if path.is_file():
                    return _read(path)
        return None

    def write(self, doc: dict) -> None:
        _write(self._path(doc["type"], doc["id"]), doc)
        index = self.load_index()
        rows = [r for r in index["subjects"] if r["id"] != doc["id"]]
        rows.append(_row(doc))
        rows.sort(key=lambda r: r["id"])
        index["subjects"] = rows
        _write(self._index_path(), index)

    def changes(self) -> list[dict]:
        raise ValueError("the files store keeps no change record: its history is the git "
                         "history of its record files, which is the readable changelog")

    def has_data(self) -> bool:
        """Any record on disk: a non-empty index, or a record file the index lost."""
        if self.rows():
            return True
        return self.subjects.is_dir() and any(self.subjects.glob("*/*.json"))


class SqliteBackend:
    """The whole store in one SQLite file: a `subjects` table of JSON documents.

    One connection per backend instance, guarded by a lock so the studio's
    request threads can share it; each write is one transaction, so a record
    and its index row never disagree. Another process's committed writes are
    visible to the next read (a SELECT starts no snapshot in sqlite3's
    default isolation), so the CLI and the studio can share a store.
    """

    kind = "sqlite"

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._con: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    def close(self) -> None:
        """Close the connection (idempotent). A caller that rebuilds or
        deletes the store's folder — the smoke runner's scratch game — needs
        the file let go: Windows refuses to delete a file a process holds
        open. The next read reconnects."""
        with self._lock:
            if self._con is not None:
                self._con.close()
                self._con = None

    def _connect(self) -> sqlite3.Connection:
        if self._con is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            con = sqlite3.connect(self.db_path, check_same_thread=False)
            con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS subjects ("
                        "id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,"
                        " updated TEXT NOT NULL, doc TEXT NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS changes ("
                        "seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,"
                        " subject TEXT NOT NULL, type TEXT NOT NULL, name TEXT NOT NULL,"
                        " by_name TEXT, lines TEXT NOT NULL)")
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)", (SQLITE_SCHEMA,))
            con.commit()
            row = con.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            if row is None or row[0] != SQLITE_SCHEMA:
                con.close()
                raise ValueError(f"unsupported store database {self.db_path}: schema {row[0] if row else None!r}")
            self._con = con
        return self._con

    def rows(self) -> list[dict]:
        if not self.db_path.is_file():
            return []
        with self._lock:
            found = self._connect().execute(
                "SELECT id, type, name, updated FROM subjects ORDER BY id").fetchall()
        return [{"id": r[0], "type": r[1], "name": r[2], "updated": r[3]} for r in found]

    def read(self, subject_id: str) -> dict | None:
        if not self.db_path.is_file():
            return None
        with self._lock:
            row = self._connect().execute(
                "SELECT doc FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def write(self, doc: dict) -> None:
        with self._lock, self._connect() as con:
            row = con.execute("SELECT doc FROM subjects WHERE id = ?", (doc["id"],)).fetchone()
            old = json.loads(row[0]) if row else None
            con.execute("INSERT INTO subjects (id, type, name, updated, doc) VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT(id) DO UPDATE SET type = excluded.type, name = excluded.name,"
                        " updated = excluded.updated, doc = excluded.doc",
                        (doc["id"], doc["type"], doc["name"], doc["updated"],
                         json.dumps(doc, indent=2) + "\n"))
            # The append-only change record, in the same transaction: a save
            # and its history can never disagree, and nothing ever rewrites
            # or deletes a row here (roll-up state lives in meta, apart).
            con.execute("INSERT INTO changes (at, subject, type, name, by_name, lines)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        (doc["updated"], doc["id"], doc["type"], doc["name"],
                         doc.get("updated_by") or None, json.dumps(_summarize(old, doc))))

    def changes(self) -> list[dict]:
        """The whole change record, oldest first: seq, at, subject, type, name, by, lines."""
        if not self.db_path.is_file():
            return []
        with self._lock:
            found = self._connect().execute(
                "SELECT seq, at, subject, type, name, by_name, lines FROM changes ORDER BY seq").fetchall()
        return [{"seq": r[0], "at": r[1], "subject": r[2], "type": r[3], "name": r[4],
                 "by": r[5], "lines": json.loads(r[6])} for r in found]

    def rolled_years(self) -> list[int]:
        """Years whose monthly changelog files have been rolled into an archive."""
        if not self.db_path.is_file():
            return []
        with self._lock:
            row = self._connect().execute(
                "SELECT value FROM meta WHERE key = 'rolled_years'").fetchone()
        return sorted(json.loads(row[0])) if row else []

    def roll_up(self, keep_months: int, today) -> list[int]:
        """Roll every year that ended at least `keep_months` ago into its archive.

        Only the roll-up state advances — the change record itself is
        append-only and untouched. Returns the years newly rolled.
        """
        years = {int(c["at"][:4]) for c in self.changes() if c["at"][:4].isdigit()}
        cutoff = today.year * 12 + (today.month - 1) - keep_months
        done = set(self.rolled_years())
        newly = sorted(y for y in years - done if y * 12 + 11 < cutoff)
        if newly:
            with self._lock, self._connect() as con:
                con.execute("INSERT INTO meta (key, value) VALUES ('rolled_years', ?) "
                            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                            (json.dumps(sorted(done | set(newly))),))
        return newly

    def has_data(self) -> bool:
        return bool(self.rows())


def db_path_for(game, layout, name: str | None = None) -> Path:
    """Where a layout's SQLite database lives: beside the subjects folder.

    `[storage] file` names the file (a plain name, or a path relative to the
    content folder for the real layout); practice mode always keeps its
    database inside its own scratch root, next to its subjects folder.
    """
    raw = name if name is not None else game.storage_file
    if raw:
        path = Path(raw)
        if path.is_absolute():
            return path
        if len(path.parts) > 1:
            return game.content / path
        return layout.subjects.parent / path
    return layout.subjects.parent / DEFAULT_DB_NAME


def make_backend(game, layout):
    """The backend a game and layout select, per the module docstring's rules.

    An unknown configured name is refused in plain words — never approximated
    by silently picking another backend.
    """
    name = game.storage_backend
    if name is not None and name not in ("files", "sqlite"):
        raise ValueError(f"[storage] backend {name!r} is not a storage backend: use 'files' or 'sqlite'")
    files = FilesBackend(layout.subjects)
    if name == "files":
        return files
    sqlite = SqliteBackend(db_path_for(game, layout))
    if name == "sqlite":
        return sqlite
    # No backend configured: an existing store keeps the backend its data is
    # already in; a store with no data yet starts on SQLite.
    if files.has_data():
        return files
    if sqlite.has_data():
        return sqlite
    return sqlite


def copy_store(source, target) -> int:
    """Copy every record from one backend to an empty other; returns the count.

    Refuses in plain words when the target already holds any record, so a
    migration never silently merges two stores. The source is only read.
    """
    if target.has_data():
        raise ValueError("the target store already has subjects in it; refusing to merge two stores. "
                         "Move the target's data away first, or pick an empty target.")
    count = 0
    for row in source.rows():
        doc = source.read(row["id"])
        if doc is None:
            raise ValueError(f"the source store lists {row['id']} but holds no record for it")
        target.write(doc)
        count += 1
    return count
