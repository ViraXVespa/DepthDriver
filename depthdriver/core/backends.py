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
derives its listings from, plus a reverse-link index — the (from, rel, to)
edges the records carry — so the store's `linked_ids` answers inbound
links from an index instead of reading every record. On SQLite the index
is a `links` table written in the same transaction as the save; on files
it is a derived file (`subjects/links.json`) stamped with the digest of
the index rows it was derived from, checked against that stamp whenever
it is read and rebuilt from the records when the stamp does not match.
The files backend keeps today's layout — one JSON
file per record under `subjects/<type>/<id>.json` and a `subjects/index.json`
— so a file store stays readable by hand and diffable in git. The SQLite
backend keeps the whole record as JSON text in one table (stdlib `sqlite3`;
no new dependencies), so every record shape the files backend accepts reads
back identically. It also keeps an append-only change record of every save,
which `dd data changelog` renders as the readable markdown history the files
store gets from git for free (see depthdriver/data/changelog.py). Migration
between the two is `dd data migrate-store`.

The backends also hold the game's Working / Broken marks — one document
(schema `dd.status/1`), not subject records, so the seam gives it a face of
its own (`read_marks` / `write_marks`) instead of bending it into the record
shape. In the files backend the marks document is the readable `status.json`
beside the subjects folder, the file it has always been; in the SQLite
backend it is a document in the database, and every marks save appends to
the same change record, so the changelog covers marks too. Marks used to be
their own file store beside this seam; Vira folded them in on 2026-12-07
for one storage system (issue #193, overruling the assessment in #188). A
game whose marks still sit in a `status.json` beside a SQLite store has
them moved in — verified, the old file kept as a backup — the first time
the store opens (see `Store.migrate_marks`).

**The concurrency contract (issue #1947; Vira's ruling of 2026-12-13) is
stated in design/game-data.md §3.4 and enforced here and in `Store`.** In
short: the Studio, the MCP server and the CLI are separate processes on one
store, so every record carries a revision (`rev`, raised by one on every
save; a record written before revisions counts as 0). A save states the
revision its writer read, and the write lands only if the stored record
still stands at that revision — compared inside the files backend's
cross-process lock (the job registry's lock, shared with #1847's fix as
the issue suggested) and inside the SQLite write transaction. A record
that moved under its writer is merged by `Store` against the version the
writer read; only a field both writers changed refuses the save. Nothing
is ever silently overwritten, and temp files are unique per writer.

What does NOT live in either backend, in both cases: approved asset files and
lore source files (they sit under `subjects/<type>/<id>/` and
`subjects/lore/<id>.md` on disk), and generated artifacts (the export files,
the Build list, the GPU lock). Those stay files whichever backend a game picks.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from depthdriver.filelock import acquire_lock, release_lock

INDEX_SCHEMA = "dd.subjects.index/1"
LINKS_SCHEMA = "dd.subjects.links/1"
SQLITE_SCHEMA = "dd.store.sqlite/1"
DEFAULT_DB_NAME = "subjects.sqlite"


class RevisionConflict(ValueError):
    """A conditional write found its record at another revision.

    Raised by a backend when a write that stated the revision it read
    (the concurrency contract, above) finds the stored record moved.
    `Store` reads it as the race signal — re-read, re-merge, retry —
    and only a true same-field clash refuses the save itself."""

    def __init__(self, subject_id: str, expected: int, found: int) -> None:
        self.subject_id = subject_id
        self.expected = expected
        self.found = found
        super().__init__(f"subject {subject_id} is at revision {found}, not {expected}")


def _rev_of(doc: dict | None) -> int:
    """A stored record's revision: the `rev` its last save stamped, or 0
    for a record written before revisions existed (issue #1947)."""
    if not doc:
        return 0
    rev = doc.get("rev")
    return rev if isinstance(rev, int) and not isinstance(rev, bool) else 0


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, doc: dict, *, ensure_ascii: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # The temp name is unique to this writer (process + random suffix):
    # two processes writing the same file at once — the CLI beside the
    # MCP server, two studio requests — must never write into one shared
    # temp and replace the target with a blend (issue #1947). The
    # replace is atomic, so a reader sees a whole old or a whole new
    # document, never a torn one.
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:12]}.tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=ensure_ascii) + "\n", encoding="utf-8")
    tmp.replace(path)


def _tags_of(doc: dict) -> list:
    """A record's tags, as a list: the tags facet's value when it is a
    list, else none. (A record the store wrote always carries a list —
    the facet is list-shaped — so anything else is a hand-damaged record
    whose tags `dd check` names; the lookups treat it as untagged rather
    than guessing at a shape.)"""
    tags = (doc.get("facets") or {}).get("tags")
    return list(tags) if isinstance(tags, list) else []


def _row(doc: dict) -> dict:
    return {"id": doc["id"], "type": doc["type"], "name": doc["name"], "updated": doc["updated"],
            "tags": _tags_of(doc)}


def _edges_of(doc: dict) -> set[tuple[str, str, str]]:
    """The (from, rel, to) edges one record carries — the outbound half of
    the reverse-link index both backends keep. A link entry with no usable
    target names no edge (the record's own validation refuses such entries
    at save; a record read back from an older store may still hold one)."""
    edges: set[tuple[str, str, str]] = set()
    for link in doc.get("links") or []:
        if not isinstance(link, dict):
            continue
        to_id = link.get("id")
        if not isinstance(to_id, str) or not to_id:
            continue
        rel = link.get("rel")
        edges.add((doc["id"], rel if isinstance(rel, str) else "", to_id))
    return edges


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
                       ("review", "review changed")):
        if old.get(key) != new.get(key):
            lines.append(label)
    if old.get("exported_at") != new.get("exported_at") and new.get("exported_at"):
        lines.append("sent to the game")
    handled = {"name", "facets", "links", "dirty", "sections", "prompts", "chain", "review",
               "exported_at", "schema", "id", "type", "updated", "updated_by",
               "template_of", "draw_scale"}
    for key in sorted(set(old) | set(new)):
        if key not in handled and old.get(key) != new.get(key):
            lines.append(f"{key} changed")
    if not lines:
        lines.append("saved")
    if len(lines) > MAX_CHANGE_LINES:
        lines = lines[:MAX_CHANGE_LINES] + [f"and {len(lines) - MAX_CHANGE_LINES} more changes"]
    return lines


def _marks_rows(doc: dict | None) -> int:
    """How many mark rows a marks document holds (every scope but the schema line)."""
    if not doc:
        return 0
    return sum(len(v) for k, v in doc.items() if k != "schema" and isinstance(v, dict))


def _summarize_marks(old: dict | None, new: dict) -> list[str]:
    """Plain-words lines for what one marks save changed, from the two documents.

    The SQLite backend stores these in its change record, the way `_summarize`
    does for subject saves, so the changelog can say who marked what working,
    when — the history marks had no part of while they were their own store.
    """
    lines: list[str] = []
    old = old or {}
    for scope in sorted(set(old) | set(new)):
        if scope == "schema":
            continue
        orows, nrows = old.get(scope) or {}, new.get(scope) or {}
        for key in sorted(set(orows) | set(nrows)):
            orow, nrow = orows.get(key) or {}, nrows.get(key) or {}
            where = f"{scope}/{key}"
            ostate, nstate = orow.get("state"), nrow.get("state")
            if ostate != nstate:
                if nstate:
                    lines.append(f"{where} marked {nstate}" + (f" (was {ostate})" if ostate else ""))
                else:
                    lines.append(f"mark cleared on {where}")
            onotes, nnotes = orow.get("notes") or [], nrow.get("notes") or []
            if len(nnotes) > len(onotes):
                lines.append(f"note added on {where}")
            elif len(nnotes) < len(onotes):
                lines.append(f"note deleted on {where}")
            elif onotes != nnotes:
                lines.append(f"notes changed on {where}")
    if not lines:
        lines.append("saved")
    if len(lines) > MAX_CHANGE_LINES:
        lines = lines[:MAX_CHANGE_LINES] + [f"and {len(lines) - MAX_CHANGE_LINES} more changes"]
    return lines


def _marks_by(old: dict | None, new: dict) -> str | None:
    """Who made a marks change, where a changed row says so (its `by`, or a note's)."""
    old = old or {}
    for scope in sorted(set(old) | set(new)):
        if scope == "schema":
            continue
        orows, nrows = old.get(scope) or {}, new.get(scope) or {}
        for key in sorted(set(orows) | set(nrows)):
            nrow = nrows.get(key) or {}
            if (orows.get(key) or {}) == nrow:
                continue
            if nrow.get("by"):
                return nrow["by"]
            for note in reversed(nrow.get("notes") or []):
                if note.get("by"):
                    return note["by"]
    return None


class FilesBackend:
    """Today's store: one JSON record per subject plus `index.json`.

    Two derived structures ride along, both pure functions of the records:
    the index rows are cached in process (invalidated by the index file's
    own stamp, so a warm `read` is one record file and no parse), and the
    reverse-link index stands in `links.json`, stamped with the digest of
    the index rows it was derived from and rebuilt from the records
    whenever that stamp does not match — so `linked_ids` answers inbound
    links from the index instead of reading every record in the store.
    """

    kind = "files"

    def __init__(self, subjects: Path) -> None:
        self.subjects = Path(subjects)
        self._lock = threading.RLock()
        self._rows_cache: tuple | None = None
        self._links_cache: tuple | None = None
        self._links_file_stamp: str | None = None

    def close(self) -> None:
        """Nothing is held open; present so a caller can close either backend
        the same way (the smoke runner closing a scratch game's store)."""

    def _index_path(self) -> Path:
        return self.subjects / "index.json"

    def _path(self, type_name: str, subject_id: str) -> Path:
        return self.subjects / type_name / f"{subject_id}.json"

    @contextlib.contextmanager
    def _locked(self):
        """The cross-process write lock: one writer at a time, machine-wide.

        The lock file (`subjects.lock`) sits beside the subjects folder,
        next to `status.json` and the SQLite database, and the lock itself
        is the foundation file lock (depthdriver.filelock) — the one
        machine-level coordinator issue #1947 names for both the store
        and the job registry. It covers
        the record-plus-index write as one section, so two processes can
        never interleave a record write with another's index rewrite and
        drop each other's rows. A writer that cannot get the lock inside
        the registry's 30 seconds is refused in plain words rather than
        left hanging."""
        path = self.subjects.parent / (self.subjects.name + ".lock")
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "a+b")
        try:
            try:
                acquire_lock(fh)
            except TimeoutError:
                raise ValueError("the subject store is locked by another writer and did not "
                                 "free up in 30 seconds; try the save again") from None
            try:
                yield
            finally:
                release_lock(fh)
        finally:
            fh.close()

    def _stored(self, type_name: str, subject_id: str) -> dict | None:
        """The record as stored, read from its file directly.

        The read never goes through the index: a write's revision check
        must not trip the index derivation's own refusals, because the
        write's standing order is the record file first and the index
        derivation's judgement after (issue #1264). A record whose file
        sits under another type's folder (a drift the store's checks
        name elsewhere) is still found, by its id."""
        path = self._path(type_name, subject_id)
        if path.is_file():
            return _read(path)
        if self.subjects.is_dir():
            for other in sorted(self.subjects.glob(f"*/{subject_id}.json")):
                return _read(other)
        return None

    def _check_rev(self, doc: dict, expect_rev: int) -> None:
        """Refuse a conditional write whose record moved (issue #1947).

        The caller holds the write lock, so the revision read here is the
        revision the write lands on: no other writer can slip between
        the comparison and the write it guards."""
        found = _rev_of(self._stored(doc["type"], doc["id"]))
        if found != expect_rev:
            raise RevisionConflict(doc["id"], expect_rev, found)

    def read_for_save(self, doc: dict) -> dict | None:
        """The stored version a save reconciles against (issue #1947):
        the record file itself, never the index — see `_stored`."""
        return self._stored(doc["type"], doc["id"])

    def _rows_from_records(self) -> list[dict]:
        """Rows read from the record files when the index is not there.

        A game can hold ``subjects/<type>/<id>.json`` before anyone has
        written ``index.json`` (issue #926). Those records are the store.
        The index, once written, stays the list a read uses.

        A file that is not a subject record, or whose id, type, or name
        does not match the path it sits at, is named and refused. Skipping
        it would let the next save write an index that never mentions the
        file, and every later read would trust that index (issue #1264).
        """
        rows = []
        problems = []
        if not self.subjects.is_dir():
            return rows
        for path in sorted(self.subjects.glob("*/*.json")):
            doc = _read(path)
            rel = f"{path.parent.name}/{path.name}"
            if not isinstance(doc, dict):
                problems.append(f"{rel} is not a subject record")
                continue
            if doc.get("id") != path.stem or doc.get("type") != path.parent.name:
                problems.append(
                    f"{rel} says id {doc.get('id')!r} and type {doc.get('type')!r}, "
                    f"but it sits at {path.parent.name}/{path.stem}")
                continue
            if not isinstance(doc.get("name"), str) or not doc["name"]:
                problems.append(f"{rel} has no name")
                continue
            updated = doc.get("updated") if isinstance(doc.get("updated"), str) else ""
            rows.append({"id": doc["id"], "type": doc["type"], "name": doc["name"], "updated": updated,
                         "tags": _tags_of(doc)})
        if problems:
            raise ValueError(
                "these subject files do not match their paths, so no index was written: "
                + "; ".join(problems))
        rows.sort(key=lambda r: r["id"])
        return rows

    def load_index(self) -> dict:
        path = self._index_path()
        if not path.is_file():
            return {"schema": INDEX_SCHEMA, "subjects": self._rows_from_records()}
        doc = _read(path)
        if doc.get("schema") != INDEX_SCHEMA or not isinstance(doc.get("subjects"), list):
            raise ValueError(f"invalid subject index: {path}")
        return doc

    def index_problems(self) -> list[str]:
        """The written index against the record files, compared whole.

        `index.json` is a derived copy of each record's id, type, name and
        updated stamp, but reads trust it — so a hand edit or a git merge
        that changes a record file leaves the index stale in silence:
        listings, `find` and the export index show the old name, and no
        surface compared the two (issue #1957). This sweep names every
        disagreement, in plain words: an index row whose name, type or
        updated stamp differs from its record file; a row with no record
        file behind it; a record file with no row; two rows or two files
        claiming one id; a record whose own id or type disagrees with the
        path it sits at; a record file that cannot be read. It never
        raises — a store too damaged to compare is named, not crashed on.

        An absent index is not drift: it is rebuilt from the records (see
        `load_index`), so only the duplicate-file disagreement can stand
        then, and only that is named.
        """
        problems: list[str] = []
        # The record files, by id: id -> [(folder, path, doc or None)].
        files: dict[str, list[tuple[str, Path, dict | None]]] = {}
        if self.subjects.is_dir():
            for path in sorted(self.subjects.glob("*/*.json")):
                folder, sid = path.parent.name, path.stem
                doc: dict | None = None
                try:
                    read = _read(path)
                except (ValueError, OSError) as exc:
                    problems.append(f"subjects/{folder}/{path.name} cannot be read ({exc}), "
                                    f"so the index cannot be checked against it")
                else:
                    if isinstance(read, dict):
                        doc = read
                    else:
                        problems.append(f"subjects/{folder}/{path.name} is not a subject record, "
                                        f"so the index cannot be checked against it")
                files.setdefault(sid, []).append((folder, path, doc))
        for sid, entries in files.items():
            if len(entries) > 1:
                places = " and ".join(f"subjects/{folder}/{path.name}" for folder, path, _ in entries)
                problems.append(f"two record files claim subject {sid}: {places} — "
                                f"one id stands in exactly one file")
            for folder, path, doc in entries:
                if doc is not None and (doc.get("id") != sid or doc.get("type") != folder):
                    problems.append(f"subjects/{folder}/{path.name} says id {doc.get('id')!r} and "
                                    f"type {doc.get('type')!r}, but it sits at {folder}/{sid}")
        if not self._index_path().is_file():
            return problems
        try:
            rows = self.load_index()["subjects"]
        except (ValueError, OSError) as exc:
            return problems + [f"the subjects index cannot be read ({exc}), "
                               f"so it cannot be checked against the record files"]
        by_id: dict[str, dict] = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                problems.append("the subjects index holds a row with no id")
                continue
            if row["id"] in by_id:
                problems.append(f"the subjects index holds two rows for subject {row['id']}")
            by_id[row["id"]] = row
        for sid, row in by_id.items():
            entries = files.get(sid) or []
            if not entries:
                problems.append(f"the subjects index lists {sid} as a {row.get('type')}, "
                                f"but no record file stands at subjects/{row.get('type')}/{sid}.json")
                continue
            named = [entry for entry in entries if entry[0] == row.get("type")]
            folder, _path_, doc = named[0] if named else entries[0]
            if doc is None:
                continue  # the unreadable file is already named above
            for field in ("name", "type", "updated"):
                theirs = doc.get(field)
                if field == "updated" and not isinstance(theirs, str):
                    theirs = ""  # a record with no stamp reads as unstamped, as in _rows_from_records
                if row.get(field) != theirs:
                    problems.append(f"the subjects index says {sid}'s {field} is {row.get(field)!r}, "
                                    f"but subjects/{folder}/{sid}.json says {theirs!r} — "
                                    f"reads trust the index, so the stale {field} is what listings show")
        for sid, entries in files.items():
            if sid not in by_id:
                for folder, path, _doc in entries:
                    problems.append(f"subjects/{folder}/{path.name} has no row in the subjects index — "
                                    f"reads trust the index, so {sid} is invisible to listings")
        return problems

    def _index_stamp(self) -> tuple:
        """A token naming the index's standing state, cheap to recompute:
        the index file's mtime and size, or — before any index has been
        written — the record files' own stamps, the state the rows are
        derived from in that case. The caches below key on it, so a
        change made by anyone (this backend, another process) is seen on
        the next read, and an unchanged store costs one stat per read."""
        path = self._index_path()
        try:
            stat = path.stat()
            return ("file", stat.st_mtime_ns, stat.st_size)
        except OSError:
            pass
        if not self.subjects.is_dir():
            return ("empty",)
        files = []
        for record in sorted(self.subjects.glob("*/*.json")):
            stat = record.stat()
            files.append((f"{record.parent.name}/{record.name}", stat.st_size, stat.st_mtime_ns))
        return ("records", tuple(files))

    def _cached_rows(self) -> list[dict]:
        """The index rows, parsed once per standing state of the index."""
        stamp = self._index_stamp()
        if self._rows_cache is None or self._rows_cache[0] != stamp:
            rows = self.load_index()["subjects"]
            self._rows_cache = (stamp, rows, {row["id"]: row for row in rows})
        return self._rows_cache[1]

    def rows(self) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._cached_rows()]

    def read(self, subject_id: str) -> dict | None:
        with self._lock:
            self._cached_rows()
            row = self._rows_cache[2].get(subject_id)
            if row is None:
                return None
            path = self._path(row["type"], subject_id)
            if path.is_file():
                return _read(path)
            return None

    # ---- the reverse-link index ------------------------------------------------
    def _links_path(self) -> Path:
        return self.subjects / "links.json"

    @staticmethod
    def _rows_digest(rows: list[dict]) -> str:
        """The stamp the derived links file carries: a digest of the index
        rows it was derived from. Every save in the tree restamps its
        record's `updated`, so the rows move with every record change,
        and a links file whose stamp differs from the rows it is read
        against was not derived from them — it is rebuilt from the
        records, never trusted."""
        canon = json.dumps([[r["id"], r["type"], r["name"], r["updated"]] for r in rows],
                           ensure_ascii=True, separators=(",", ":"))
        return hashlib.sha256(canon.encode("utf-8")).hexdigest()

    def _read_links_file(self) -> tuple[str, set[tuple[str, str, str]]] | None:
        """The (stamp, edges) the links file holds, when it is whole;
        None when it is absent or unreadable — the caller then rebuilds
        the edges from the records."""
        path = self._links_path()
        if not path.is_file():
            return None
        try:
            doc = _read(path)
        except (OSError, ValueError):
            return None
        if not isinstance(doc, dict) or doc.get("schema") != LINKS_SCHEMA \
                or not isinstance(doc.get("stamp"), str) \
                or not isinstance(doc.get("edges"), list):
            return None
        edges: set[tuple[str, str, str]] = set()
        for edge in doc["edges"]:
            if not isinstance(edge, list) or len(edge) != 3 \
                    or not all(isinstance(part, str) for part in edge):
                return None
            edges.add((edge[0], edge[1], edge[2]))
        return doc["stamp"], edges

    def _write_links_file(self, edges: set[tuple[str, str, str]], digest: str) -> None:
        _write(self._links_path(), {"schema": LINKS_SCHEMA, "stamp": digest,
                                    "edges": sorted(list(e) for e in edges)})
        self._links_file_stamp = digest

    def _rebuild_edges(self, rows: list[dict]) -> set[tuple[str, str, str]]:
        """The edges read straight from the record files — the one full
        read the index exists to retire, paid once per store state that
        lacks a valid links file, never once per save."""
        edges: set[tuple[str, str, str]] = set()
        for row in rows:
            path = self._path(row["type"], row["id"])
            if path.is_file():
                edges.update(_edges_of(_read(path)))
        return edges

    def _edges_for(self, rows: list[dict], digest: str) -> set[tuple[str, str, str]]:
        """The edges derived from `rows`: this backend's own state when it
        was derived from the same rows, else the links file when its
        stamp matches, else a rebuild from the records."""
        if self._links_cache is not None and self._links_cache[0] == digest:
            return self._links_cache[1]
        held = self._read_links_file()
        self._links_file_stamp = held[0] if held is not None else None
        if held is not None and held[0] == digest:
            return held[1]
        return self._rebuild_edges(rows)

    def _links(self) -> tuple[set, dict]:
        """Every (from, rel, to) edge the records carry, and the inbound
        map it answers from: to_id -> the ids that link to it. The state
        is kept against the digest of the rows it was derived from, so a
        save made by anyone moves the rows and retires the state."""
        rows = self._cached_rows()
        digest = self._rows_digest(rows)
        if self._links_cache is not None and self._links_cache[0] == digest:
            return self._links_cache[1], self._links_cache[2]
        edges = self._edges_for(rows, digest)
        inbound = self._inbound_of(edges)
        self._links_cache = (digest, edges, inbound)
        return edges, inbound

    def _before_digest(self) -> str | None:
        """The digest of the rows as they stand, when this backend already
        holds them; None when it does not. A write takes this before it
        writes, so the links maintenance can key the pre-write edges —
        but taking it must never fail a write the old order allowed, so a
        cold cache (whose derivation is the write's own later step, and
        may itself refuse) yields None and the maintenance rebuilds."""
        if self._rows_cache is not None and self._rows_cache[0] == self._index_stamp():
            return self._rows_digest(self._rows_cache[1])
        return None

    def _maintain_links(self, docs: list[dict], before_digest: str | None) -> None:
        """Fold written records into the links file, in the same operation
        as their record and index writes. The edges are taken as they
        stood for the rows before the write (`before_digest` — from this
        backend's state or the links file), each written record's outbound
        edges are replaced by the ones its new document carries, and the
        file is restamped for the rows the writes leave standing, so the
        next reader trusts it without a rebuild. When no valid pre-write
        edges stand anywhere, the edges are rebuilt from the records as
        they now stand — which already carry the writes, so no fold is
        needed on that path."""
        edges: set[tuple[str, str, str]] | None = None
        if before_digest is not None:
            if self._links_cache is not None and self._links_cache[0] == before_digest:
                edges = self._links_cache[1]
            else:
                held = self._read_links_file()
                self._links_file_stamp = held[0] if held is not None else None
                if held is not None and held[0] == before_digest:
                    edges = held[1]
        rows = self._cached_rows()
        digest = self._rows_digest(rows)
        if edges is None:
            edges = self._rebuild_edges(rows)
            if self._links_file_stamp != digest:
                self._write_links_file(edges, digest)
            self._links_cache = (digest, edges, self._inbound_of(edges))
            return
        changed = False
        for doc in docs:
            old = {e for e in edges if e[0] == doc["id"]}
            new = _edges_of(doc)
            if old != new:
                edges.difference_update(old)
                edges.update(new)
                changed = True
        if changed or self._links_file_stamp != digest:
            self._write_links_file(edges, digest)
        self._links_cache = (digest, edges, self._inbound_of(edges))

    @staticmethod
    def _inbound_of(edges: set[tuple[str, str, str]]) -> dict[str, set[str]]:
        inbound: dict[str, set[str]] = {}
        for from_id, _rel, to_id in edges:
            inbound.setdefault(to_id, set()).add(from_id)
        return inbound

    def inbound_ids(self, subject_id: str) -> set[str]:
        """Every subject linking to this one, from the reverse-link index
        — a lookup in the derived edges, never a scan of the records."""
        with self._lock:
            _edges, inbound = self._links()
            return set(inbound.get(subject_id, ()))
    def read_all(self) -> dict[str, dict]:
        """Every record in the store, by id, in one pass over the index:
        the index is read once and each record file once, where `read`
        re-reads the index for every record it is asked for. A record
        whose file is missing is absent, exactly as `read` returns None
        for it."""
        out: dict[str, dict] = {}
        for row in self.rows():
            path = self._path(row["type"], row["id"])
            if path.is_file():
                out[row["id"]] = _read(path)
        return out
    def _remove_other_copies(self, doc: dict) -> None:
        """Remove any other record file claiming this doc's id.

        A record whose type changed MOVES: the old type's file is removed
        in the same act as the new one is written, so one id never stands
        in two files (issue #1957). Each candidate is read before it is
        removed — a file that does not claim this id (a misplaced file,
        an unreadable one) is left standing for the index sweep to name,
        never deleted on a guess.
        """
        keep = self._path(doc["type"], doc["id"])
        if not self.subjects.is_dir():
            return
        for path in sorted(self.subjects.glob(f"*/{doc['id']}.json")):
            if path == keep:
                continue
            try:
                other = _read(path)
            except (ValueError, OSError):
                continue
            if isinstance(other, dict) and other.get("id") == doc["id"]:
                path.unlink(missing_ok=True)

    def ids_with_tag(self, tag: str) -> set[str]:
        """The ids carrying one tag, from the index rows — the rows this
        backend writes carry each record's tags, so no record is read.
        A row written before rows carried tags has no tags to read: its
        record is read to answer for it, the one fallback, so the answer
        is the records' own either way."""
        out: set[str] = set()
        for row in self.rows():
            tags = row.get("tags")
            if tags is None:
                doc = self.read(row["id"])
                tags = _tags_of(doc) if doc is not None else []
            if tag in tags:
                out.add(row["id"])
        return out

    def write(self, doc: dict, *, expect_rev: int | None = None) -> None:
        """Write one record and its index row, under the write lock.

        With `expect_rev` the write is the concurrency contract's
        conditional form (issue #1947): it lands only if the stored
        record still stands at that revision, compared inside the lock.
        Without it the write is unconditional, as direct callers (a
        migration's copy) have always had it. The reverse-link index is
        maintained inside the same section, from the digest taken
        before the write."""
        with self._locked():
            if expect_rev is not None:
                self._check_rev(doc, expect_rev)
            before = self._before_digest()
            _write(self._path(doc["type"], doc["id"]), doc)
            self._remove_other_copies(doc)
            index = self.load_index()
            rows = [r for r in index["subjects"] if r["id"] != doc["id"]]
            rows.append(_row(doc))
            rows.sort(key=lambda r: r["id"])
            index["subjects"] = rows
            _write(self._index_path(), index)
            self._maintain_links([doc], before)

    def write_many(self, docs: list[dict], *, expect_revs: list[int] | None = None) -> None:
        """Write many records with the subjects index written once.

        `write` re-reads and rewrites `index.json` for every record, so
        a batch save (an export run stamping many records, say) paid the
        whole index per record — quadratic bytes in the batch's size.
        Here the record files are written first and the index rows are
        merged in one read-modify-write: the same rows `write` would
        have left, from one index write. The whole batch is one lock
        section, and with `expect_revs` every record's revision is
        compared before any file is written, so a refused batch leaves
        no record written (issue #1947). The links file is maintained
        once for the batch, the same way. A record whose type changed
        moves, exactly as in `write`.
        """
        if not docs:
            return
        with self._locked():
            if expect_revs is not None:
                for doc, expect in zip(docs, expect_revs):
                    self._check_rev(doc, expect)
            before = self._before_digest()
            for doc in docs:
                _write(self._path(doc["type"], doc["id"]), doc)
            for doc in {doc["id"]: doc for doc in docs}.values():
                self._remove_other_copies(doc)
            index = self.load_index()
            rows = {r["id"]: r for r in index["subjects"]}
            for doc in docs:
                rows[doc["id"]] = _row(doc)
            index["subjects"] = [rows[k] for k in sorted(rows)]
            _write(self._index_path(), index)
            self._maintain_links(docs, before)

    def delete(self, subject_id: str, by: str | None = None) -> dict | None:
        """Take one subject's record out of the store, returning it as it
        stood (None when the store holds no such subject). The index row
        goes with the record file, so no later read can meet the subject
        again. The subject's folder — its art, its pool — is not the
        record and is left standing for the data layer to name."""
        for entry in self.rows():
            if entry["id"] != subject_id:
                continue
            path = self._path(entry["type"], subject_id)
            doc = _read(path) if path.is_file() else None
            if path.is_file():
                path.unlink()
            index = self.load_index()
            index["subjects"] = [r for r in index["subjects"]
                                 if r["id"] != subject_id]
            _write(self._index_path(), index)
            return doc
        return None

    def changes(self) -> list[dict]:
        raise ValueError("the files store keeps no change record: its history is the git "
                         "history of its record files, which is the readable changelog")

    # ---- marks -------------------------------------------------------------------
    @property
    def marks_path(self) -> Path:
        """The marks document's home in a file store: `status.json` beside the
        subjects folder — the same readable file it has always been, now
        reached through the seam instead of beside it."""
        return self.subjects.parent / "status.json"

    def read_marks(self) -> dict | None:
        if not self.marks_path.is_file():
            return None
        return _read(self.marks_path)

    def write_marks(self, doc: dict) -> None:
        _write(self.marks_path, doc, ensure_ascii=False)

    def has_marks(self) -> bool:
        return _marks_rows(self.read_marks()) > 0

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
    default isolation), so the CLI and the studio can share a store. The
    same transaction also maintains a `links` table — the reverse-link
    index (from_id, rel, to_id) — so inbound links answer from an index
    lookup instead of a read of every record.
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
            # A second process's write transaction makes this one wait
            # (up to 5 s) instead of failing with "database is locked":
            # the wait is what lets the writer reach the revision check
            # inside its own transaction and be refused or merged on the
            # contract's terms, not on a lock error (issue #1947).
            con.execute("PRAGMA busy_timeout = 5000")
            con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS subjects ("
                        "id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,"
                        " updated TEXT NOT NULL, doc TEXT NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS changes ("
                        "seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,"
                        " subject TEXT NOT NULL, type TEXT NOT NULL, name TEXT NOT NULL,"
                        " by_name TEXT, lines TEXT NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS docs ("
                        "name TEXT PRIMARY KEY, doc TEXT NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS links ("
                        "from_id TEXT NOT NULL, rel TEXT NOT NULL, to_id TEXT NOT NULL,"
                        " PRIMARY KEY (from_id, rel, to_id))")
            con.execute("CREATE INDEX IF NOT EXISTS links_to_id ON links (to_id)")
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)", (SQLITE_SCHEMA,))
            con.commit()
            row = con.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            if row is None or row[0] != SQLITE_SCHEMA:
                con.close()
                raise ValueError(f"unsupported store database {self.db_path}: schema {row[0] if row else None!r}")
            if con.execute("SELECT value FROM meta WHERE key = 'links_built'").fetchone() is None:
                # A database written before the reverse-link index existed
                # has the table but no rows in it: derive the edges from
                # the standing records once, in one transaction, so
                # `linked_ids` answers whole from the first read. A fresh
                # database has no records; the same build costs nothing.
                # From here the saves maintain the table (see _write_doc).
                with con:
                    con.execute("DELETE FROM links")
                    for _sid, doc_text in con.execute("SELECT id, doc FROM subjects").fetchall():
                        con.executemany(
                            "INSERT OR IGNORE INTO links (from_id, rel, to_id) VALUES (?, ?, ?)",
                            sorted(_edges_of(json.loads(doc_text))))
                    con.execute("INSERT INTO meta (key, value) VALUES ('links_built', '1')")
            # The derived tag table (issue #1962): one row per (subject,
            # tag), so a lookup by tag reads only the tagged records
            # instead of every document. `write` maintains it in the same
            # transaction as the record; a database written before the
            # table existed is derived from its documents once, here, and
            # the meta marker says the derivation stands.
            con.execute("CREATE TABLE IF NOT EXISTS subject_tags ("
                        "subject_id TEXT NOT NULL, tag TEXT NOT NULL, pos INTEGER NOT NULL,"
                        " PRIMARY KEY (subject_id, tag))")
            con.execute("CREATE INDEX IF NOT EXISTS subject_tags_by_tag ON subject_tags (tag)")
            con.execute("CREATE INDEX IF NOT EXISTS subjects_by_lower_name ON subjects (lower(name))")
            marker = con.execute("SELECT value FROM meta WHERE key = 'subject_tags'").fetchone()
            if marker is None:
                with con:
                    con.execute("DELETE FROM subject_tags")
                    for (text,) in con.execute("SELECT doc FROM subjects").fetchall():
                        doc = json.loads(text)
                        con.executemany(
                            "INSERT OR IGNORE INTO subject_tags (subject_id, tag, pos) VALUES (?, ?, ?)",
                            [(doc["id"], tag, pos) for pos, tag in enumerate(_tags_of(doc))])
                    con.execute("INSERT INTO meta (key, value) VALUES ('subject_tags', 'derived')")
            self._con = con
        return self._con

    def rows(self) -> list[dict]:
        if not self.db_path.is_file():
            return []
        with self._lock:
            con = self._connect()
            found = con.execute(
                "SELECT id, type, name, updated FROM subjects ORDER BY id").fetchall()
            tag_rows = con.execute(
                "SELECT subject_id, tag FROM subject_tags ORDER BY subject_id, pos").fetchall()
        tags: dict[str, list] = {}
        for subject_id, tag in tag_rows:
            tags.setdefault(subject_id, []).append(tag)
        return [{"id": r[0], "type": r[1], "name": r[2], "updated": r[3],
                 "tags": tags.get(r[0], [])} for r in found]

    def read(self, subject_id: str) -> dict | None:
        if not self.db_path.is_file():
            return None
        with self._lock:
            row = self._connect().execute(
                "SELECT doc FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def read_for_save(self, doc: dict) -> dict | None:
        """The stored version a save reconciles against (issue #1947):
        the record row itself, read directly — the seam's own read, not
        the public one, the way the files backend reads its record file
        rather than going through its public read. A save's measured
        reads stay the caller's own: the reconcile's look at the stored
        record is part of the write, not a read the store makes of
        itself (issue #1956's count)."""
        if not self.db_path.is_file():
            return None
        with self._lock:
            row = self._connect().execute(
                "SELECT doc FROM subjects WHERE id = ?", (doc["id"],)).fetchone()
        return json.loads(row[0]) if row else None

    def read_all(self) -> dict[str, dict]:
        """Every record in the store, by id, in one SELECT: the whole
        table's documents in a single query, where `read` pays one point
        query per record."""
        if not self.db_path.is_file():
            return {}
        with self._lock:
            found = self._connect().execute(
                "SELECT id, doc FROM subjects ORDER BY id").fetchall()
        return {r[0]: json.loads(r[1]) for r in found}

    def ids_with_tag(self, tag: str) -> set[str]:
        """The ids carrying one tag, from the derived tag table — the
        index on `tag` answers it, and no document is read."""
        if not self.db_path.is_file():
            return set()
        with self._lock:
            found = self._connect().execute(
                "SELECT subject_id FROM subject_tags WHERE tag = ?", (tag,)).fetchall()
        return {r[0] for r in found}

    def write(self, doc: dict, *, expect_rev: int | None = None) -> None:
        with self._lock, self._connect() as con:
            # BEGIN IMMEDIATE takes the database's write lock up front,
            # so the revision comparison and the update it guards are
            # one section: no other process's write can land between
            # them (issue #1947).
            con.execute("BEGIN IMMEDIATE")
            self._write_doc(con, doc, expect_rev)

    def write_many(self, docs: list[dict], *, expect_revs: list[int] | None = None) -> None:
        """Write many records in one transaction: the batch form of
        `write`, for a save that stamps many records at once (an export
        run). Each record still gets its own change-record entry, in the
        same transaction, so a record and its history never disagree.
        With `expect_revs` every record's revision is compared inside
        the transaction, and one mismatch rolls the whole batch back —
        a refused batch leaves no record written (issue #1947)."""
        if not docs:
            return
        with self._lock, self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            for i, doc in enumerate(docs):
                self._write_doc(con, doc, None if expect_revs is None else expect_revs[i])

    def delete(self, subject_id: str, by: str | None = None) -> dict | None:
        """Take one subject's row out of the store, returning the record
        as it stood (None when the store holds no such subject). The
        removal lands in the change record in the same transaction, as a
        `removed` line under the remover's name — the history is
        append-only, so a removal is a fact recorded, never a row
        quietly vanished from the past."""
        if not self.db_path.is_file():
            return None
        with self._lock, self._connect() as con:
            row = con.execute("SELECT doc FROM subjects WHERE id = ?",
                              (subject_id,)).fetchone()
            if row is None:
                return None
            doc = json.loads(row[0])
            con.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
            at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            con.execute("INSERT INTO changes (at, subject, type, name, by_name, lines)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        (at, doc["id"], doc["type"], doc["name"],
                         by or None, json.dumps(["removed"])))
        return doc

    @staticmethod
    def _write_doc(con: sqlite3.Connection, doc: dict, expect_rev: int | None = None) -> None:
        row = con.execute("SELECT doc FROM subjects WHERE id = ?", (doc["id"],)).fetchone()
        old = json.loads(row[0]) if row else None
        if expect_rev is not None:
            # The contract's revision check, inside the update's own
            # transaction (issue #1947): the save lands only on the
            # revision its writer read.
            found = _rev_of(old)
            if found != expect_rev:
                raise RevisionConflict(doc["id"], expect_rev, found)
        con.execute("INSERT INTO subjects (id, type, name, updated, doc) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET type = excluded.type, name = excluded.name,"
                    " updated = excluded.updated, doc = excluded.doc",
                    (doc["id"], doc["type"], doc["name"], doc["updated"],
                     json.dumps(doc, indent=2) + "\n"))
        # The record's derived tag rows, replaced in the same
        # transaction, so the tag table can never disagree with the
        # record it was derived from (issue #1962).
        con.execute("DELETE FROM subject_tags WHERE subject_id = ?", (doc["id"],))
        con.executemany("INSERT OR IGNORE INTO subject_tags (subject_id, tag, pos) VALUES (?, ?, ?)",
                        [(doc["id"], tag, pos) for pos, tag in enumerate(_tags_of(doc))])
        # The append-only change record, in the same transaction: a save
        # and its history can never disagree, and nothing ever rewrites
        # or deletes a row here (roll-up state lives in meta, apart).
        con.execute("INSERT INTO changes (at, subject, type, name, by_name, lines)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (doc["updated"], doc["id"], doc["type"], doc["name"],
                     doc.get("updated_by") or None, json.dumps(_summarize(old, doc))))
        # The reverse-link index, in the same transaction: this record's
        # outbound edges are replaced by the ones the new document
        # carries, so inbound links answer from the links table instead
        # of a read of every record.
        con.execute("DELETE FROM links WHERE from_id = ?", (doc["id"],))
        con.executemany("INSERT OR IGNORE INTO links (from_id, rel, to_id) VALUES (?, ?, ?)",
                        sorted(_edges_of(doc)))

    def inbound_ids(self, subject_id: str) -> set[str]:
        """Every subject linking to this one, from the links table the
        saves maintain — an index lookup, never a scan of the records."""
        if not self.db_path.is_file():
            return set()
        with self._lock:
            found = self._connect().execute(
                "SELECT from_id FROM links WHERE to_id = ?", (subject_id,)).fetchall()
        return {r[0] for r in found}

    # ---- marks -------------------------------------------------------------------
    def read_marks(self) -> dict | None:
        if not self.db_path.is_file():
            return None
        with self._lock:
            row = self._connect().execute(
                "SELECT doc FROM docs WHERE name = 'marks'").fetchone()
        return json.loads(row[0]) if row else None

    def write_marks(self, doc: dict) -> None:
        """Store the marks document, with a change-record entry in the same
        transaction — the marks get the store's history, so `dd data
        changelog` covers who marked what, when."""
        with self._lock, self._connect() as con:
            row = con.execute("SELECT doc FROM docs WHERE name = 'marks'").fetchone()
            old = json.loads(row[0]) if row else None
            con.execute("INSERT INTO docs (name, doc) VALUES ('marks', ?) "
                        "ON CONFLICT(name) DO UPDATE SET doc = excluded.doc",
                        (json.dumps(doc, indent=2) + "\n",))
            at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            con.execute("INSERT INTO changes (at, subject, type, name, by_name, lines)"
                        " VALUES (?, 'marks', 'marks', 'Marks', ?, ?)",
                        (at, _marks_by(old, doc), json.dumps(_summarize_marks(old, doc))))

    def has_marks(self) -> bool:
        return _marks_rows(self.read_marks()) > 0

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

    def _change_years(self) -> set[int]:
        """The years the change record touches, from the `at` stamps alone:
        the same set `changes()` would give, without decoding every row's
        lines to read four characters of each stamp (`at` is NOT NULL, and
        the digit filter below is the one the full decode applied)."""
        if not self.db_path.is_file():
            return set()
        with self._lock:
            found = self._connect().execute(
                "SELECT DISTINCT substr(at, 1, 4) FROM changes").fetchall()
        return {int(r[0]) for r in found if r[0].isdigit()}

    def roll_up(self, keep_months: int, today) -> list[int]:
        """Roll every year that ended at least `keep_months` ago into its archive.

        Only the roll-up state advances — the change record itself is
        append-only and untouched. Returns the years newly rolled.
        """
        years = self._change_years()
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
        """Any subject at all — asked of the table directly instead of
        building every subject's row dict to answer it."""
        if not self.db_path.is_file():
            return False
        with self._lock:
            row = self._connect().execute("SELECT 1 FROM subjects LIMIT 1").fetchone()
        return row is not None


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
    migration never silently merges two stores — and when the source's
    index disagrees with its record files (the files backend's sweep,
    issue #1957), since a copy reads through the index. The source is
    only read.
    """
    if target.has_data():
        raise ValueError("the target store already has subjects in it; refusing to merge two stores. "
                         "Move the target's data away first, or pick an empty target.")
    sweep = getattr(source, "index_problems", None)
    if sweep is not None:
        problems = sweep()
        if problems:
            raise ValueError("the source store's index disagrees with its record files, and a copy "
                             "reads through the index — it would drop or misname records silently: "
                             + "; ".join(problems))
    count = 0
    for row in source.rows():
        doc = source.read(row["id"])
        if doc is None:
            raise ValueError(f"the source store lists {row['id']} but holds no record for it")
        target.write(doc)
        count += 1
    return count
