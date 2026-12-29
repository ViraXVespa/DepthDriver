"""Subject store: records, an index, dirty flags, links, export, the GPU lock,
and the game's Working / Broken marks document (behind the same backend).

Persistence lives behind a backend (depthdriver/core/backends.py): the files
backend keeps one JSON record per subject in <content>/subjects (committed),
the SQLite backend keeps them in one database file beside it. A game picks
with `[storage]` in depthdriver.toml; a new store starts on SQLite, and an
existing file store keeps being served from its files until the game opts in
or migrates (`dd data migrate-store`). Scratch (generated pictures, reviews,
job state) lives under the wip folder (gitignored). Simulate mode uses a
separate Layout under wip/_sim so nothing simulated reaches the real records
or the game's export folder.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from depthdriver.config.host import who
from depthdriver.config.load import Game
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.backends import (INDEX_SCHEMA, RevisionConflict, _marks_rows, _read,
                                       _rev_of, _write, make_backend)
from depthdriver.grammar import now, slug

SCHEMA = "dd.subject/1"
EXPORT_SCHEMA = "dd.export/1"
EXPORT_INDEX_SCHEMA = "dd.export.index/1"
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


@dataclass
class Layout:
    subjects: Path
    wip: Path
    export: Path
    lock: Path
    status: Path        # the marks document's file home: the files backend's status.json,
                        # and the place a pre-unification game's marks are moved in from
    build: Path         # the generated Build list
    skills: Path        # the generated agent skills (issue #1802)

    @classmethod
    def real(cls, game: Game) -> "Layout":
        return cls(game.content / "subjects", game.wip, game.export_dir, game.lock_file,
                   game.content / "status.json", game.content / "BUILD.md",
                   game.content / "SKILLS.md")

    @classmethod
    def sim(cls, game: Game) -> "Layout":
        root = game.wip / "_sim"
        return cls(root / "subjects", root / "wip", root / "export", root / "wip" / "_studio" / "lock.json",
                   root / "status.json", root / "BUILD.md", root / "SKILLS.md")


def _json_copy(value):
    """A deep copy of a JSON-shaped value — a record and everything in it.

    Records are JSON by construction (dicts, lists, scalars), so the copy
    walks those and returns anything else as it stands. `copy.deepcopy`'s
    general machinery (the memo, the class dispatch) costs several times
    this per record, and a snapshot hands out a copy per read, so the
    difference is the pass's whole margin on the SQLite backend.
    """
    if isinstance(value, dict):
        return {key: _json_copy(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_copy(item) for item in value]
    return value


def _same_bytes(a: Path, b: Path) -> bool:
    """Whether two standing files hold the same bytes — the keep
    fold's name-clash test, the same digest comparison the run
    backends make when a landed file meets an existing one."""
    def digest(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    return a.stat().st_size == b.stat().st_size and digest(a) == digest(b)


def _dig(doc: dict, dotted: str) -> object:
    node: object = doc
    for part in dotted.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


# The fields a save manages itself, never a merge question (issue #1947):
# the revision is the save's own bookkeeping, `updated` is stamped at
# write time, and the sign-off field carries the later writer's name
# when they signed their edit (the _sign rule) — the other writer's
# signature stands when the later writer signed nothing new. The
# creation pair (`created`, `created_by`, issue #2547) is the same
# shape pointed the other way: stamped once by create, and a merge
# carries the stored stamp — a later save never moves a record's
# creation.
_SYSTEM_FIELDS = ("rev", "updated", "updated_by", "created", "created_by")


def _merge_lists(base: list, mine: list, theirs: list) -> list:
    """Merge two edits of one list as sets of entries (issue #1947).

    An entry one side removed and the other left alone is removed; an
    entry either side added is kept; the standing entries keep the
    base's order, then the first writer's additions, then the second's.
    An entry one side *changed* is a removal plus an addition under this
    rule, so both versions stand rather than one silently winning."""
    def canon(value: object) -> str:
        return json.dumps(value, sort_keys=True, default=str)

    base_keys = {canon(v) for v in base}
    mine_keys = {canon(v) for v in mine}
    theirs_keys = {canon(v) for v in theirs}
    out: list = []
    seen: set[str] = set()
    for value in base:
        key = canon(value)
        if key in mine_keys and key in theirs_keys and key not in seen:
            out.append(_json_copy(value))
            seen.add(key)
    for side in (mine, theirs):
        for value in side:
            key = canon(value)
            if key not in base_keys and key not in seen:
                out.append(_json_copy(value))
                seen.add(key)
    return out


def _merge3(base, mine, theirs, path: str = "") -> tuple[object, list[str]]:
    """Three-way merge of two edits made from one read (issue #1947).

    Returns (merged, conflicts): the merged value, and the dotted field
    paths both sides changed to different values. Objects merge field
    by field; lists merge as sets of entries (`_merge_lists`); anything
    else is one field — the side that changed it wins, and both sides
    changing it to different values is a conflict. A field one side
    deleted and the other changed is a conflict too: deleting is a
    change, and neither may silently win."""
    if mine == theirs:
        return _json_copy(mine), []
    if mine == base:
        return _json_copy(theirs), []
    if theirs == base:
        return _json_copy(mine), []
    if isinstance(base, dict) and isinstance(mine, dict) and isinstance(theirs, dict):
        out: dict = {}
        conflicts: list[str] = []
        for key in sorted(set(base) | set(mine) | set(theirs)):
            sub = f"{path}.{key}" if path else key
            in_b, in_m, in_t = key in base, key in mine, key in theirs
            if in_b and in_m and in_t:
                value, clash = _merge3(base[key], mine[key], theirs[key], sub)
                if clash:
                    conflicts.extend(clash)
                else:
                    out[key] = value
            elif in_m and in_t:
                # Added by both writers: the same value is one addition;
                # two objects merge against an empty base; anything else
                # is both sides changing one new field differently.
                if mine[key] == theirs[key]:
                    out[key] = _json_copy(mine[key])
                elif isinstance(mine[key], dict) and isinstance(theirs[key], dict):
                    value, clash = _merge3({}, mine[key], theirs[key], sub)
                    if clash:
                        conflicts.extend(clash)
                    else:
                        out[key] = value
                else:
                    conflicts.append(sub)
            elif in_b and in_m:
                # The other writer deleted it: my unchanged copy follows
                # the deletion; my edit against their deletion clashes.
                if mine[key] != base[key]:
                    conflicts.append(sub)
            elif in_b and in_t:
                if theirs[key] != base[key]:
                    conflicts.append(sub)
            elif in_m:
                out[key] = _json_copy(mine[key])
            elif in_t:
                out[key] = _json_copy(theirs[key])
            # In the base only: both writers deleted it.
        return out, conflicts
    if isinstance(base, list) and isinstance(mine, list) and isinstance(theirs, list):
        return _merge_lists(base, mine, theirs), []
    return _json_copy(mine), [path or "<record>"]


def empty_refs() -> dict:
    """A record's reference pool before anything is in it: no pool entries,
    no selection rules, no subject-added slots, no sample source, no fills.

    The pool is the pictures a subject owns as references; the planned tree
    they are organised by is computed from the reference families, never
    stored (depthdriver.data.refs). The rules key carries the model's name,
    `ref_rules` — Situations are what the studio calls them; the data model
    says ref_rules (Vira's naming ruling on #726). `fills` is the record of
    generated gap fills (slice 4, #768): each names its family and slot, the
    picture it made when one survived the checks, and where it stands —
    proposed, approved into the pool, rejected, or an attempt the checks
    turned back. `design_changes` is the record of the subject's design
    changes (#1100): each names when, by whom, and what moved — the prose
    or the primary refs — so the pool entries that predate the change can
    carry the stamp. A fresh dict each call — records never share the lists."""
    return {"pool": [], "ref_rules": [], "slots": [], "sample": None, "fills": [],
            "design_changes": []}


def empty_voice() -> dict:
    """A record's voice block before anything is in it: no voice
    references, no selection rules, no design changes, no profile, no
    profile history.

    The block is the subject's voice as data (issue #1586, slice 4;
    depthdriver.data.voice): references are spans of ingested audio
    seated in named slots under families, with the pool's supersession
    marks; the profile is the voice's measured identity — centroid,
    scatter, the citations it was built from, the embedder that
    produced them — standing proposed until a person confirms it, and
    replaced profiles rest in `profile_history` with their
    supersession stamps. `design_changes` is the record of the voice's
    own design changes (a recast, a basis supersession, the design
    prose moving), against which current references carry their
    predates_design stamps. A fresh dict each call — records never
    share the lists."""
    return {"refs": [], "ref_rules": [], "design_changes": [], "profile": None,
            "profile_history": []}


class ProjectedRecord(dict):
    """A subject record with named streams left out — the data layer's
    read-time projection (`depthdriver.data.project_record`).

    A projection is a copy made for reading and feeding onward; the stored
    record is never touched. It must never reach `Store.save`: validation
    refills a record's missing sections and facets as empty, so saving a
    projection would not fail — it would silently replace the left-out
    streams' real data with empties. `save` refuses one on sight. The
    read's notes ride along as attributes: `excluded` names the streams
    that removed something, `absent` the ones that removed nothing on
    this record's type (no homes there, or the homes held nothing).
    """

    excluded: list[str]
    absent: list[str]


class Store:
    def __init__(self, game: Game, layout: Layout, backend=None) -> None:
        self.game = game
        self.lay = layout
        # The persistence backend: chosen from the game's [storage] config
        # unless a caller (a migration, a test) hands one in directly.
        self.backend = backend if backend is not None else make_backend(game, layout)
        # Snapshot state (see snapshot()): no snapshot open, nothing held.
        self._snap_open = False
        self._snap_raw: dict | None = None
        self._snap_loaded: dict = {}
        self._snap_failed = False
        # The versions save-path reads handed out, by subject id, as
        # (revision, copy) — the concurrency contract's merge base
        # (issue #1947; see _note_base and _reconcile).
        self._bases: dict[str, tuple[int, dict]] = {}

    def close(self) -> None:
        """Let the backend's resources go (the SQLite connection, today).
        A caller that deletes or rebuilds the store's folder — the smoke
        runner between scratch games — needs this on Windows."""
        close = getattr(self.backend, "close", None)
        if close is not None:
            close()

    def _note_base(self, doc: dict) -> None:
        """Remember the version a save-path read handed out (issue #1947).

        The concurrency contract's merge is computed against the version
        the writer read, so a read that feeds a save — `load` in either
        of its forms, the link-flag sweep's reads, and every landed save
        itself — notes its version here, keyed by the revision it
        carries. A listing or a report never does: only a writer's own
        read can be a merge base. A record too broken to name itself (a
        raw read of a record with no id) notes nothing — it can never be
        a merge base anyway."""
        subject_id = doc.get("id")
        if isinstance(subject_id, str):
            self._bases[subject_id] = (_rev_of(doc), _json_copy(doc))

    # ---- index -------------------------------------------------------------------
    def load_index(self) -> dict:
        return {"schema": INDEX_SCHEMA, "subjects": self.backend.rows()}

    def list_subjects(self) -> list[dict]:
        return list(self.load_index()["subjects"])

    def index_problems(self) -> list[str]:
        """The store's index against its records, named disagreement by
        disagreement — for a backend whose index is a separate artifact
        that can drift from the records (the files backend's `index.json`,
        issue #1957). A backend whose index rows are the records' own
        table (SQLite) cannot disagree with them and reports nothing."""
        sweep = getattr(self.backend, "index_problems", None)
        return sweep() if sweep is not None else []

    def exists(self, subject_id: str) -> bool:
        return self.backend.read(subject_id) is not None

    def ids_with_tag(self, tag: str) -> set[str]:
        """The ids carrying one tag, answered from the backend's tag
        index (the derived tag table on SQLite, the index rows on the
        files backend) — no record is loaded (issue #1962)."""
        return self.backend.ids_with_tag(tag)

    def changes(self) -> list[dict]:
        """The store's change record (SQLite backend only; the files backend
        refuses in plain words — its record files' git history is its record)."""
        return self.backend.changes()

    # ---- bulk reads & snapshots ---------------------------------------------------
    def read_all(self) -> dict[str, dict]:
        """Every record in the store, by id, read in one pass: one SELECT
        on the SQLite backend, one index read plus one read per record
        file on the files backend. A backend handed in directly that
        predates the bulk face is served by the per-record reads it has."""
        read_all = getattr(self.backend, "read_all", None)
        if read_all is not None:
            return read_all()
        out: dict[str, dict] = {}
        for row in self.backend.rows():
            doc = self.backend.read(row["id"])
            if doc is not None:
                out[row["id"]] = doc
        return out

    @contextmanager
    def snapshot(self):
        """Hold every record in memory for one read-only pass (issue #1960).

        Inside the `with`, `load` and `load_raw` serve from a single bulk
        read (`read_all`, taken lazily at the first record read) instead
        of one backend read per record per caller: a pass that sweeps the
        store fourteen times reads each record once. A record is
        validated once, at its first `load`; every hand-out is a copy, so
        no reader can change what another reader sees. The fill is lazy
        and degradable on purpose: if the bulk read itself fails (a record
        file that does not parse, an index that refuses), the snapshot
        steps aside and reads go to the backend as they always have, so a
        broken record is met at the same place and in the same words as
        without the snapshot. A save through this store also steps the
        snapshot aside — it is a read-only pass's tool, and a record
        written mid-pass must be read as written. Nesting is inert: the
        outer snapshot governs.
        """
        if self._snap_open:
            yield
            return
        self._snap_open = True
        self._snap_raw = None
        self._snap_loaded = {}
        self._snap_failed = False
        try:
            yield
        finally:
            self._snap_open = False
            self._snap_raw = None
            self._snap_loaded = {}
            self._snap_failed = False

    def _snapshot_docs(self) -> dict | None:
        """The snapshot's raw records, filled on first use; None when no
        snapshot is open or its bulk fill failed (the caller then reads
        through the backend, exactly as it would have anyway)."""
        if not self._snap_open or self._snap_failed:
            return None
        if self._snap_raw is None:
            try:
                self._snap_raw = self.read_all()
            except Exception:
                self._snap_failed = True
                return None
        return self._snap_raw

    # ---- marks ---------------------------------------------------------------------
    def load_marks(self) -> dict | None:
        """The game's marks document (dd.status/1 shape) as stored, or None when
        the game holds no marks document yet. A store whose marks still live in
        a pre-unification status.json has them moved in first (migrate_marks),
        so no reader has to know the move exists."""
        self._ensure_marks()
        return self.backend.read_marks()

    def save_marks(self, doc: dict) -> None:
        self.backend.write_marks(doc)

    def migrate_marks(self) -> list[str]:
        """Move a pre-unification `status.json`'s marks into the store.

        Marks used to be their own file beside the store. For a files store
        that file IS the marks home, so there is nothing to move; for a
        SQLite store the document is copied in, read back and compared
        before the original is renamed to a backup (`status.json.bak`) —
        preserved, never deleted. Runs once: afterwards the store holds the
        marks and the move finds nothing to do. Returns what moved, in
        plain words (empty when there was nothing to move).
        """
        return self._ensure_marks()

    def _ensure_marks(self) -> list[str]:
        if self.backend.kind == "files" or self.backend.read_marks() is not None:
            return []
        legacy = self.lay.status
        if not legacy.is_file():
            return []
        from depthdriver.config.schema import validate

        doc = _read(legacy)
        problems = validate(doc, "status")
        if problems:  # a damaged file is reported, never moved or renamed
            raise ValueError("status.json: " + "; ".join(problems[:3]))
        self.backend.write_marks(doc)
        if self.backend.read_marks() != doc:
            raise ValueError("the marks did not survive the move into the store; "
                             "status.json is untouched")
        backup = legacy.with_name(legacy.name + ".bak")
        n = 2
        while backup.exists():
            backup = legacy.with_name(f"{legacy.name}.bak-{n}")
            n += 1
        try:
            legacy.replace(backup)
        except FileNotFoundError:
            pass  # another opener moved it first; the stored copy is verified identical
        return [f"moved {_marks_rows(doc)} mark row(s) and their notes from status.json "
                f"into the {self.backend.kind} store; the old file is kept at {backup.name}"]

    # ---- records ------------------------------------------------------------------
    def blank(self, type_name: str, subject_id: str, name: str) -> dict:
        spec = self.game.types[type_name]
        # A type may declare the scale exemption itself ("exempt"): a
        # blank subject inherits it as data, never as an int() crash.
        declared_scale = spec.get("draw_scale")
        return {
            "schema": SCHEMA, "id": subject_id, "type": type_name, "name": name, "template_of": None,
            # The project this record's design belongs to (#1244): a store
            # can hold one character's records for several projects, and a
            # name alone does not say whose design a record is. A fresh
            # record is stamped with the store's own project — the game's
            # fixed id (#1959), written once at setup, so renaming the
            # project never moves the stamp (a game that carries no id
            # yet stamps its display name, the identity it has always
            # used) — and a record filed for another project says so
            # through the data layer's `project` set path. A record
            # written before the field existed carries none: unstated,
            # never an error (see validate).
            "project": self.game.project_id,
            "draw_scale": declared_scale if declared_scale == "exempt" else int(declared_scale or 1),
            "prompts": {"detail": "", "steps": {}},
            "links": [], "pair_records": [], "pictures": {}, "dirty": {"hard": [], "soft": []},
            "sections": {s: {"data": {}} for s in self.game.steps(type_name)},
            "facets": {f["id"]: ([] if f.get("kind") == "list" else {})
                       for f in spec.get("facets") or []},
            "refs": empty_refs(),
            "voice": empty_voice(),
            "review": {}, "exported_at": None, "sent": [], "updated": now(),
        }

    @staticmethod
    def _validate_voice_profile(profile, where: str) -> None:
        """One stored voice profile's shape: its state, the embedder
        that produced it, a centroid of the stated dimension, its
        scatter, and the citations it was built from. A profile whose
        numbers cannot be read is refused here rather than measured
        against later."""
        if not isinstance(profile, dict):
            raise ValueError(f"{where} must be an object")
        if profile.get("state") not in ("proposed", "confirmed"):
            raise ValueError(f"{where} stands proposed or confirmed, "
                             f"not {profile.get('state')!r}")
        if not isinstance(profile.get("embedder"), str) \
                or not profile["embedder"].strip():
            raise ValueError(f"{where} needs the embedder that produced it")
        dim = profile.get("dim")
        centroid = profile.get("centroid")
        if not isinstance(dim, int) or isinstance(dim, bool) or dim < 1 \
                or not isinstance(centroid, list) or len(centroid) != dim \
                or any(not isinstance(x, (int, float)) or isinstance(x, bool)
                       for x in centroid):
            raise ValueError(f"{where} needs a centroid of its stated dimension")
        spread = profile.get("spread")
        if not isinstance(spread, dict) \
                or not isinstance(spread.get("n_spans"), int) \
                or not isinstance(spread.get("mean_pairwise_cos"), (int, float)) \
                or not isinstance(spread.get("min_cos_to_centroid"), (int, float)):
            raise ValueError(f"{where} needs its scatter (spread: how many spans, "
                             f"and how they sit against each other and the centroid)")
        if not isinstance(profile.get("built_from"), list) \
                or any(not isinstance(c, str) for c in profile["built_from"]):
            raise ValueError(f"{where} needs the citations it was built from")
        if not isinstance(profile.get("built_at"), str):
            raise ValueError(f"{where} needs its built stamp (built_at)")

    def validate(self, doc: dict) -> None:
        if not isinstance(doc, dict):
            raise ValueError("subject must be an object")
        if doc.get("schema") != SCHEMA:
            raise ValueError(f"schema must be {SCHEMA}")
        if doc.get("type") not in self.game.types:
            raise ValueError(f"unknown type {doc.get('type')!r}")
        if not isinstance(doc.get("name"), str) or not doc["name"].strip():
            raise ValueError("name is required")
        # Project identity (#1244): the fixed id of the project the
        # record's design belongs to (#1959), or nothing. Absent is a
        # record written before the field existed — unstated, and it
        # loads as it always did.
        project = doc.get("project")
        if project is not None and (not isinstance(project, str) or not project.strip()):
            raise ValueError("project must be the id of the project the record belongs to, or nothing")
        # Creation provenance (#2547): the stamp create put on the
        # record, or nothing — absent is a record written before the
        # fields existed, unstated, loading as it always did.
        for field in ("created", "created_by"):
            stamp = doc.get(field)
            if stamp is not None and (not isinstance(stamp, str) or not stamp.strip()):
                raise ValueError(f"{field} must be words (the creation stamp), or nothing")
        if not isinstance(doc.get("id"), str) or not _ID.fullmatch(doc["id"]):
            raise ValueError(f"id must match {_ID.pattern}")
        if "chain" in doc:
            if not isinstance(doc["chain"], dict):
                raise ValueError("chain must be an object with edits")
            # The chain edit-applier is handed in on the game at the
            # load (issue #1794) — the store may not reach into the
            # machinery's chain module for it.
            apply_edits = self.game.chain_edits
            if apply_edits is None:
                raise ValueError("this game was loaded without its chain editor — "
                                 "load it through load_game, which hands it in")
            _, problems = apply_edits(self.game, doc["type"], doc["chain"].get("edits"))
            if problems:
                raise ValueError(problems[0])
        parent_field = self.game.types[doc["type"]].get("parent_field")
        if parent_field:
            section, _, rest = parent_field.partition(".")
            data = ((doc.get("sections") or {}).get(section) or {}).get("data") or {}
            holder = _dig(data, rest.rsplit(".", 1)[0]) if "." in rest else data
            key = rest.rsplit(".", 1)[-1]
            # A piece that names a placement and leaves the parent blank is an error. An empty form is not placed yet.
            if isinstance(holder, dict) and any(v not in (None, "", [], {}) for v in holder.values()):
                parent = holder.get(key)
                if not isinstance(parent, str) or not parent.strip():
                    raise ValueError(f"{doc.get('id')} is missing a parent")
        dirty = doc.get("dirty")
        if not isinstance(dirty, dict) or not isinstance(dirty.get("hard"), list) or not isinstance(dirty.get("soft"), list):
            raise ValueError("dirty.hard and dirty.soft must be lists")
        if not isinstance(doc.get("links"), list) or any(not isinstance(l, dict) or not l.get("rel") or not l.get("id") for l in doc["links"]):
            raise ValueError("each link needs rel and id")
        # Pair records (checked pairs beside links, #838): only the list-of-
        # objects shape is enforced here. What a record claims is the data
        # layer's write path and the `dd check` sweep's business — a record
        # whose claim is outside the vocabulary must stay loadable so the
        # sweep can name it, the way a stranded link stays loadable.
        pair_records = doc.get("pair_records")
        if pair_records is not None and (not isinstance(pair_records, list)
                                         or any(not isinstance(r, dict) for r in pair_records)):
            raise ValueError("pair_records must be a list of objects")
        # The picture registry (#1951): an object of entries keyed by
        # picture id. What an entry claims is its writers' business —
        # the registry module and the surfaces through it — the way a
        # pair record's claim is the data layer's.
        pictures = doc.get("pictures")
        if pictures is not None and (not isinstance(pictures, dict)
                                     or any(not isinstance(e, dict) for e in pictures.values())):
            raise ValueError("pictures must be an object of picture entries")
        sections = doc.get("sections")
        if not isinstance(sections, dict):
            raise ValueError("sections must be an object")
        missing = set(self.game.steps(doc["type"])) - set(sections)
        if missing:
            for name in missing:  # a step added to the type file later starts empty
                sections[name] = {"data": {}}
        facets = doc.get("facets")
        if facets is None:  # a record written before facets existed starts empty
            facets = doc["facets"] = {}
        if not isinstance(facets, dict):
            raise ValueError("facets must be an object")
        for fid in self.game.facets(doc["type"]):
            if fid not in facets:
                spec = self.game.facet_spec(doc["type"], fid)
                facets[fid] = [] if spec.get("kind") == "list" else {}
        for fid, val in facets.items():
            spec = self.game.facet_spec(doc["type"], fid)
            if spec is None:
                continue  # a facet the type no longer declares stays until edited
            if spec.get("kind") == "list":
                if not isinstance(val, list) or any(not isinstance(v, str) for v in val):
                    raise ValueError(f"facet {fid} must be a list of words")
            elif not isinstance(val, dict):
                raise ValueError(f"facet {fid} must be an object")
        refs = doc.get("refs")
        if refs is None:  # a record written before refs existed starts with an empty pool
            refs = doc["refs"] = empty_refs()
        if not isinstance(refs, dict):
            raise ValueError("refs must be an object")
        for key in ("pool", "ref_rules", "slots", "fills", "design_changes"):
            if refs.get(key) is None:
                refs[key] = []
            if not isinstance(refs[key], list):
                raise ValueError(f"refs.{key} must be a list")
        for change in refs["design_changes"]:
            if not isinstance(change, dict) or not isinstance(change.get("at"), str) \
                    or not isinstance(change.get("what"), str):
                raise ValueError("each design change needs its stamp (at) and what moved")
        for fill in refs["fills"]:
            if not isinstance(fill, dict) or not isinstance(fill.get("family"), str) \
                    or not isinstance(fill.get("slot"), str) \
                    or not isinstance(fill.get("state"), str):
                raise ValueError("each ref fill needs its family, slot and state as words")
            for key in ("path", "from", "reason"):
                if key in fill and not isinstance(fill[key], str):
                    raise ValueError(f"a ref fill's {key} must be words")
        for entry in refs["pool"]:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not entry["path"].strip():
                raise ValueError("each ref in the pool needs a path")
            for key in ("family", "slot", "source", "from", "predates_design"):
                if key in entry and not isinstance(entry[key], str):
                    raise ValueError(f"a ref's {key} must be words")
            if "superseded" in entry:
                sup = entry["superseded"]
                if not isinstance(sup, dict) or not isinstance(sup.get("at"), str) \
                        or not isinstance(sup.get("replaced_by"), str):
                    raise ValueError("a ref's superseded mark needs its stamp (at) "
                                     "and the entry that replaced it (replaced_by)")
            if "tags" in entry:
                if not isinstance(entry["tags"], list) \
                        or any(not isinstance(tag, str) for tag in entry["tags"]):
                    raise ValueError("a ref's tags must be a list of words")
        for rule in refs["ref_rules"]:
            if not isinstance(rule, dict) or not isinstance(rule.get("when"), dict) \
                    or not isinstance(rule.get("use"), list) \
                    or any(not isinstance(name, str) for name in rule.get("use") or []):
                raise ValueError("each Situation (refs.ref_rules) needs a when and a use — "
                                 "an object naming the run it is for, and a list of the "
                                 "families or slots it feeds")
            for key, value in rule["when"].items():
                if not isinstance(value, str):
                    raise ValueError(f"a Situation's when {key} must be a name")
        if refs.get("sample") is not None and not isinstance(refs.get("sample"), str):
            raise ValueError("refs.sample must be a path or nothing")
        voice = doc.get("voice")
        if voice is None:  # a record written before the voice block existed starts empty
            voice = doc["voice"] = empty_voice()
        if not isinstance(voice, dict):
            raise ValueError("voice must be an object")
        for key in ("refs", "ref_rules", "design_changes", "profile_history"):
            if voice.get(key) is None:
                voice[key] = []
            if not isinstance(voice[key], list):
                raise ValueError(f"voice.{key} must be a list")
        for change in voice["design_changes"]:
            if not isinstance(change, dict) or not isinstance(change.get("at"), str) \
                    or not isinstance(change.get("what"), str):
                raise ValueError("each voice design change needs its stamp (at) "
                                 "and what moved")
        for entry in voice["refs"]:
            if not isinstance(entry, dict) or not isinstance(entry.get("audio"), str) \
                    or not entry["audio"].strip():
                raise ValueError("each voice reference needs the audio it cites")
            span = entry.get("span")
            if not isinstance(span, dict) \
                    or not isinstance(span.get("start"), (int, float)) \
                    or not isinstance(span.get("end"), (int, float)) \
                    or span["end"] <= span["start"]:
                raise ValueError("each voice reference needs its span — the stretch "
                                 "of the audio it cites, start before end")
            for key in ("family", "slot", "source", "from", "predates_design"):
                if key in entry and not isinstance(entry[key], str):
                    raise ValueError(f"a voice reference's {key} must be words")
            if "superseded" in entry:
                sup = entry["superseded"]
                if not isinstance(sup, dict) or not isinstance(sup.get("at"), str) \
                        or not isinstance(sup.get("replaced_by"), str):
                    raise ValueError("a voice reference's superseded mark needs its "
                                     "stamp (at) and the citation that replaced it "
                                     "(replaced_by)")
        for rule in voice["ref_rules"]:
            if not isinstance(rule, dict) or not isinstance(rule.get("when"), dict) \
                    or not isinstance(rule.get("use"), list) \
                    or any(not isinstance(name, str) for name in rule.get("use") or []):
                raise ValueError("each voice Situation (voice.ref_rules) needs a when "
                                 "and a use — an object naming the run it is for, and "
                                 "a list of the families or slots it feeds")
            for key, value in rule["when"].items():
                if not isinstance(value, str):
                    raise ValueError(f"a voice Situation's when {key} must be a name")
        if voice.get("profile") is not None:
            self._validate_voice_profile(voice["profile"], "voice.profile")
        for old in voice["profile_history"]:
            self._validate_voice_profile(old, "a past voice profile")
            sup = old.get("superseded") if isinstance(old, dict) else None
            if not isinstance(sup, dict) or not isinstance(sup.get("at"), str) \
                    or not isinstance(sup.get("replaced_by"), str):
                raise ValueError("a past voice profile needs its supersession stamp "
                                 "(at) and what replaced it (replaced_by)")

    def load(self, subject_id: str) -> dict:
        snap = self._snapshot_docs()
        if snap is not None:
            # Inside a snapshot the record is converted and validated once,
            # at its first load; every load hands out a copy of that one
            # reading, so no reader's edits reach another reader.
            loaded = self._snap_loaded.get(subject_id)
            if loaded is None:
                raw = snap.get(subject_id)
                if raw is None:
                    raise ValueError(f"no subject {subject_id}")
                loaded = _json_copy(raw)
                from depthdriver.core import pictures

                pictures.convert_legacy(loaded)
                self.validate(loaded)
                self._snap_loaded[subject_id] = loaded
            out = _json_copy(loaded)
            self._note_base(out)
            return out
        doc = self.backend.read(subject_id)
        if doc is None:
            raise ValueError(f"no subject {subject_id}")
        # A record written before the picture registry existed is folded
        # into it as it loads (#1951); the fold persists on the next save.
        from depthdriver.core import pictures

        pictures.convert_legacy(doc)
        self.validate(doc)
        self._note_base(doc)
        return doc

    def load_raw(self, subject_id: str) -> dict:
        """One record as written, without validation — for sweeps that report on
        records too broken to load (dd check names their problems itself)."""
        snap = self._snapshot_docs()
        if snap is not None:
            raw = snap.get(subject_id)
            if raw is None:
                raise ValueError(f"no subject {subject_id}")
            out = _json_copy(raw)
            self._note_base(out)
            return out
        doc = self.backend.read(subject_id)
        if doc is None:
            raise ValueError(f"no subject {subject_id}")
        self._note_base(doc)
        return doc

    def _soft(self, doc: dict, reason: str, source: str, by: str | None = None) -> bool:
        """Raise one soft flag, or refresh the one already standing.

        A flag names who raised it when the change that raised it was
        signed (`by`, the `_sign` rule — issue #1248): in a multi-agent
        session the same linked records are flagged by every editor's
        changes, and an unnamed flag reads as noise on records the
        editor in front of it never touched. A change re-raising a
        standing flag refreshes its stamp and renames it to the latest
        raiser, the way a design change refreshes its flag's stamp; a
        raise with no name known leaves a standing attribution alone
        rather than erasing it. Flags written before attribution
        existed carry no `by` and still surface, unnamed."""
        name = (by or "").strip()
        for old in doc["dirty"]["soft"]:
            if old.get("reason") == reason and old.get("source") == source:
                old["at"] = now()
                if name:
                    old["by"] = name
                return False
        flag = {"reason": reason, "source": source, "at": now()}
        if name:
            flag["by"] = name
        doc["dirty"]["soft"].append(flag)
        return True

    def linked_ids(self, subject_id: str) -> set[str]:
        """Every subject linked to this one, in either direction.

        A link is stored once, on the record that made it; the other side
        is read from the backend's reverse-link index (a links table kept
        in the save's transaction on SQLite; a derived and checked file on
        the files backend), never by reading every record in the store.
        A link to a subject that no longer exists is skipped, and a
        subject that links to itself names itself.
        """
        out: set[str] = set()
        doc = self.backend.read(subject_id)
        if doc is not None:
            out.update(link["id"] for link in doc["links"])
        out.update(self.backend.inbound_ids(subject_id))
        return out

    def _flag_linked(self, doc: dict, by: str | None = None) -> list[str]:
        """Tell every subject linked to this one, in either direction, that it
        changed ("Might need a look"). The link itself is never copied onto
        the other record: it is stored once and the inverse is computed when
        reading (older records may still hold mirrored copies; `dd migrate`
        removes them). The flags name who raised them: the `by` the caller
        passes, else the name the changed record itself was signed by
        (`updated_by`, the `_sign` rule) — no name known, none recorded.
        Returns the ids a new flag was added to."""
        name = (by or "").strip() or str(doc.get("updated_by") or "").strip() or None
        flagged: list[str] = []
        for other_id in sorted(self.linked_ids(doc["id"]) - {doc["id"]}):
            other = self.backend.read(other_id)
            if other is None:
                continue
            # The save below writes this record back: note the version
            # read, so a writer landing in between merges instead of
            # refusing the flag raise (issue #1947).
            self._note_base(other)
            if self._soft(other, f"linked {doc['id']} changed", doc["id"], by=name):
                flagged.append(other_id)
            self.save(other, propagate=False)
        return flagged

    def flag_linked(self, subject_id: str, by: str | None = None) -> list[str]:
        """Flag this subject's linked subjects "Might need a look" (see
        `_flag_linked`). The data layer calls this for the one change the
        design flags from there: a description or lore change on a type that
        opted in (`flag_linked` in the type file, game-data.md §3.6)."""
        return self._flag_linked(self.load(subject_id), by=by)

    def _reconcile(self, doc: dict) -> tuple[dict, int]:
        """Bring one save in line with the record as it stands (issue #1947).

        Returns (the document to write, the revision it must land on).
        The writer's document descends from the revision it carries: if
        the stored record still stands there, the document writes as it
        is. If the record moved, the two edits merge three-way against
        the version the writer read (noted at load): a field only one
        side changed takes that side's value, and a field both sides
        changed to different values refuses the save in plain words. A
        writer whose read this store never noted, whose revision no
        longer matches, is refused the same way — without the version it
        read, no honest merge exists, and a silent overwrite is the one
        outcome the contract forbids."""
        subject_id = doc["id"]
        # The stored version comes through the backend's save face
        # (read_for_save): on the files backend that is the record file
        # itself, never the index, so a save's reconcile cannot trip the
        # index derivation's refusals — the write's own index step is
        # where those are judged (issue #1264's ordering). A backend
        # handed in directly that predates the face is served by its
        # plain read instead.
        read_for_save = getattr(self.backend, "read_for_save", None)
        stored = read_for_save(doc) if read_for_save is not None else self.backend.read(subject_id)
        doc_rev = _rev_of(doc)
        if stored is None:
            if "rev" in doc:
                raise ValueError(f"subject {subject_id} changed since you read it: it is not "
                                 "in the store now. Reload the subject and make your change "
                                 "again, so neither writer's change is lost")
            return doc, 0
        stored_rev = _rev_of(stored)
        if stored_rev == doc_rev:
            return doc, stored_rev
        noted = self._bases.get(subject_id)
        if noted is None or noted[0] != doc_rev:
            if "rev" not in doc:
                raise ValueError(f"subject {subject_id} already exists")
            raise ValueError(f"subject {subject_id} changed since you read it (it is at "
                             f"revision {stored_rev} now). Reload the subject and make your "
                             "change again, so neither writer's change is lost")
        base = noted[1]
        mine = {k: v for k, v in doc.items() if k not in _SYSTEM_FIELDS}
        theirs = {k: v for k, v in stored.items() if k not in _SYSTEM_FIELDS}
        base_fields = {k: v for k, v in base.items() if k not in _SYSTEM_FIELDS}
        merged, conflicts = _merge3(base_fields, mine, theirs)
        if conflicts:
            names = ", ".join(conflicts[:3])
            if len(conflicts) > 3:
                names += f" and {len(conflicts) - 3} more"
            raise ValueError(f"subject {subject_id} changed since you read it: both writers "
                             f"changed {names}. Reload the subject and make your change "
                             "again, so neither writer's change is lost")
        if doc.get("updated_by") != base.get("updated_by"):
            if doc.get("updated_by") is not None:
                merged["updated_by"] = doc["updated_by"]
        elif stored.get("updated_by") is not None:
            merged["updated_by"] = stored["updated_by"]
        # The creation stamp is the stored record's fact, never the
        # incoming document's: a merge carries the stored stamp whole,
        # and only a stored record carrying none (written before the
        # fields existed) takes the incoming document's, if it has one.
        for field in ("created", "created_by"):
            stamp = stored.get(field)
            if stamp is None:
                stamp = doc.get(field)
            if stamp is not None:
                merged[field] = stamp
        return merged, stored_rev

    def _save_one(self, doc: dict) -> dict:
        """Reconcile and write one prepared record, retrying the race.

        The backend write is conditional on the revision the reconcile
        read; another writer landing between the read and the write
        raises RevisionConflict, and the reconcile simply runs again
        against the new stored version — the merge decides, never the
        race. Losing the race three times running refuses the save the
        way a clash does. The write goes out as a copy, so a lost race
        leaves the caller's document exactly as it was handed in; a
        landed write is copied back into it (a merged record differs
        from the one handed in), and the landed version becomes the
        writer's new merge base."""
        for _ in range(3):
            final, expect = self._reconcile(doc)
            if final is not doc:
                self.validate(final)
            to_write = _json_copy(final)
            to_write["rev"] = expect + 1
            to_write["updated"] = now()
            try:
                self.backend.write(to_write, expect_rev=expect)
            except RevisionConflict:
                continue
            doc.clear()
            doc.update(to_write)
            self._note_base(doc)
            return doc
        raise ValueError(f"subject {doc['id']} kept changing while it was being saved. "
                         "Reload the subject and make your change again, so neither "
                         "writer's change is lost")

    def _resolve_picture(self, standing: str) -> Path | None:
        """Where a registered picture path stands on disk, or None.
        Registry paths are written relative to the game root; the
        plain-files delivery target reads them against the content
        root as well, and this reader follows the same two roots."""
        for root in (self.game.root, self.game.content):
            path = root / standing
            if path.is_file():
                return path
        return None

    def _picture_rel(self, path: Path) -> str:
        """A picture path in the registry's written form: relative to
        the game root, the form register-back and the Studio judge
        both write."""
        return path.resolve().relative_to(self.game.root.resolve()).as_posix()

    def _keep_approved(self, doc: dict) -> None:
        """Approval keeps (issue #2531). An approved picture's
        committed copy stands in the subject's own art folder
        (subjects/<type>/<id>/), beside the record — the Studio stills
        judge has always made that copy at judgement time, but a state
        can also be recorded through the record's other write paths
        (the subjects set picture path among them), which left
        approved panel art standing only in scratch while the export
        named it inside the subject's folder. The store makes the
        copy here, at save, beside the legacy fold, so the keep is a
        property of the record and not of whichever surface recorded
        the approval. A picture whose file stands nowhere cannot be
        kept; the export names that gap when it is asked. A name
        clash inside the folder takes the Studio judge's own cure:
        the source folder's name prefixes the file name.

        The fold keeps the store's own scratch-standing pictures —
        the run outputs under the wip folder, whose home was always
        temporary. A picture standing at a deliberate path elsewhere
        (a hand placement outside the folder, another subject's art)
        is left where it stands: readers read it there, and if a
        contract lift names it, the export names where it stands
        rather than the store rearranging it on an unrelated save."""
        from depthdriver.core import pictures as picreg

        folder = self.lay.subjects / doc["type"] / doc["id"]
        wip = self.lay.wip.resolve()
        for entry in picreg.registry(doc).values():
            if not isinstance(entry, dict) or entry.get("state") != "approved":
                continue
            kept = entry.get("kept")
            if kept and self._resolve_picture(str(kept)) is not None:
                continue
            standing = picreg.picture_file(entry)
            if not standing:
                continue
            src = self._resolve_picture(str(standing))
            if src is None:
                continue
            if src.resolve().parent == folder.resolve():
                entry["kept"] = self._picture_rel(src)
                continue
            if wip not in src.resolve().parents:
                continue
            dest = folder / src.name
            if dest.is_file() and not _same_bytes(dest, src):
                dest = folder / f"{src.parent.name}-{src.name}"
            if dest.is_file() and not _same_bytes(dest, src):
                continue  # both names stand taken by other bytes; the export names it
            folder.mkdir(parents=True, exist_ok=True)
            if not dest.is_file():
                shutil.copy2(src, dest)
            entry["kept"] = self._picture_rel(dest)

    def save(self, doc: dict, *, propagate: bool = True) -> dict:
        if isinstance(doc, ProjectedRecord):
            raise ValueError("this record is a projection — streams were left out when it was "
                             "read, and saving it would replace their data with empties. "
                             "Read the subject again without exclusions to change it")
        # A write steps any open snapshot aside (see snapshot()): the pass
        # that saved reads the rest of the store as written, not as held.
        self._snap_failed = True
        from depthdriver.core import pictures

        pictures.convert_legacy(doc)
        self._keep_approved(doc)
        self.validate(doc)
        doc["name"] = doc["name"].strip()
        self._save_one(doc)
        if propagate:
            self._flag_linked(doc)
        return doc

    def save_many(self, docs: list[dict], *, propagate: bool = True) -> list[dict]:
        """Save many records with the backend write batched: the batch
        form of `save`, for a caller stamping many records at once (an
        export run). Each record is prepared exactly as `save` prepares
        it — legacy fold, validation, name strip, `updated` stamp — and
        the backend writes them in one pass (the subjects index written
        once on the files backend, one transaction on SQLite), where
        `save` in a loop pays the index per record. Every record is
        prepared before any is written, so a record that refuses leaves
        the batch unwritten. The concurrency contract (issue #1947)
        holds per record exactly as in `save`: every record is
        reconciled (merged against its read version, or refused)
        before the batch writes, and the batch write itself is
        conditional on the reconciled revisions — a race inside the
        write re-runs the reconcile, and a refusal anywhere leaves
        every record unwritten."""
        from depthdriver.core import pictures

        for doc in docs:
            if isinstance(doc, ProjectedRecord):
                raise ValueError("this record is a projection — streams were left out when it was "
                                 "read, and saving it would replace their data with empties. "
                                 "Read the subject again without exclusions to change it")
            pictures.convert_legacy(doc)
            self._keep_approved(doc)
            self.validate(doc)
            doc["name"] = doc["name"].strip()
        written: list[dict] = []
        for _ in range(3):
            written = []
            expects: list[int] = []
            for doc in docs:
                final, expect = self._reconcile(doc)
                if final is not doc:
                    self.validate(final)
                to_write = _json_copy(final)
                to_write["rev"] = expect + 1
                to_write["updated"] = now()
                written.append(to_write)
                expects.append(expect)
            try:
                self.backend.write_many(written, expect_revs=expects)
                break
            except RevisionConflict:
                continue
        else:
            raise ValueError("the store kept changing while these subjects were being saved. "
                             "Reload them and make the change again, so no writer's change "
                             "is lost")
        for doc, final in zip(docs, written):
            doc.clear()
            doc.update(final)
            self._note_base(doc)
        if propagate:
            for doc in docs:
                self._flag_linked(doc)
        return docs

    def create(self, type_name: str, name: str, subject_id: str | None = None, template: str | None = None,
               by: str | None = None) -> dict:
        if type_name not in self.game.types:
            raise ValueError(f"unknown type {type_name!r}")
        if not name or not name.strip():
            raise ValueError("name is required")
        subject_id = subject_id or slug(name)
        if subject_id in self.game.reserved:
            raise ValueError(f"{subject_id} is reserved in this game. Pick another name.")
        if self.backend.read(subject_id) is not None:
            raise ValueError(f"subject {subject_id} already exists")
        if template:
            base = self.load(template)
            if base["type"] != type_name:
                raise ValueError(f"template {template} is a {base['type']}, not a {type_name}")
            doc = json.loads(json.dumps(base))
            # The copy is a new record: the template's revision is the
            # template's own history, not the copy's (issue #1947).
            doc.pop("rev", None)
            doc.update({"id": subject_id, "name": name.strip(), "template_of": template, "exported_at": None,
                        "sent": [], "dirty": {"hard": [], "soft": []}, "review": {}, "pictures": {}})
        else:
            doc = self.blank(type_name, subject_id, name.strip())
        # The creation stamp (issue #2547): when this record came to
        # be, and whose act it was — the change record's at/by fact at
        # the record's own level, so a read of the record answers who
        # and when without the store's history. Stamped here, the one
        # creation path every surface shares, on blank and template
        # copies alike: a copy is a new record, so it sheds the
        # template's stamp with its rev. The actor resolves the _sign
        # rule's way (the caller's `by`, else the host file's [me]
        # name); no name known, none recorded — the date always stands.
        doc["created"] = now()
        doc.pop("created_by", None)
        # The creation is the record's first write, so its signature
        # is the creator's too: the change record's creation entry
        # takes its actor from `updated_by`, and an unsigned creation
        # is why those entries named nobody. A template copy sheds the
        # template's signature with its stamp — the copy's first write
        # is this creation, signed by its creator or by nobody.
        doc.pop("updated_by", None)
        actor = (by or "").strip() or who()
        if actor:
            doc["created_by"] = actor
            doc["updated_by"] = actor
        return self.save(doc, propagate=False)

    def remove(self, subject_id: str, *, by: str | None = None) -> dict:
        """Remove one subject's record from the store, returning it as it
        stood. The record only: what the removal does to the records that
        named this subject — the links, the pair records, the flags — is
        the data layer's remove_subject, which builds the ruled behaviour
        on this. The subject's folder is not the record and stays."""
        doc = self.backend.read(subject_id)
        if doc is None:
            raise ValueError(f"no subject {subject_id}")
        self.backend.delete(subject_id, by=by)
        return doc

    def mark_hard(self, subject_id: str, reason: str) -> dict:
        doc = self.load(subject_id)
        if reason not in doc["dirty"]["hard"]:
            doc["dirty"]["hard"].append(reason)
        return self.save(doc, propagate=False)

    def clear_flag(self, subject_id: str, *, kind: str, reason: str = "", all_soft: bool = False) -> dict:
        if kind not in ("hard", "soft"):
            raise ValueError("kind is hard or soft")
        doc = self.load(subject_id)
        if kind == "hard":
            doc["dirty"]["hard"] = [r for r in doc["dirty"]["hard"] if reason and r != reason]
        elif all_soft or not reason:
            doc["dirty"]["soft"] = []
        else:
            doc["dirty"]["soft"] = [r for r in doc["dirty"]["soft"] if r.get("reason") != reason]
        return self.save(doc, propagate=False)

    # ---- export ---------------------------------------------------------------------
    def _export_index_path(self) -> Path:
        return self.lay.export / "index.json"

    def exported_ids(self) -> set[str]:
        path = self._export_index_path()
        return {r["id"] for r in (_read(path).get("subjects") or [])} if path.is_file() else set()

    def export(self, subject_id: str, areas: list[str] | None = None, *, bypass_hard: bool = False) -> dict:
        """One subject's Godot export document, through the send.

        The standing callers (the studio's send step, the trial
        refresh) read the document the Godot target wrote, so a send
        whose delivery list does not name the Godot target — or whose
        Godot target failed — refuses here in plain words rather than
        returning a document that was never written.
        """
        report = self.send([subject_id], areas, bypass_hard=bypass_hard)[0]
        if report["document"] is not None:
            return report["document"]
        for failure in report["failed"]:
            if failure["target"] == "godot":
                raise ValueError(failure["reason"])
        wrote = ", ".join(report["sent"]) or "nothing"
        raise ValueError("the delivery list does not name the godot target, so this send wrote "
                         f"no subject document (it wrote: {wrote})")

    def export_many(self, subject_ids: list[str], areas: list[str] | None = None, *, bypass_hard: bool = False) -> list[dict]:
        """The Godot export documents of a send, in the order asked.

        The batch form the send has always kept (issue #1963): every
        document built and validated before anything is written, the
        export index merged in one read-modify-write and written
        once, the records stamped in one batched save — so the bytes
        written are linear in the subjects exported, and one run
        carries one stamp. A subject the Godot target did not write
        (the delivery list does not name it) has no document here.
        """
        return [r["document"] for r in self.send(subject_ids, areas, bypass_hard=bypass_hard)
                if r["document"] is not None]

    def send(self, subject_ids: list[str], areas: list[str] | None = None, *, bypass_hard: bool = False) -> list[dict]:
        """One send: every delivery target the project names, called
        once per subject (issue #2313; the design is
        design/output-targets.md, the targets are data in
        depthdriver/export/targets.py).

        The preconditions stand as they always have, before any
        target writes: a hard redo flag refuses unless bypassed, an
        unknown area refuses, and every batch target's product is
        built and validated before the first write — so a refusal
        refuses the whole send with nothing written, where a loop
        would have left the earlier subjects sent. A per-subject
        target whose writer or check fails is named in the report in
        plain words, left out of that subject's sent record, and
        removes nothing another target wrote. Duplicate ids send
        once. One send, one stamp: every target it writes shares it.

        The report names, per subject, the document the Godot target
        wrote (or None), the targets that wrote (`sent`), and the
        targets that failed (`failed`, each with its reason). The
        store subject records the send the same way: a `sent` entry
        per target that wrote, all sharing the send's stamp, and
        `exported_at` when the Godot target wrote.
        """
        from depthdriver.export import targets as delivery

        ids = list(dict.fromkeys(subject_ids))
        if not ids:
            return []
        configured = delivery.resolve(self.game.delivery)
        stamp = now()
        docs = [self.load(sid) for sid in ids]
        chosen: dict[str, list[str]] = {}
        for doc in docs:
            hard = list(doc["dirty"]["hard"])
            if hard and not bypass_hard:
                raise ValueError("needs a redo before export: " + ", ".join(hard))
            chosen[doc["id"]] = self._chosen_areas(doc, areas)
        prepared: dict[tuple[str, str], object] = {}
        batches: dict[str, object] = {}
        for target in configured:
            items = []
            for doc in docs:
                careas = target.areas_for(doc, chosen[doc["id"]])
                if careas is None:
                    continue
                product = (target.prepare(self, doc, careas, bypass_hard=bypass_hard, stamp=stamp)
                           if target.prepare else None)
                prepared[(target.name, doc["id"])] = product
                items.append((doc, careas, product))
            if target.prepare_batch:
                batches[target.name] = target.prepare_batch(self, items, stamp)
        sent: dict[str, list[str]] = {doc["id"]: [] for doc in docs}
        failed: dict[str, list[dict]] = {doc["id"]: [] for doc in docs}
        documents: dict[str, dict] = {}
        for target in configured:
            if target.write_batch:
                items = [(doc, chosen[doc["id"]], prepared.get((target.name, doc["id"])))
                         for doc in docs
                         if target.areas_for(doc, chosen[doc["id"]]) is not None]
                try:
                    outcomes = target.write_batch(self, batches.get(target.name), items, stamp)
                except (ValueError, OSError) as exc:
                    outcomes = {doc["id"]: {"failed": str(exc)} for doc, _a, _p in items}
                for doc, _careas, product in items:
                    outcome = outcomes.get(doc["id"])
                    if outcome is None:
                        outcome = {"failed": "the target wrote nothing"}
                    if "failed" in outcome:
                        failed[doc["id"]].append({"target": target.name, "reason": outcome["failed"]})
                    else:
                        sent[doc["id"]].append(target.name)
                        if product is not None:
                            documents[doc["id"]] = product
                continue
            for doc in docs:
                careas = target.areas_for(doc, chosen[doc["id"]])
                if careas is None:
                    continue
                try:
                    outcome = target.write(self, doc, careas,
                                           prepared.get((target.name, doc["id"])), stamp)
                    if target.check:
                        target.check(self, doc, careas, outcome)
                    if target.commit:
                        target.commit(self, doc, outcome)
                except (ValueError, OSError) as exc:
                    failed[doc["id"]].append({"target": target.name, "reason": str(exc)})
                    continue
                sent[doc["id"]].append(target.name)
        reports, changed = [], []
        for doc in docs:
            if sent[doc["id"]]:
                record = doc.get("sent")
                if not isinstance(record, list):
                    record = doc["sent"] = []
                record += [{"target": name, "at": stamp} for name in sent[doc["id"]]]
                if "godot" in sent[doc["id"]]:
                    doc["exported_at"] = stamp
                changed.append(doc)
            reports.append({"id": doc["id"], "type": doc["type"], "name": doc["name"],
                            "document": documents.get(doc["id"]),
                            "path": (str(self.export_path(doc))
                                     if "godot" in sent[doc["id"]] else None),
                            "sent": sent[doc["id"]], "failed": failed[doc["id"]]})
        if changed:
            self.save_many(changed, propagate=False)
        return reports

    def _prepare_export_index(self, built: list, stamp: str) -> dict:
        """The export index a batch send writes, merged and validated
        before any file is written. A bad index used to leave a
        subject's export on disk with nothing pointing at it (issue
        #1265), so the check stands here, ahead of the writes."""
        index_path = self._export_index_path()
        index = _read(index_path) if index_path.is_file() else {"schema": EXPORT_INDEX_SCHEMA, "subjects": []}
        if index.get("schema") != EXPORT_INDEX_SCHEMA:
            raise ValueError(f"invalid export index: {index_path}")
        rows = {r["id"]: r for r in index["subjects"]}
        for doc, _areas, _exported in built:
            rows[doc["id"]] = {"id": doc["id"], "type": doc["type"], "name": doc["name"],
                               "exported_at": stamp}
        index["subjects"] = [rows[k] for k in sorted(rows)]
        problems = validate_schema(index, "export-index", "export index")
        if problems:
            raise ValueError("the export index does not fit the export contract: " + "; ".join(problems[:3]))
        return {"index": index, "index_path": index_path}

    def _write_export_batch(self, batch: dict, built: list, stamp: str) -> dict:
        """Write a batch send's subject documents, then its index,
        once. A write failure propagates, as it always has: the
        documents that landed stand, the index unwritten names none
        of them, and no sent record is taken."""
        for doc, _areas, exported in built:
            _write(self.lay.export / doc["type"] / f"{doc['id']}.json", exported)
        _write(batch["index_path"], batch["index"])
        return {doc["id"]: {} for doc, _areas, _exported in built}

    def _chosen_areas(self, doc: dict, areas: list[str] | None) -> list[str]:
        """The areas a send reads for one subject: the ones named, or
        every section the subject has; an area it does not have is
        refused in plain words."""
        known = list(doc["sections"])
        chosen = list(areas) if areas else sorted(known)
        unknown = [n for n in chosen if n not in known]
        if unknown:
            raise ValueError("unknown area(s): " + ", ".join(unknown))
        return chosen

    def _check_named_pictures(self, doc: dict, exported: dict) -> None:
        """The pictures the built contract names — a panel's picture,
        a slot's layers, a view's picture — must stand where the
        contract says they stand: the subject's own art folder. One
        that stands only in scratch (an approval the save fold has not
        reached, on a record saved before it stood) or nowhere refuses
        the export in plain words, naming the picture and where it
        stands, rather than writing a document that names a file
        where it does not stand (issue #2531)."""
        from depthdriver.core import pictures as picreg

        panels, layers, views = _lifted_pictures(doc)
        folder = (self.lay.subjects / doc["type"] / doc["id"]).resolve()
        problems: list[str] = []

        def ask(kind: str, key: str, entry: dict) -> None:
            standing = str(picreg.picture_file(entry))
            src = self._resolve_picture(standing)
            if src is not None and folder in src.resolve().parents:
                return
            name = Path(standing).name
            if src is not None:
                problems.append(f"{kind} {key}'s picture {name} stands at "
                                f"{standing}, not in the subject's art folder")
            else:
                problems.append(f"{kind} {key}'s picture {name} is gone — "
                                "it stands nowhere the store can find")

        built_panels = {p["id"] for p in exported.get("panels") or []}
        for pid, entry in panels.items():
            if pid in built_panels:
                ask("panel", pid, entry)
        for (pid, layer), entry in layers.items():
            if pid in built_panels:
                ask("panel", f"{pid} (the {layer} layer)", entry)
        built_views = {v["id"] for v in (exported.get("views") or {}).get("views") or []}
        for vid, entry in views.items():
            if vid in built_views:
                ask("view", vid, entry)
        if problems:
            raise ValueError(
                "the export names picture(s) that do not stand in the subject's "
                f"art folder (subjects/{doc['type']}/{doc['id']}/): "
                + "; ".join(problems))

    def _build_export(self, doc: dict, areas: list[str] | None, *, bypass_hard: bool, stamp: str) -> dict:
        """One subject's export document, built and validated against
        the contract; nothing is written. The send builds them all
        before it writes any."""
        hard = list(doc["dirty"]["hard"])
        if hard and not bypass_hard:
            raise ValueError("needs a redo before export: " + ", ".join(hard))
        chosen = self._chosen_areas(doc, areas)
        exported = {
            "schema": EXPORT_SCHEMA, "id": doc["id"], "type": doc["type"], "name": doc["name"],
            "canvas": int(self.game.export["canvas_px"]), "draw_scale": doc.get("draw_scale", 1),
            "areas": chosen, "sections": {n: doc["sections"][n] for n in chosen},
            "frames": {}, "sheets": [], "paperdoll": [], "rules": [], "dialog": [], "audio": [], "stats": {},
            "exported_at": stamp,
        }
        pack_contract(doc, exported, chosen)
        self._check_named_pictures(doc, exported)
        if hard and bypass_hard:
            exported["bypassed"] = hard
        # The export is the game contract (docs/EXPORT.md): what is written
        # must fit the published schemas, so a shape drift fails here, where
        # it is produced, instead of in the game's reader.
        problems = validate_schema(exported, "export", f"export of {doc['id']}")
        if problems:
            raise ValueError("the export does not fit the export contract: " + "; ".join(problems[:3]))
        return exported

    def export_path(self, doc: dict) -> Path:
        return self.lay.export / doc["type"] / f"{doc['id']}.json"

    # ---- export staleness (issue #1955) -------------------------------------------------
    def _export_rows(self) -> list[dict]:
        path = self._export_index_path()
        return list(_read(path).get("subjects") or []) if path.is_file() else []

    def export_stale(self, doc: dict) -> bool:
        """Whether the export on disk for this record is out of date:
        the document a send would write now, from the record as it
        stands, differs from the one the game reads. The comparison
        rebuilds the document with the areas and the bypass the file
        itself declares, and the file's own stamp, so the stamp alone
        never reads as a change and an unsent area's edit never counts
        against a partial send. A rebuild the record now refuses — a
        redo flag raised since the send, an area it no longer has —
        is out of date by construction: a resend would not reproduce
        what the game holds. A missing or unreadable file is out of
        date: the index names a send the game cannot read."""
        path = self.export_path(doc)
        if not path.is_file():
            return True
        try:
            on_disk = _read(path)
        except (OSError, ValueError):
            return True
        if not isinstance(on_disk, dict):
            return True
        try:
            rebuilt = self._build_export(doc, on_disk.get("areas"),
                                         bypass_hard="bypassed" in on_disk,
                                         stamp=on_disk.get("exported_at"))
        except ValueError:
            return True
        return rebuilt != on_disk

    def stale_exports(self) -> list[dict]:
        """The exported subjects whose send no longer matches their
        record, one row per subject, saying which of the two surfaces
        that present the send stands out of date: the per-subject
        document the game reads (`file`), the export index row
        (`row`). A row naming a subject the store no longer holds is
        not this pass's to judge."""
        out = []
        for row in self._export_rows():
            try:
                doc = self.load(row["id"])
            except ValueError:
                continue
            file_stale = self.export_stale(doc)
            row_stale = row.get("name") != doc["name"] or row.get("type") != doc["type"]
            if file_stale or row_stale:
                out.append({"id": doc["id"], "type": doc["type"], "name": doc["name"],
                            "row_name": row.get("name"), "file": file_stale, "row": row_stale})
        return out

    def stale_export_problems(self) -> list[str]:
        """Plain-words problems with the per-subject exports, for
        `dd check`: a sent subject edited since its send reads as out
        of date on each surface that presents the send, and sending
        it again is the cure."""
        problems = []
        for stale in self.stale_exports():
            if stale["file"]:
                problems.append(f"the export of {stale['id']} is out of date: the record changed "
                                "since it was sent to the game — send it again")
            if stale["row"]:
                problems.append(f"the export index row for {stale['id']} is out of date: it names "
                                f"\"{stale['row_name']}\" but the record is \"{stale['name']}\" "
                                "— send it again")
        return problems

    # ---- coverage -------------------------------------------------------------------------
    def coverage(self) -> dict:
        slots = self.game.coverage_slots()
        exported = self.exported_ids()
        stale = {s["id"] for s in self.stale_exports()}
        missing = []
        for slot in slots:
            # A slot whose send no longer matches its record is not
            # filled: it stands open as needing a resend, marked stale
            # so the surface can say why (issue #1955).
            slot["stale"] = slot["id"] in stale
            slot["exported"] = slot["id"] in exported and not slot["stale"]
            if not slot["exported"]:
                missing.append(slot)
        # "all" carries every slot, filled ones included: a surface that
        # renders each slot's state (the studio's Coverage page) cannot be
        # built from the missing list alone.
        return {"schema": "dd.coverage/1", "slots": len(slots), "open": len(missing),
                "missing": missing, "all": slots}

    # ---- the one-model GPU lock ------------------------------------------------------------
    def read_lock(self) -> dict | None:
        if not self.lay.lock.is_file():
            return None
        doc = _read(self.lay.lock)
        if not isinstance(doc, dict) or not doc.get("family") or not doc.get("holder"):
            raise ValueError(f"model lock is unreadable: {self.lay.lock}")
        return doc

    def acquire_lock(self, family: str, holder: str) -> dict:
        if not holder:
            raise ValueError("lock holder is required")
        current = self.read_lock()
        if current and (current["holder"] != holder or current["family"] != family):
            raise ValueError(f"model lock held by {current['family']} ({current['holder']})")
        doc = {"family": family, "holder": holder, "since": current["since"] if current else now()}
        _write(self.lay.lock, doc)
        return doc

    def release_lock(self, holder: str) -> None:
        current = self.read_lock()
        if current and current["holder"] == holder:
            self.lay.lock.unlink()

    def request_cancel(self, job_id: str) -> Path:
        if not job_id or job_id in (".", "..") or "/" in job_id or "\\" in job_id:
            raise ValueError("job id is required")
        path = self.lay.wip / "_studio" / "cancel" / f"{job_id}.json"
        _write(path, {"job": job_id, "at": now()})
        return path


def _section_data(doc: dict, name: str, chosen: list[str]) -> dict:
    if name not in chosen:
        return {}
    raw = (doc.get("sections") or {}).get(name) or {}
    data = raw.get("data") if isinstance(raw, dict) else None
    return data if isinstance(data, dict) else {}


def _audio_row(row: dict, section: str) -> dict:
    """One sounds row as the contract carries it: the row itself, its
    section, and its sound class stated with the class's fields (issue
    #2702). A row that names no class states the table's default class,
    so no delivered cue stands classless; a class DepthDriver does not
    ship rides as the game stated it, with no fields invented for it."""
    from depthdriver import sound_classes

    out = {**row, "section": row.get("section", section)}
    key = str(row.get("class") or sound_classes.default_key())
    out["class"] = key
    fields = sound_classes.stated_fields(key)
    if fields is not None:
        out["class_fields"] = fields
    return out


def pack_contract(doc: dict, exported: dict, chosen: list[str]) -> None:
    """Lift well-known field keys into the game contract. A value of the wrong type stays out.

    Keys: stats (scalars), dialog.lines, any section's sounds and rules, equipment.paperdoll,
    offsets.offsets, frames and sheets (animation first, then any section), the timing —
    fps, loop and blend (same source order) — views, panels.
    """
    stats = {k: v for k, v in _section_data(doc, "stats", chosen).items() if isinstance(v, (str, int, float))}
    if stats:
        exported["stats"] = stats
    lines = _section_data(doc, "dialog", chosen).get("lines")
    if isinstance(lines, list) and all(isinstance(i, (str, dict)) for i in lines):
        exported["dialog"] = lines
    audio: list[dict] = []
    rules: list[dict] = []
    for name in chosen:
        data = _section_data(doc, name, chosen)
        sounds = data.get("sounds")
        if isinstance(sounds, list) and all(isinstance(i, dict) for i in sounds):
            audio += [_audio_row(i, name) for i in sounds]
        found = data.get("rules")
        if isinstance(found, list) and all(isinstance(i, dict) for i in found):
            rules.extend(found)
    if audio:
        exported["audio"] = audio
    if rules:
        exported["rules"] = rules
    paper: list[dict] = []
    for sec, key in (("equipment", "paperdoll"), ("offsets", "offsets")):
        val = _section_data(doc, sec, chosen).get(key)
        if isinstance(val, list) and all(isinstance(i, dict) for i in val):
            paper.extend(val)
    if paper:
        exported["paperdoll"] = paper
    frames = _section_data(doc, "animation", chosen).get("frames")
    sheets = _section_data(doc, "animation", chosen).get("sheets")
    if not isinstance(frames, dict):
        frames = next((_section_data(doc, n, chosen)["frames"] for n in chosen if isinstance(_section_data(doc, n, chosen).get("frames"), dict)), None)
    ok_sheets = lambda v: isinstance(v, list) and all(isinstance(i, (str, dict)) for i in v)  # noqa: E731
    if not ok_sheets(sheets):
        sheets = next((_section_data(doc, n, chosen)["sheets"] for n in chosen if ok_sheets(_section_data(doc, n, chosen).get("sheets"))), None)
    packed = _packed_sheets(doc, chosen)
    if packed and not isinstance(frames, dict):
        frames = {clip: layout for clip, (_name, layout) in packed.items()}
    if packed and not isinstance(sheets, list):
        sheets = [{"clip": clip, "picture": name} for clip, (name, _layout) in packed.items()]
    if isinstance(frames, dict):
        exported["frames"] = frames
    if isinstance(sheets, list):
        exported["sheets"] = sheets
    # The timing the frames play by (issue #2704, DD #2699's G2): fps,
    # loop and blend are stated by the type that states the frames —
    # the VFX type states all three as fields of the section that
    # carries its frames — and lift the same way, each key on its own:
    # the animation section first, then the first carried section that
    # states it in the right shape. The section's own statement stands
    # untouched; the lift copies the keys up, it does not move them.
    ok_fps = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    for key, ok in (("fps", ok_fps), ("loop", lambda v: isinstance(v, bool)),
                    ("blend", lambda v: isinstance(v, str))):
        value = _section_data(doc, "animation", chosen).get(key)
        if not ok(value):
            value = next((_section_data(doc, n, chosen)[key] for n in chosen
                          if ok(_section_data(doc, n, chosen).get(key))), None)
        if ok(value):
            exported[key] = value
    views = _view_set(doc, chosen)
    if views is not None:
        exported["views"] = views
    panels = _panel_set(doc, chosen)
    if panels is not None:
        exported["panels"] = panels
    art = _art_rows(doc, chosen)
    if art:
        exported["art"] = art


_ART_KINDS = {".png": "picture", ".jpg": "picture", ".jpeg": "picture", ".webp": "picture",
              ".glb": "mesh", ".wav": "sound", ".ogg": "sound", ".flac": "sound", ".mp3": "sound",
              ".mp4": "video", ".webm": "video", ".mov": "video"}


def _art_rows(doc: dict, chosen: list[str]) -> list[dict]:
    """One row per approved file kept in the subject's art folder on a carried
    step, oldest first: {file, step, kind, view?, clip?, cue?, cmd?} (#3068)."""
    from depthdriver.core import pictures as picreg

    rows = []
    for entry in picreg.registry(doc).values():
        if not isinstance(entry, dict) or entry.get("state") != "approved" or not entry.get("kept"):
            continue
        if entry.get("step") not in chosen:
            continue
        name = Path(str(entry["kept"])).name
        kind = _ART_KINDS.get(Path(name).suffix.lower())
        if kind is None:
            continue
        row = {"file": name, "step": entry["step"], "kind": kind}
        if entry.get("clip"):
            row.update(kind="clip", clip=str(entry["clip"]))
        elif entry.get("sheet_of"):
            row.update(kind="sheet", clip=str(entry["sheet_of"]))
        if isinstance(entry.get("sound"), dict) and entry["sound"].get("cue"):
            row["cue"] = str(entry["sound"]["cue"])
        if entry.get("view"):
            row["view"] = str(entry["view"])
        if entry.get("cmd"):
            row["cmd"] = str(entry["cmd"])
        rows.append((str(entry.get("at") or ""), row))
    rows.sort(key=lambda r: r[0])
    return [row for _at, row in rows]


def _packed_sheets(doc: dict, chosen: list[str]) -> dict[str, tuple[str, dict]]:
    """{clip: (file name, frame layout)} for each approved sheet the sheet
    action packed on a carried step (issue #3049), while its clip stays approved."""
    from depthdriver.core import pictures as picreg

    entries = [e for e in picreg.registry(doc).values() if isinstance(e, dict) and e.get("state") == "approved"]
    clips = {e.get("clip") for e in entries if e.get("clip")}
    out: dict[str, tuple[str, dict]] = {}
    for e in entries:
        clip, layout, standing = e.get("sheet_of"), e.get("layout"), picreg.picture_file(e)
        if clip in clips and isinstance(layout, dict) and standing and e.get("step") in chosen:
            out[str(clip)] = (Path(str(standing)).name, layout)
    return dict(sorted(out.items()))


def _lifted_pictures(doc: dict) -> tuple[dict[str, dict],
                                          dict[tuple[str, str], dict],
                                          dict[str, dict]]:
    """The approved registry entries the contract's lifts name, as the
    entries themselves: per panel, per (panel, layer) and per view,
    the newest registered winning — the one scan _panel_set and
    _view_set both read, kept in one place so the export's standing
    check (Store._check_named_pictures) reads the same winners the
    lifts name."""
    from depthdriver.core import pictures as picreg

    panels: dict[str, dict] = {}
    layers: dict[tuple[str, str], dict] = {}
    views: dict[str, dict] = {}
    for entry in picreg.registry(doc).values():
        if not isinstance(entry, dict) or entry.get("state") != "approved":
            continue
        if not picreg.picture_file(entry):
            continue
        panel = entry.get("panel")
        if panel:
            if entry.get("layer"):
                layers[(str(panel), str(entry["layer"]))] = entry
            else:
                panels[str(panel)] = entry
        view_for = entry.get("view_for")
        if view_for:
            views[str(view_for)] = entry
    return panels, layers, views


def _view_set(doc: dict, chosen: list[str]) -> dict | None:
    """The linked view set a subject declares (a building's exterior/interior
    pictures and the doors between them), lifted from the first chosen section
    that declares one: its `views` table names each view and its role, its
    `entries` table says which door leads to which view. A view's `picture` is
    the file name of its newest approved picture inside the subject's own art
    folder (subjects/<type>/<id>/), present only when one is approved — a view
    without one is declared but not yet made, and the game reads it as such.
    A declaration of the wrong shape stays out, like every lift."""
    declared: list[dict] | None = None
    entries: list[dict] = []
    for name in chosen:
        data = _section_data(doc, name, chosen)
        raw = data.get("views")
        if not (isinstance(raw, list) and raw
                and all(isinstance(v, dict) and isinstance(v.get("id"), str) and v["id"].strip() for v in raw)):
            continue
        declared = []
        for v in raw:
            row: dict = {"id": str(v["id"]).strip()}
            if isinstance(v.get("role"), str) and v["role"].strip():
                row["role"] = v["role"].strip()
            declared.append(row)
        raw_entries = data.get("entries")
        if isinstance(raw_entries, list):
            for e in raw_entries:
                if (isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"].strip()
                        and isinstance(e.get("view"), str) and e["view"].strip()):
                    entry = {"name": e["name"].strip(), "view": e["view"].strip()}
                    if isinstance(e.get("at"), str) and e["at"].strip():
                        entry["at"] = e["at"].strip()
                    entries.append(entry)
        break
    if declared is None:
        return None
    from depthdriver.core import pictures as picreg

    _panels, _layers, view_entries = _lifted_pictures(doc)
    pictures = {vid: Path(str(picreg.picture_file(entry))).name
                for vid, entry in view_entries.items()}
    for row in declared:
        if row["id"] in pictures:
            row["picture"] = pictures[row["id"]]
    return {"views": declared, "entries": entries}


def _panel_set(doc: dict, chosen: list[str]) -> list[dict] | None:
    """The panel set a subject declares (a story scene's panels), lifted from
    the first chosen section that declares one: its `panels` table names each
    panel. An ordinary panel's `picture` is the file name of its newest
    approved picture inside the subject's own art folder (subjects/<type>/<id>/),
    present only when one is approved — a panel without one is declared but
    not yet made, and the game reads it as such.

    A character-slot panel carries a `slot` instead of a picture: the slot's
    name (the row's own, or "player" when the row leaves it blank), its
    placement in the panel frame (x, y and scale, each present when the row
    fills it in), and the file names of its approved layers — behind, front
    and mask, each present when that layer is approved. The game stacks the
    behind layer, the player's own character render at the placement, and
    the front layer, clipped by the mask. A declaration of the wrong shape
    stays out, like every lift."""
    declared: list[dict] | None = None
    rows: dict[str, dict] = {}
    for name in chosen:
        data = _section_data(doc, name, chosen)
        raw = data.get("panels")
        if not (isinstance(raw, list) and raw
                and all(isinstance(p, dict) and isinstance(p.get("id"), str) and p["id"].strip() for p in raw)):
            continue
        declared = []
        for p in raw:
            pid = str(p["id"]).strip()
            declared.append({"id": pid})
            rows[pid] = p
        break
    if declared is None:
        return None
    from depthdriver.core import pictures as picreg

    panel_entries, layer_entries, _views = _lifted_pictures(doc)
    pictures = {pid: Path(str(picreg.picture_file(entry))).name
                for pid, entry in panel_entries.items()}
    layers = {key: Path(str(picreg.picture_file(entry))).name
              for key, entry in layer_entries.items()}
    for entry in declared:
        src = rows[entry["id"]]
        if str(src.get("player") or "absent") != "slot":
            if entry["id"] in pictures:
                entry["picture"] = pictures[entry["id"]]
            continue
        slot: dict = {"name": str(src.get("slot") or "").strip() or "player"}
        for key, short in (("slot_x", "x"), ("slot_y", "y"), ("slot_scale", "scale")):
            val = src.get(key)
            if isinstance(val, bool):
                continue
            if isinstance(val, (int, float)):
                slot[short] = val
            elif isinstance(val, str):
                try:
                    slot[short] = float(val)
                except ValueError:
                    pass
        for layer in ("behind", "front", "mask"):
            if (entry["id"], layer) in layers:
                slot[layer] = layers[(entry["id"], layer)]
        entry["slot"] = slot
    return declared
