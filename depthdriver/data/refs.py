"""Reference pictures: a subject's pool, and the planned tree it fills.

The pool is the pictures a subject owns as references, kept as data on the
record (`refs.pool`): each entry names a file (a path relative to the
game's content folder), the family and slot it sits in when it is placed,
and where it came from (`provided`, `generated`, `kept`). An entry with no
family and slot is loose — in the pool, unplanned.

The tree is planned, not stored: reference families (`dd.ref-families/1`)
declare named slots per kind of subject — identity, expressions,
reactions, actions, states, detail in the shipped set — and a subject's
tree is those families computed against its pool. A filled slot has
entries; a core slot with none is a gap; an optional slot with none is
one the plan proposes. Rank is structural: the identity family's slots
are the primary references because the family is what it is, never
because an entry claims a flag.

Files live in the subject's own folder. A picture added from elsewhere
is copied into `subjects/<type>/<id>/pool/` — one canonical home,
committed with the game (Vira's ruling on #726); a picture already inside
the subject's folder is named where it sits. The studio's upload places
files automatically through the same verb, so the common case is one act.

Selection — which refs a run is fed — lives here too, as `assemble_refs`:
the layers this system builds are the per-request pick and the game
default (the identity family), over the style lock's refs as the floor.
Rules (ref_rules) and workflow/brick associations are later slices and
will speak between the pick and the default. The `dd check` sweep at the
bottom keeps the pool honest (a named file that is not there is a
problem; a picture sitting in the pool folder that no entry names is a
note).
"""
from __future__ import annotations

import shutil
from pathlib import Path

from depthdriver import yamlio
from depthdriver.config.host import who
from depthdriver.config.load import Game
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core import catalog
from depthdriver.core.store import Store

FAMILIES_SCHEMA = "dd.ref-families/1"
FAMILIES_FILE = "ref-families.yaml"
POOL_DIR = "pool"
PIC_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
SOURCES = ("provided", "generated", "kept")


# ---- families ------------------------------------------------------------------

def load_families(game: Game) -> dict:
    """The reference families in force: the shipped set, with the game's own
    `depthdriver/ref-families.yaml` replacing a family whole when it uses the
    same id, and adding new families with new ids.

    Refuses in plain words when either file is malformed, a family repeats a
    slot, or a family the game declares names a type the game does not have
    (a shipped family naming a type this game never made simply plans
    nothing for it — the starter's types are a starting set, not a promise).
    """
    shipped = catalog.ref_families()
    problems = validate_schema(shipped, "ref-families", "the shipped reference families")
    if problems:
        raise ValueError("; ".join(problems))
    families: list[dict] = [dict(f) for f in shipped.get("families") or []]
    path = game.content / FAMILIES_FILE
    if path.is_file():
        doc = yamlio.load(path) or {}
        problems = validate_schema(doc, "ref-families", FAMILIES_FILE)
        if problems:
            raise ValueError("; ".join(problems))
        for fam in doc.get("families") or []:
            _check_family(game, fam)
            for i, old in enumerate(families):
                if old["id"] == fam["id"]:
                    families[i] = fam
                    break
            else:
                families.append(fam)
    return {"schema": FAMILIES_SCHEMA, "families": families}


def _check_family(game: Game, fam: dict) -> None:
    """One game-declared family's own problems, in plain words."""
    types = fam.get("types")
    if isinstance(types, list):
        for t in types:
            if t not in game.types:
                raise ValueError(f"ref-families.yaml: family {fam['id']!r} names unknown type {t!r}")
    seen: set[str] = set()
    for slot in fam.get("slots") or []:
        if slot["id"] in seen:
            raise ValueError(f"ref-families.yaml: family {fam['id']!r} lists slot {slot['id']!r} twice")
        seen.add(slot["id"])


def family_for(families: dict, family_id: str) -> dict | None:
    for fam in families.get("families") or []:
        if fam["id"] == family_id:
            return fam
    return None


def families_for_type(families: dict, type_id: str) -> list[dict]:
    """The families that plan for one type, in declaration order."""
    out = []
    for fam in families.get("families") or []:
        types = fam.get("types")
        if types == "all" or (isinstance(types, list) and type_id in types):
            out.append(fam)
    return out


# ---- the record's pool -----------------------------------------------------------

def _doc(store: Store, type_id: str, subject_id: str) -> dict:
    """One record, with get()'s refusals (this module cannot import the data
    package it belongs to, so the three lines live here too)."""
    if type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    doc = store.load(subject_id)
    if doc["type"] != type_id:
        raise ValueError(f"{subject_id} is a {doc['type']}, not a {type_id}")
    return doc


def _refs_of(doc: dict) -> dict:
    """The record's refs block; Store validation fills it on load, so a plain
    dict is always here — the fallback is for records read raw."""
    refs = doc.get("refs")
    if not isinstance(refs, dict):
        refs = doc["refs"] = {"pool": [], "ref_rules": [], "slots": [], "sample": None}
    if not isinstance(refs.get("pool"), list):
        refs["pool"] = []
    return refs


def subject_folder(store: Store, type_id: str, subject_id: str) -> Path:
    """The subject's own folder, where its kept art and its pool live."""
    return store.lay.subjects / type_id / subject_id


def _content_root(store: Store) -> Path:
    """Where record paths are relative to: the content folder (the subjects
    folder's parent, in both the real and the simulated layout)."""
    return store.lay.subjects.parent


def _abs(store: Store, entry_path: str) -> Path:
    return _content_root(store) / entry_path


def _rel(store: Store, path: Path) -> str:
    return path.resolve().relative_to(_content_root(store).resolve()).as_posix()


def _find_entry(doc: dict, name: str) -> dict:
    """One pool entry named by its record path, or by its file name when
    exactly one entry carries it. Refuses in plain words otherwise."""
    pool = _refs_of(doc)["pool"]
    for entry in pool:
        if entry.get("path") == name:
            return entry
    named = [e for e in pool if Path(str(e.get("path") or "")).name == name]
    if len(named) == 1:
        return named[0]
    if len(named) > 1:
        raise ValueError(f"more than one ref is called {name!r} — name it by its full path: "
                         + ", ".join(str(e["path"]) for e in named))
    raise ValueError(f"no ref {name!r} in {doc['id']}'s pool — add it first")


def _check_placement(game: Game, type_id: str, family: str | None, slot: str | None) -> None:
    """A placement must name a real family and slot of the subject's plan:
    both or neither, the family plans for this type, the slot is in it."""
    if family is None and slot is None:
        return
    if family is None:
        raise ValueError("a slot needs its family: name the family as well")
    if slot is None:
        raise ValueError(f"name the slot as well — a ref sits in a slot of {family}, or in the loose pool")
    families = load_families(game)
    fam = family_for(families, family)
    if fam is None:
        known = ", ".join(f["id"] for f in families.get("families") or [])
        raise ValueError(f"no reference family {family!r} — the families are: {known}")
    if fam not in families_for_type(families, type_id):
        raise ValueError(f"the {family} family does not plan for a {type_id}")
    if slot not in [s["id"] for s in fam.get("slots") or []]:
        known = ", ".join(s["id"] for s in fam.get("slots") or [])
        raise ValueError(f"the {family} family has no slot {slot!r} — its slots are: {known}")


def _sign(doc: dict, by: str | None) -> None:
    """Record who wrote, from --by or the host file's [me] name; skip when unknown."""
    name = (by or "").strip() or who()
    if name:
        doc["updated_by"] = name


# ---- reading: the computed tree ----------------------------------------------------

def ref_tree(store: Store, type_id: str, subject_id: str) -> dict:
    """One subject's pool against its plan: the tree the Refs page shows.

    Every family that plans for the subject's type, its slots in order, each
    slot's state — `filled` (entries sit in it), `gap` (a core slot, empty),
    `proposed` (an optional slot, empty: the plan proposes it, nothing is
    owed) — and the loose pool (entries placed nowhere, plus any entry whose
    placement the current plan no longer knows). Each entry says whether its
    file is there. Emptiness is computed here, never stored, so the tree
    cannot drift from the pool it describes.
    """
    doc = _doc(store, type_id, subject_id)
    refs = _refs_of(doc)
    entries = []
    for entry in refs["pool"]:
        item = dict(entry)
        item["exists"] = _abs(store, str(entry.get("path") or "")).is_file()
        entries.append(item)
    placed: dict[tuple[str, str], list[dict]] = {}
    loose: list[dict] = []
    for item in entries:
        if item.get("family") and item.get("slot"):
            placed.setdefault((str(item["family"]), str(item["slot"])), []).append(item)
        else:
            loose.append(item)
    families = []
    counts = {"pool": len(entries), "filled": 0, "gaps": 0, "proposed": 0}
    for fam in families_for_type(load_families(store.game), type_id):
        slots = []
        for slot in fam.get("slots") or []:
            held = placed.pop((fam["id"], slot["id"]), [])
            if held:
                state = "filled"
                counts["filled"] += 1
            elif slot.get("core"):
                state = "gap"
                counts["gaps"] += 1
            else:
                state = "proposed"
                counts["proposed"] += 1
            slots.append({"id": slot["id"], "label": slot.get("label") or slot["id"],
                          "words": slot.get("words") or "", "core": bool(slot.get("core")),
                          "state": state, "entries": held})
        families.append({"id": fam["id"], "label": fam.get("label") or fam["id"],
                         "about": fam.get("about") or "", "slots": slots})
    # Placements the current plan no longer knows (a family file changed
    # under them) stay visible with the loose pool rather than vanishing.
    for held in placed.values():
        loose.extend(held)
    return {"subject": {"id": doc["id"], "type": doc["type"], "name": doc["name"]},
            "sample": refs.get("sample"), "families": families,
            "loose": loose, "pool": entries, "counts": counts}


# ---- selection: what one run is fed ------------------------------------------------

def run_pool(store: Store, type_id: str, subject_id: str) -> list[dict]:
    """The subject's pool as the run assembly reads it: every entry with its
    record path, family/slot/source, the file on disk (absolute) and whether
    it is there. Pool order is the record's order."""
    doc = _doc(store, type_id, subject_id)
    out = []
    for entry in _refs_of(doc)["pool"]:
        path = str(entry.get("path") or "")
        file = _abs(store, path)
        out.append({"path": path, "name": Path(path).name,
                    "family": entry.get("family"), "slot": entry.get("slot"),
                    "source": entry.get("source"), "file": file,
                    "exists": file.is_file()})
    return out


def identity_entries(store: Store, type_id: str, subject_id: str) -> list[dict]:
    """The game default layer: the subject's identity entries in the plan's
    own order — the identity family's slots in declaration order, pool order
    within a slot. Identity leads a run's references because the first
    reference slot of a multi-ref run is read as the figure: the identity
    family's slots ARE the primary references, as data, never a flag."""
    families = load_families(store.game)
    fam = family_for(families, "identity")
    if fam is None or fam not in families_for_type(families, type_id):
        return []
    pool = run_pool(store, type_id, subject_id)
    out = []
    for slot in fam.get("slots") or []:
        out.extend(e for e in pool if e["family"] == "identity" and e["slot"] == slot["id"])
    return out


def _named(pool: list[dict], name: str) -> dict | None:
    """One pool entry named by its record path, or by its file name when
    exactly one entry carries it (the `_find_entry` rule, on read entries)."""
    for entry in pool:
        if entry["path"] == name:
            return entry
    named = [e for e in pool if e["name"] == name]
    return named[0] if len(named) == 1 else None


def assemble_refs(store: Store, type_id: str, subject_id: str, style_refs,
                  *, pick=None, drop=None, room: int | None = None,
                  refuse_overflow: bool = False) -> dict:
    """Assemble the reference pictures one run is fed, in layer order.

    The layers, highest first (design §4 — rules and associations are
    later slices and will speak between the pick and the default):

    1. **the per-request pick** — pool entries the user named for this run
       alone, in the order they named them;
    2. **the game default** — the subject's identity entries, in plan
       order;
    3. **the style lock's refs** — `style_refs`, the composed paths, as
       the floor beneath everything.

    A picture named by two layers is fed once, credited to the higher
    layer. `drop` names refs to leave out of this run (pool entries by
    path or file name, style refs by path or file name); a name in both
    the pick and the drop, a pick naming no pool entry, a pick whose file
    is not there, and a drop naming nothing the run would be fed are all
    refused in plain words — a run must never silently feed, or silently
    not feed, a picture somebody named. A default entry whose file is not
    there is skipped with a warning (the pool check flags the entry; the
    run can still be made from the rest).

    `room` is how many of the workflow's picture slots the references may
    fill (the run's working pictures keep theirs first — they are not
    references). When the assembly outnumbers the room, it is trimmed
    from the bottom — style refs first, then the default, then the pick,
    each dropped ref named in `dropped` and in a warning. With
    `refuse_overflow` (a run carrying no working pictures, the case §4
    states), a pick + identity that alone outnumber the room refuse the
    run in plain words instead of being trimmed.

    Returns {"fed": [...], "dropped": [...], "warnings": [...]}: fed and
    dropped entries are {"path", "name", "chose", "family", "slot",
    "file"} — `path` the record path for a pool entry, the content-
    relative path (else the path as composed) for a style ref; `chose`
    is "pick", "default" or "style".
    """
    pool = run_pool(store, type_id, subject_id)
    pick_names = [str(n).strip() for n in pick or [] if str(n).strip()]
    drop_names = [str(n).strip() for n in drop or [] if str(n).strip()]

    picked: list[dict] = []
    for name in pick_names:
        entry = _named(pool, name)
        if entry is None:
            raise ValueError(f"no ref {name!r} in {subject_id}'s pool — "
                             f"the pick names pool entries, by their path or file name")
        if not entry["exists"]:
            raise ValueError(f"the picked ref {name!r} names a file that is not there "
                             f"({entry['path']}) — the run would be fed a hole; "
                             f"dd check flags the pool entry")
        if entry not in picked:
            picked.append(entry)

    style_in = []
    for raw in style_refs or []:
        path = Path(raw)
        style_in.append({"path": _style_record_path(store, path), "name": path.name,
                         "chose": "style", "family": None, "slot": None, "file": path})

    def dropped_by_name(entry: dict) -> bool:
        return entry["path"] in drop_names or entry["name"] in drop_names

    default = identity_entries(store, type_id, subject_id)
    for name in drop_names:
        named = _named(pool, name)
        if named is not None and named in picked:
            raise ValueError(f"ref {name!r} is named both to use and to leave out of this run — "
                             f"name it once")
        if not (any(dropped_by_name(e) for e in picked + default)
                or any(dropped_by_name(e) for e in style_in)):
            raise ValueError(f"no ref {name!r} is going into this run, so there is nothing "
                             f"to leave out")

    warnings: list[str] = []
    fed: list[dict] = []
    seen_files: set[Path] = set()

    def offer(entry: dict, chose: str) -> None:
        key = entry["file"].resolve()
        if key in seen_files:
            return  # named by two layers: fed once, credited to the higher
        seen_files.add(key)
        fed.append({**entry, "chose": chose})

    for entry in picked:
        if not dropped_by_name(entry):
            offer(entry, "pick")
    for entry in default:
        if dropped_by_name(entry):
            continue
        if not entry["exists"]:
            warnings.append(f"{subject_id}'s identity ref {entry['name']} names a file that "
                            f"is not there, so it was not fed — dd check flags the pool entry")
            continue
        offer(entry, "default")
    for entry in style_in:
        if not dropped_by_name(entry):
            offer(entry, "style")

    dropped: list[dict] = []
    if room is not None and len(fed) > room:
        if refuse_overflow:
            core = [e for e in fed if e["chose"] in ("pick", "default")]
            if len(core) > room:
                names = ", ".join(e["name"] for e in core)
                raise ValueError(f"the refs this run must lead with — {names} — are "
                                 f"{len(core)} pictures, but the workflow takes {room} "
                                 f"reference picture(s); leave some out for this run, "
                                 f"or use a workflow with more picture slots")
        # Trim from the bottom: the floor goes first, then the default,
        # then the pick — the user's own words for this run are the last
        # thing a run gives up, and every drop is named, never silent.
        for layer in ("style", "default", "pick"):
            for entry in list(reversed(fed)):
                if len(fed) <= room:
                    break
                if entry["chose"] == layer:
                    fed.remove(entry)
                    dropped.append(entry)
            if len(fed) <= room:
                break
        dropped.reverse()
    return {"fed": fed, "dropped": dropped, "warnings": warnings}


def _style_record_path(store: Store, path: Path) -> str:
    """A style ref's path as the run record names it: relative to the
    content root when it lives under it, else the path as composed."""
    try:
        return path.resolve().relative_to(_content_root(store).resolve()).as_posix()
    except ValueError:
        return str(path)


# ---- writing: the verbs --------------------------------------------------------------

def add_ref(store: Store, type_id: str, subject_id: str, source,
            family: str | None = None, slot: str | None = None,
            source_kind: str = "provided", by: str | None = None) -> dict:
    """Add one picture to a subject's pool, placed in a slot when named.

    `source` is a picture's path on this machine. A picture already inside
    the subject's folder is named where it sits; any other is copied into
    the pool folder (`subjects/<type>/<id>/pool/`) — one canonical home,
    committed with the game. Adding the same picture again changes nothing
    when it already sits where it was asked to sit, and refuses in plain
    words when it sits somewhere else (place it instead). Nothing is
    written on a refusal.
    """
    doc = _doc(store, type_id, subject_id)
    if source_kind not in SOURCES:
        raise ValueError(f"a ref's source is one of {', '.join(SOURCES)}")
    _check_placement(store.game, type_id, family, slot)
    src = Path(source)
    if not src.is_file():
        raise ValueError(f"no picture at {source}")
    if src.suffix.lower() not in PIC_EXTS:
        raise ValueError("references are pictures: add a png, jpg or webp")
    folder = subject_folder(store, type_id, subject_id)
    if folder.resolve() in src.resolve().parents or src.resolve().parent == folder.resolve():
        entry_path = _rel(store, src)
    else:
        pool_dir = folder / POOL_DIR
        pool_dir.mkdir(parents=True, exist_ok=True)
        dest = pool_dir / src.name
        if dest.exists() and dest.read_bytes() != src.read_bytes():
            stem, suffix, n = src.stem, src.suffix, 2
            while dest.exists() and dest.read_bytes() != src.read_bytes():
                dest = pool_dir / f"{stem}-{n}{suffix}"
                n += 1
        if not dest.exists():
            shutil.copyfile(src, dest)
        entry_path = _rel(store, dest)
    refs = _refs_of(doc)
    for entry in refs["pool"]:
        if entry.get("path") == entry_path:
            if (entry.get("family"), entry.get("slot")) == (family, slot):
                return doc  # already in the pool, where it was asked to sit
            where = (f"in {entry['family']}/{entry['slot']}" if entry.get("family")
                     else "in the loose pool")
            raise ValueError(f"that picture is already in {subject_id}'s pool ({where}) — "
                             f"place it instead of adding it again")
    entry = {"path": entry_path, "source": source_kind}
    if family is not None:
        entry["family"] = family
        entry["slot"] = slot
    refs["pool"].append(entry)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def place_ref(store: Store, type_id: str, subject_id: str, name: str,
              family: str | None = None, slot: str | None = None,
              by: str | None = None) -> dict:
    """Put one pool picture in a slot, or back in the loose pool (no family).

    Manual assignment is the user's word over the system's: it is how a
    slot the plan left empty, or a generated fill (a later slice), gets the
    picture the user actually means. Nothing else about the entry changes.
    """
    doc = _doc(store, type_id, subject_id)
    _check_placement(store.game, type_id, family, slot)
    entry = _find_entry(doc, name)
    if family is None:
        entry.pop("family", None)
        entry.pop("slot", None)
    else:
        entry["family"] = family
        entry["slot"] = slot
    _sign(doc, by)
    return store.save(doc, propagate=False)


def remove_ref(store: Store, type_id: str, subject_id: str, name: str,
               by: str | None = None) -> dict:
    """Take one picture out of the pool.

    The entry goes; a file the pool itself holds (one copied into the pool
    folder) goes with it — leaving it would manufacture the very drift the
    check sweep reports. A file elsewhere in the subject's folder is the
    subject's own art and stays. Removing the sample source clears the
    sample with it.
    """
    doc = _doc(store, type_id, subject_id)
    refs = _refs_of(doc)
    entry = _find_entry(doc, name)
    refs["pool"] = [e for e in refs["pool"] if e is not entry]
    if refs.get("sample") == entry.get("path"):
        refs["sample"] = None
    path = _abs(store, str(entry.get("path") or ""))
    pool_dir = (subject_folder(store, type_id, subject_id) / POOL_DIR).resolve()
    if path.resolve().parent == pool_dir:
        path.unlink(missing_ok=True)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def seed_ref(store: Store, type_id: str, subject_id: str, name: str,
             slot: str = "front", by: str | None = None) -> dict:
    """Name one pool picture as the subject's sample source: "this is her."

    The sample is the picture generated fills will be made from, and the
    one entry the system will never propose replacing. A sample that sits
    loose is also filed into the identity family — the slot it depicts,
    the front by default — so the subject has an identity the moment it is
    seeded; a sample already placed keeps its place.
    """
    doc = _doc(store, type_id, subject_id)
    entry = _find_entry(doc, name)
    refs = _refs_of(doc)
    refs["sample"] = entry["path"]
    if not entry.get("family"):
        _check_placement(store.game, type_id, "identity", slot)
        entry["family"] = "identity"
        entry["slot"] = slot
    _sign(doc, by)
    return store.save(doc, propagate=False)


# ---- the check sweep (#737) -----------------------------------------------------------

def ref_pool_problems(store: Store) -> list[str]:
    """Plain-words problems with reference pools, for `dd check`.

    A pool entry naming a file that is not there is a problem — every run
    fed that ref would be fed a hole — and so is the same picture listed
    twice in one pool. Records are read as written, so a subject whose
    record cannot be loaded is still judged on what its pool claims.
    """
    out: list[str] = []
    for entry_row in store.list_subjects():
        try:
            doc = store.load_raw(entry_row["id"])
        except (ValueError, OSError):
            continue
        refs = doc.get("refs")
        if not isinstance(refs, dict) or not isinstance(refs.get("pool"), list):
            continue
        seen: set[str] = set()
        for entry in refs["pool"]:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                continue
            path = entry["path"]
            if path in seen:
                out.append(f"{doc['type']}/{doc['id']}: ref {path} is listed twice in the pool")
            seen.add(path)
            if not _abs(store, path).is_file():
                out.append(f"{doc['type']}/{doc['id']}: ref {path} names a file that is not there")
    return out


def ref_pool_notes(store: Store) -> list[str]:
    """Plain-words notes on reference pools, for `dd check`.

    A picture sitting in a subject's pool folder that no entry names is
    drift the store cannot see — the pool folder exists only for pool
    copies, so anything unnamed there is either a ref nobody recorded or a
    file nobody needs. A note, not a problem: a file mid-harvest is
    legitimate, and the fix (add it, or take it out) is the user's.
    """
    out: list[str] = []
    for entry_row in store.list_subjects():
        try:
            doc = store.load_raw(entry_row["id"])
        except (ValueError, OSError):
            continue
        refs = doc.get("refs")
        named = set()
        if isinstance(refs, dict) and isinstance(refs.get("pool"), list):
            named = {str(e.get("path")) for e in refs["pool"] if isinstance(e, dict)}
        pool_dir = subject_folder(store, doc["type"], doc["id"]) / POOL_DIR
        if not pool_dir.is_dir():
            continue
        for path in sorted(pool_dir.iterdir()):
            if path.is_file() and path.suffix.lower() in PIC_EXTS and _rel(store, path) not in named:
                out.append(f"{doc['type']}/{doc['id']}: {path.name} sits in the pool folder "
                           f"but no ref names it — add it or take it out")
    return out
