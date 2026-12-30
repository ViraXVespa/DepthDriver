"""Reference pictures: a subject's pool, and the planned tree it fills.

The pool is the pictures a subject owns as references, kept as data on the
record (`refs.pool`): each entry names a file (a path relative to the
game's content folder), the family and slot it sits in when it is placed,
and where it came from (`provided`, `generated`, `kept`, `external`). An entry with no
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
the layers are the per-request pick, then the workflow/brick associations
(a `refs:` declaration on a workflow's catalog entry, on a brick file,
or on one step of a brick — the machinery declaring the pictures it works
from, fed without anyone remembering to add them), then the subject's
selection rules and its type's (Situations — `ref_rules` on the record
and in the type's declaration), then the game default (the identity
family), over the style lock's refs as the floor. The `dd check` sweep at
the bottom keeps the pool honest (a named file that is not there is a
problem; a picture sitting in the pool folder that no entry names is a
note).

Gap fills (slice 4) are recorded here too: `refs.fills` is the record of
every fill DD generated for a slot — where it stands (proposed, approved,
rejected, or an attempt the checks turned back) and, for a rejection, why.
The generation itself lives in `depthdriver.drivers.ref_fill`; this
module holds the bookkeeping every surface shares: which gaps are worth
filling, the auto-accept reading, and the approve/reject verbs.

Slice 6 completes the extensibility the design promised: a game declares
its own families through the surfaces (the studio editor, the CLI, and
the MCP tools — all one set of verbs here), and a hand-written references
note from the pre-pool audits lifts into real pool entries through
`lift_facet_refs`.

Design changes (#1100) close the pool's last silent hole: a slot holds
exactly one **current** entry, so seating a picture in an occupied slot
marks the previous occupant **superseded** (kept, dated, with the writer
and the replacing entry named), and a recorded **design change** — the
design prose rewritten, or a primary (identity) reference superseded or
replaced — stamps every other current entry as predating it, so the
tree, the needs map and the fill sweep can all say which pictures the
design has moved past.

Signature expressions (#1215) are the subject-level counterpart of the
game's families: under Vira's ruling — "core enum plus free-form
signatures" — the expressions family's slots stay the closed core
vocabulary, and a subject may declare signature expressions of its own
in `refs.slots`, free-form names the vocabulary cannot hold. A declared
signature is a slot of that subject's expressions family for every
purpose here: filing, the tree, Situations, fills.

Pool tags (#2561) are the pool's per-entry dimension: each entry may
carry `tags`, free-form words a classification of the pool is recorded
in — by form, by treatment, by any dimension a packet would select
on. The words are the game's own vocabulary, open by design the way
signatures are: the sort a game makes of its pool cannot be legislated
here. Tags are written at filing (`add_ref`) or onto a standing entry
(`tag_ref` — how a sort is recorded), ride the run read (`run_pool`,
a video's frames carrying the video's), and are selectable: a run's
pick naming a tag is fed every current entry carrying it.

Plates (#2896) are pool entries with kind: plate — a full-figure
picture of the subject on a flat, keyable ground, the material a
scene's layers are composited from. Like a motion reference a plate
fills no slot and supersedes nothing; unlike one it IS a picture, so
a run whose pick names one of its tags is fed it — the form a panel
names resolves to the plate carrying that form tag, and a plate
carrying no form tag is the subject's general plate. The general
plate is the plate channel for a placement that names no form
(issue #3079): a scene's composite lays a formless placement from
the subject's general plate before its approved picture — the
plate is the material compositing is made from, and the formless
placement is the case the general plate stands for. It answers no
form by name: a placement naming a form resolves only through the
entry carrying that form's tag, never through the general plate.
A plate is filed
with the mark (`add_ref`) or a standing entry is marked (`plate_ref`).
Registration keys the plate (#3081): the acts that make a picture a
plate — filing with the mark, marking a standing entry, replacing a
plate entry's bytes — run the plate keying pass
(`imaging/platekey.py`) over the filed picture, so a plate cropped
from a cast sheet stands keyed clean, carrying no keying residue
(no white wedge, no crop bar, no edge halo) into the composites
that lay it, the way a plate generated on a saturated ground does.
The pass's account rides the entry as its `keying` record — the
ground it read, the sheet furniture it dropped, the form it found
the picture in. A picture the pass cannot key stands as filed,
named `unkeyed` in its account; a filing whose bytes do not decode
as a picture stands under the record's word alone, as before.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
from pathlib import Path

from depthdriver import yamlio
from depthdriver.config.host import who
from depthdriver.config.load import Game
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.store import Store
from depthdriver.grammar import now

FAMILIES_SCHEMA = "dd.ref-families/1"
FAMILIES_FILE = "ref-families.yaml"
POOL_DIR = "pool"
FILLS_DIR = "refs"
PIC_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
# Motion references (issue #1213): a subject's idle loops and walk
# cycles are references too, filed in the same pool with kind: video
# on their entries. A run is fed pictures, so a video reaches one as
# frames extracted from it: run_pool expands a current video entry
# into its derived frames, in the video's own pool place (the
# consumption path, stage 2 of the #1213 fix). The pool, the tree
# and the sweep treat the video itself as a first-class file.
VID_EXTS = {".mp4"}
REF_EXTS = PIC_EXTS | VID_EXTS
SOURCES = ("provided", "generated", "kept", "external")
FILL_STATES = ("proposed", "approved", "rejected", "failed", "unjudged")


# ---- families ------------------------------------------------------------------
#
# Validation has exactly two gates, one per direction. On read, the loaders
# below are the gate: the shipped catalog is schema-checked in
# `_shipped_families`, the game's own file in `_game_families_doc`, and
# `_families_in_force` runs both once per read — no reader re-validates a
# file another reader in the same call already checked. On write,
# `validate_family` is the gate: one declaration, judged before it lands.
# A family's own facts (its types exist, no slot twice) are `_check_family`,
# shared by both gates.


# ---- the shipped catalog, handed in --------------------------------------------
# The store side may not reach into the machinery's catalog module
# (issue #1794), so the shipped catalog's reads ride on the Game:
# load_game hands them in at the load. A game that never came through
# load_game carries none of them, and a read that needs them refuses
# in plain words rather than reaching back across the layers.

def _shipped_ref_families(game: Game) -> dict:
    doc = game.shipped_ref_families
    if doc is None:
        raise ValueError("this game was loaded without its shipped catalog — "
                         "load it through load_game, which hands the catalog in")
    return doc


def _shipped_workflows(game: Game) -> list[dict]:
    rows = game.shipped_workflows
    if rows is None:
        raise ValueError("this game was loaded without its shipped catalog — "
                         "load it through load_game, which hands the catalog in")
    return rows


def _shipped_workflow(game: Game, workflow_id: str) -> dict | None:
    return next((w for w in _shipped_workflows(game) if w["id"] == workflow_id), None)


def _shipped_kind_words(game: Game) -> dict:
    words = game.shipped_kind_words
    if words is None:
        raise ValueError("this game was loaded without its shipped catalog — "
                         "load it through load_game, which hands the catalog in")
    return words


def _shipped_families(game: Game) -> list[dict]:
    """The shipped catalog's families, schema-checked (the read gate for
    the catalog half of the families data)."""
    shipped = _shipped_ref_families(game)
    problems = validate_schema(shipped, "ref-families", "the shipped reference families")
    if problems:
        raise ValueError("; ".join(problems))
    return [dict(f) for f in shipped.get("families") or []]


def _game_families_doc(game: Game) -> dict | None:
    """The game's own `ref-families.yaml`, loaded and schema-checked, or
    None when the game declares none. The one read gate for the game
    half: every reader of the game's file comes through here."""
    path = game.content / FAMILIES_FILE
    if not path.is_file():
        return None
    doc = yamlio.load(path) or {}
    problems = validate_schema(doc, "ref-families", FAMILIES_FILE)
    if problems:
        raise ValueError("; ".join(problems))
    return doc


def _families_in_force(game: Game) -> tuple[list[dict], set[str]]:
    """One pass over both tiers: (the families in force, the ids the
    game's own file declares). `load_families` returns the merge and
    `families_with_origin` reads the origins off it, so the two never
    validate the same file twice between them."""
    families = _shipped_families(game)
    own: set[str] = set()
    doc = _game_families_doc(game)
    if doc is not None:
        for fam in doc.get("families") or []:
            _check_family(game, fam)
            own.add(fam["id"])
            for i, old in enumerate(families):
                if old["id"] == fam["id"]:
                    families[i] = fam
                    break
            else:
                families.append(fam)
    return families, own


def load_families(game: Game) -> dict:
    """The reference families in force: the shipped set, with the game's own
    `depthdriver/ref-families.yaml` replacing a family whole when it uses the
    same id, and adding new families with new ids.

    Refuses in plain words when either file is malformed, a family repeats a
    slot, or a family the game declares names a type the game does not have
    (a shipped family naming a type this game never made simply plans
    nothing for it — the starter's types are a starting set, not a promise).
    """
    families, _own = _families_in_force(game)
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


# ---- declaring families: the game's own file, written through the surfaces ----
#
# Slice 1 made families two-tier data — a game's depthdriver/ref-families.yaml
# replaces a shipped family whole or adds its own. Slice 6 gives that file
# writers: the same declaration can be made from the studio editor, the CLI
# and the MCP tools, all ending here, so what one surface writes every other
# reads. The file is the game's; the shipped catalog is never written.


def game_families(game: Game) -> list[dict]:
    """The families the game's own file declares, as written (empty when the
    game has no ref-families.yaml). Read raw — the merged reading is
    load_families; this is the editor's view of what the game itself says."""
    doc = _game_families_doc(game)
    if doc is None:
        return []
    return [dict(f) for f in doc.get("families") or []]


def families_with_origin(game: Game) -> list[dict]:
    """Every family in force, with where it comes from: `origin` is
    "shipped" (DepthDriver's catalog, untouched), "game" (the game's own
    invention), or "game-replaces" (the game's file replaces the shipped
    family of that id whole). The editor's and the survey's reading."""
    families, own = _families_in_force(game)
    shipped = {f["id"] for f in _shipped_ref_families(game).get("families") or []}
    out = []
    for fam in families:
        item = dict(fam)
        if fam["id"] in own:
            item["origin"] = "game-replaces" if fam["id"] in shipped else "game"
        else:
            item["origin"] = "shipped"
        out.append(item)
    return out


def validate_family(game: Game, family) -> dict:
    """One family declaration, checked and normalised, or refused in plain
    words. The shape is the catalog's: an id, a label, the types it plans
    for (a list of the game's types, or "all"), and its slots — each an id,
    a label, the words a fill run would need, and a core mark. Judged by
    the shipped schema (ids, required keys, nothing extra) and the game's
    own facts (its types exist; no slot twice)."""
    if not isinstance(family, dict):
        raise ValueError("a family is an object with an id, a label, the types it plans "
                         "for, and its slots")
    doc = {"schema": FAMILIES_SCHEMA, "families": [family]}
    problems = validate_schema(doc, "ref-families", "the family")
    if problems:
        raise ValueError("; ".join(problems))
    _check_family(game, family)
    out: dict = {"id": family["id"], "label": family["label"]}
    if family.get("about"):
        out["about"] = family["about"]
    out["types"] = family["types"]
    slots = []
    for slot in family.get("slots") or []:
        row: dict = {"id": slot["id"], "label": slot["label"]}
        if slot.get("core"):
            row["core"] = True
        if slot.get("words"):
            row["words"] = slot["words"]
        slots.append(row)
    out["slots"] = slots
    return out


def _write_families(game: Game, families: list[dict]) -> dict:
    """Write the game's own families file whole (tmp-then-replace, so a
    crash never leaves half a file)."""
    doc = {"schema": FAMILIES_SCHEMA, "families": families}
    path = game.content / FAMILIES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".yaml.tmp")
    tmp.write_text(yamlio.dumps(doc), encoding="utf-8")
    tmp.replace(path)
    return doc


def set_family(game: Game, family) -> dict:
    """Declare one family in the game's own file: a new id adds a family; an
    id the game already declares is replaced whole; an id a shipped family
    carries replaces the shipped one whole for this game (the two-tier rule,
    now writable). Returns the family as written, with its origin."""
    checked = validate_family(game, family)
    families = game_families(game)
    for i, old in enumerate(families):
        if old["id"] == checked["id"]:
            families[i] = checked
            break
    else:
        families.append(checked)
    _write_families(game, families)
    shipped = {f["id"] for f in _shipped_ref_families(game).get("families") or []}
    return {**checked, "origin": "game-replaces" if checked["id"] in shipped else "game"}


def remove_family(game: Game, family_id: str) -> dict:
    """Take one family out of the game's own file. When the game was
    replacing a shipped family, the shipped one stands again; when the
    family was the game's own, it is gone. A family the game's file does
    not declare cannot be removed — refused in plain words (a shipped
    family can only be replaced, never deleted from the catalog)."""
    families = game_families(game)
    kept = [f for f in families if f["id"] != family_id]
    if len(kept) == len(families):
        shipped = {f["id"] for f in _shipped_ref_families(game).get("families") or []}
        if family_id in shipped:
            raise ValueError(f"the {family_id} family ships with DepthDriver and your game "
                             f"does not replace it — there is nothing of yours to remove; "
                             f"declare your own {family_id} in the game to replace it")
        known = ", ".join(f["id"] for f in load_families(game)["families"]) or "none"
        raise ValueError(f"no reference family {family_id!r} — the families are: {known}")
    _write_families(game, kept)
    shipped = {f["id"] for f in _shipped_ref_families(game).get("families") or []}
    return {"id": family_id, "restored": family_id in shipped}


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
        refs = doc["refs"] = {"pool": [], "ref_rules": [], "slots": [], "sample": None,
                              "fills": [], "design_changes": []}
    if not isinstance(refs.get("pool"), list):
        refs["pool"] = []
    if not isinstance(refs.get("fills"), list):
        refs["fills"] = []
    if not isinstance(refs.get("design_changes"), list):
        refs["design_changes"] = []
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


def _check_placement(game: Game, type_id: str, family: str | None, slot: str | None,
                     signatures: list[dict] | tuple = ()) -> None:
    """A placement must name a real family and slot of the subject's plan:
    both or neither, the family plans for this type, the slot is in it.
    A slot of the expressions family may also be one of the subject's own
    declared signatures (subject_signatures) — free-form by design, where
    the family's own slots are the closed core the check enforces."""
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
    if slot in [s["id"] for s in fam.get("slots") or []]:
        return
    if family == SIGNATURE_FAMILY and slot in [s["id"] for s in signatures]:
        return
    known = ", ".join(s["id"] for s in fam.get("slots") or [])
    raise ValueError(f"the {family} family has no slot {slot!r} — its slots are: {known}")


# ---- signature expressions: the subject's own slots (#1215) ---------------------
#
# Vira's ruling (on #1215, 2026-12-11): "Core enum plus free-form
# signatures." The expressions family's declared slots are the core
# vocabulary — closed, and checked as they always were. Beside them, a
# subject declares signature expressions of its own: the faces that are
# *hers* and no one else's, which the core vocabulary cannot name. A
# signature is free-form by design — its name is checked for shape only,
# never against the vocabulary — and once declared it is a slot like any
# other for that subject: portraits file into it, the tree shows it, a
# Situation can name it. The declaration lives on the record, in
# `refs.slots` — the block the subject schema has always described as
# "its own added slots". Only the expressions family takes signatures;
# every other family's vocabulary stays exactly as its declaration
# leaves it.

SIGNATURE_FAMILY = "expressions"
_SLOT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def subject_signatures(doc: dict) -> list[dict]:
    """One subject's declared signature expressions, in declaration
    order: each {family, id, label, words}, family always the
    expressions family. Read from the record's `refs.slots`; entries of
    any other shape are not signatures and are left alone."""
    out = []
    for entry in _refs_of(doc).get("slots") or []:
        if not isinstance(entry, dict) or entry.get("family") != SIGNATURE_FAMILY:
            continue
        if not isinstance(entry.get("id"), str):
            continue
        out.append({"family": SIGNATURE_FAMILY, "id": entry["id"],
                    "label": str(entry.get("label") or entry["id"]),
                    "words": str(entry.get("words") or "")})
    return out


def _check_signature(game: Game, type_id: str, slot_id, taken: list[dict]) -> dict:
    """One signature declaration, judged, or refused in plain words:
    the name is a slot-shaped word, it is not one of the expressions
    family's own slots (those are the core, already there), and the
    subject has not declared it already. The name's *meaning* is never
    judged — free-form is the point."""
    if not isinstance(slot_id, str) or not _SLOT_ID.match(slot_id):
        raise ValueError(f"a signature's name is a word like 'work-mode' or 'kek-laugh' "
                         f"— got {slot_id!r}")
    families = load_families(game)
    fam = family_for(families, SIGNATURE_FAMILY)
    if fam is None or fam not in families_for_type(families, type_id):
        raise ValueError(f"the {SIGNATURE_FAMILY} family does not plan for a {type_id}, "
                         f"so a {type_id} holds no signatures")
    if slot_id in [s["id"] for s in fam.get("slots") or []]:
        raise ValueError(f"{slot_id!r} is already one of the {SIGNATURE_FAMILY} family's "
                         f"own slots — a signature is a name beyond the family's vocabulary")
    if slot_id in [s["id"] for s in taken]:
        raise ValueError(f"that signature is already declared — {slot_id!r}")
    return {"family": SIGNATURE_FAMILY, "id": slot_id}


def add_signature(store: Store, type_id: str, subject_id: str, slot_id: str,
                  label: str | None = None, words: str | None = None,
                  by: str | None = None) -> dict:
    """Declare one signature expression of a subject's own: a free-form
    name beyond the expressions family's core vocabulary, under which
    the subject's portraits can then be filed like any other slot.
    Nothing is written on a refusal."""
    doc = _doc(store, type_id, subject_id)
    entry = _check_signature(store.game, type_id, slot_id, subject_signatures(doc))
    if label is not None:
        if not isinstance(label, str) or not label.strip():
            raise ValueError("a signature's label is words, or left off")
        entry["label"] = label.strip()
    if words is not None:
        if not isinstance(words, str) or not words.strip():
            raise ValueError("a signature's words are the fill words, or left off")
        entry["words"] = words.strip()
    refs = _refs_of(doc)
    slots = refs.get("slots")
    if not isinstance(slots, list):
        slots = refs["slots"] = []
    slots.append(entry)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def remove_signature(store: Store, type_id: str, subject_id: str, slot_id: str,
                     by: str | None = None) -> dict:
    """Take one of a subject's signature declarations away. Pictures
    filed under it stay in the pool; with the declaration gone the plan
    no longer knows their place, so the tree reads them with the loose
    pool until they are placed again."""
    doc = _doc(store, type_id, subject_id)
    refs = _refs_of(doc)
    slots = refs.get("slots") or []
    kept = [e for e in slots if not (isinstance(e, dict)
                                     and e.get("family") == SIGNATURE_FAMILY
                                     and e.get("id") == slot_id)]
    if len(kept) == len(slots):
        raise ValueError(f"{subject_id} has no signature {slot_id!r} — "
                         f"its signatures are: "
                         f"{', '.join(s['id'] for s in subject_signatures(doc)) or 'none'}")
    refs["slots"] = kept
    _sign(doc, by)
    return store.save(doc, propagate=False)


def _sign(doc: dict, by: str | None) -> None:
    """Record who wrote, from --by or the host file's [me] name; skip when unknown."""
    name = (by or "").strip() or who()
    if name:
        doc["updated_by"] = name


# ---- supersession and design changes (#1100) -----------------------------------
#
# A slot holds exactly one current entry. The plan's slots each name one
# depiction — a view, an expression, a state — and selection feeds a
# slot's entries wholesale (assemble_refs: "pool order within a slot"),
# so two current entries in one slot would both be fed as *the* picture
# of that depiction. Plurality lives in the loose pool and across slots,
# never inside one slot. Every verb that seats an entry in a slot
# (add_ref, place_ref, seed_ref's filing, approve_fill) therefore
# supersedes the slot's previous current entries: they stay in the pool
# as history — flagged, dated, with the writer and the replacing entry
# named — and are never fed to a run.
#
# A design change is the moment a subject's design of record moves: its
# design prose set to new words (the data layer calls note_design_change
# from its set paths), or a primary reference — an identity entry —
# superseded or replaced. The change is recorded on the record
# (refs.design_changes) and stamps every other current entry as
# predating it: a marker a consumer can see, never a deletion. The
# subject also carries the store's soft dirty flag under the reason
# below — the "might need a look" shape — refreshed to the latest
# change's stamp, so a consumer reading the subject sees that it moved.

DESIGN_DIRTY_REASON = "design changed"


def _by_name(by: str | None) -> str:
    """Who is writing, by the _sign rule: the caller's name, else the host's."""
    return (by or "").strip() or who()


def is_current(entry: dict) -> bool:
    """A pool entry a run may be fed: one no newer entry has superseded."""
    return not entry.get("superseded")


def entry_tags(entry: dict) -> list[str]:
    """An entry's tags (#2561): the per-entry dimension's words, in the
    order they were recorded; an entry filed before tags, or never
    tagged, reads with none."""
    return [str(t) for t in entry.get("tags") or []]


def is_video(entry: dict) -> bool:
    """Whether a pool entry is a motion reference (#1213): filed for the
    record, and never a slot's filling — no step's picture need is met
    by the video itself, so wherever the tree or the checks ask what a
    slot holds, a video does not count. A run is another matter:
    run_pool expands a current video into derived frames, which are
    pictures — the tree's fill states speak of the record, not the
    run, and the two never borrow each other's words."""
    return entry.get("kind") == "video"


def is_plate(entry: dict) -> bool:
    """Whether a pool entry stands as a plate (#2896): the subject's
    full-figure picture on a flat, keyable ground, filed for the
    record as compositing material. Like a motion reference it fills
    no slot and supersedes nothing; unlike one it is a picture, so a
    run whose pick names one of its tags is fed it — the form a panel
    names resolves to the plate carrying that form tag."""
    return entry.get("kind") == "plate"


# The families only a cast member carries: a scene's cast is drawn from
# the types these plan for, so a plate need stands core for them.
CAST_FAMILIES = ("expressions", "reactions", "actions")


def cast_types(game: Game) -> set[str]:
    """The subject types a scene's cast is drawn from, under the families
    in force: the types the cast families (expressions, reactions,
    actions) plan for. A family planning for "all" puts "all" in the
    set, and the caller reads it as every type."""
    out: set[str] = set()
    for fam in load_families(game)["families"]:
        if fam["id"] in CAST_FAMILIES:
            types = fam.get("types")
            if types == "all":
                out.add("all")
            elif isinstance(types, list):
                out.update(types)
    return out


def current_entries(doc: dict) -> list[dict]:
    """The record's current pool entries, in pool order."""
    return [e for e in _refs_of(doc)["pool"] if is_current(e)]


def _seat(doc: dict, entry: dict, by: str | None) -> list[dict]:
    """Seat an entry in its slot: the slot's other current entries are
    marked superseded — the stamp, the writer, and this entry's path as
    what replaced them. Returns the entries superseded. The seated
    entry's own marks are cleared: being seated is the word that this
    picture is the slot's now, so a picture deliberately placed back
    into a slot is current again, whatever it predates.

    A video seating supersedes nothing (#1213, the remedy test's A3
    arm): a motion reference filed into an occupied slot left the
    slot's identity pictures superseded, recorded a design change
    against them and stamped the rest of the pool stale — while no run
    could ever be fed the video. A video is the record's, the pictures
    are the run's; filing one must never retire the other, so a video
    takes its seat alongside whatever the slot holds and displaces
    nothing at all — not a picture, and not an earlier video either
    (retiring a motion reference is a removal, done by hand)."""
    family, slot = entry.get("family"), entry.get("slot")
    if not family or not slot:
        return []
    entry.pop("superseded", None)
    entry.pop("predates_design", None)
    if is_video(entry) or is_plate(entry):
        return []
    stamp = now()
    name = _by_name(by)
    out: list[dict] = []
    for other in _refs_of(doc)["pool"]:
        if other is entry or not is_current(other):
            continue
        if other.get("family") == family and other.get("slot") == slot:
            mark: dict = {"at": stamp, "replaced_by": str(entry.get("path") or "")}
            if name:
                mark["by"] = name
            other["superseded"] = mark
            out.append(other)
    return out


def _seat_and_note(doc: dict, entry: dict, family: str | None, slot: str | None,
                   by: str | None) -> list[dict]:
    """Seat an entry and note the design change when the seating retires
    an identity picture: the seat-and-note every seating verb shares.
    Returns the entries superseded, the way `_seat` does."""
    displaced = _seat(doc, entry, by)
    if family == "identity" and displaced:
        note_design_change(doc, "refs",
                           f"the identity/{slot} reference was superseded",
                           by, cause=entry)
    return displaced


def note_design_change(doc: dict, what: str, detail: str, by: str | None = None,
                       cause: dict | None = None) -> dict:
    """Record a design change on a record being written (the caller saves).

    Appends the change to refs.design_changes, stamps every other
    current pool entry as predating it (the entry that caused the
    change — the new primary picture — is of the new design and is not
    stamped; superseded entries are history already), and raises the
    subject's soft "design changed" flag with the change's stamp.
    `what` is "prose" or "refs"; `detail` names what moved, in words.
    Returns the change row."""
    refs = _refs_of(doc)
    stamp = now()
    name = _by_name(by)
    change: dict = {"at": stamp, "what": what, "detail": detail}
    if name:
        change["by"] = name
    refs["design_changes"].append(change)
    for entry in refs["pool"]:
        if entry is cause or not is_current(entry):
            continue
        entry["predates_design"] = stamp
    dirty = doc.setdefault("dirty", {"hard": [], "soft": []})
    for flag in dirty["soft"]:
        if flag.get("reason") == DESIGN_DIRTY_REASON and flag.get("source") == doc["id"]:
            flag["at"] = stamp
            break
    else:
        dirty["soft"].append({"reason": DESIGN_DIRTY_REASON, "source": doc["id"], "at": stamp})
    return change


# ---- reading: the computed tree ----------------------------------------------------

def ref_tree(store: Store, type_id: str, subject_id: str) -> dict:
    """One subject's pool against its plan: the tree the Refs page shows.

    Every family that plans for the subject's type, its slots in order, each
    slot's state — `filled` (a current entry sits in it), `awaiting` (a generated
    fill waits for the user's word), `gap` (a core slot, empty), `proposed`
    (an optional slot, empty: the plan proposes it, nothing is owed) — and
    the loose pool (entries placed nowhere, plus any entry whose placement
    the current plan no longer knows). A slot holding only superseded
    entries is empty the way a slot with nothing in it is: supersession is
    history, not a filling. A slot holding only a video entry is empty
    the same way (#1213, the remedy test's A2 arm): a motion reference
    serves no step's picture need and no run is fed one, so it fills
    nothing and clears no gap — the fill states and counts here are
    computed on current pictures only, so what the tree reports as met
    is exactly what run assembly can use. Each slot also carries its waiting fills, its
    latest settled attempt (from the record's fill history) and its `stale`
    list — the current entries that predate the latest design change, with
    the change's stamp. Each entry says whether its file is there.
    The expressions family also carries the subject's own signature
    slots (#1215), after the family's declared slots and marked as
    signatures: a signature is the subject's own, so it is never a gap —
    filled, or proposed like any optional slot. Emptiness is computed
    here, never stored, so the tree cannot drift from the pool it
    describes.

    The tree also carries the subject's plates (#2896): its current
    plate entries, each with its form tags and whether its file
    stands, under `plates`, and their number in the counts. A plate
    fills no slot, so the fill states above are computed on entries
    that are neither videos nor plates.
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
    # The slot's fills: the ones waiting for the user's word, and the
    # latest settled attempt (rejected, or turned back by the checks) —
    # so the tree can say "tried, and what came of it" instead of
    # offering the same failure again as if it were new.
    waiting: dict[tuple[str, str], list[dict]] = {}
    attempts: dict[tuple[str, str], dict] = {}
    for fill in refs.get("fills") or []:
        if not isinstance(fill, dict):
            continue
        key = (str(fill.get("family") or ""), str(fill.get("slot") or ""))
        if fill.get("state") == "proposed":
            item = dict(fill)
            item["exists"] = bool(fill.get("path")) and _abs(store, str(fill["path"])).is_file()
            waiting.setdefault(key, []).append(item)
        elif fill.get("state") in ("rejected", "failed", "unjudged"):
            attempts[key] = dict(fill)
    families = []
    counts = {"pool": len(entries), "filled": 0, "gaps": 0, "proposed": 0, "awaiting": 0,
              "stale": 0, "plates": 0}
    signatures = subject_signatures(doc)
    for fam in families_for_type(load_families(store.game), type_id):
        slots = []
        plan = [dict(s) for s in fam.get("slots") or []]
        if fam["id"] == SIGNATURE_FAMILY:
            plan += [{"id": s["id"], "label": s["label"], "words": s["words"],
                      "signature": True} for s in signatures]
        for slot in plan:
            held = placed.pop((fam["id"], slot["id"]), [])
            current = [e for e in held if is_current(e) and not is_video(e)
                       and not is_plate(e)]
            stale = [{"path": e["path"], "since": e["predates_design"]}
                     for e in current if e.get("predates_design")]
            counts["stale"] += len(stale)
            key = (fam["id"], slot["id"])
            if current:
                state = "filled"
                counts["filled"] += 1
            elif waiting.get(key):
                state = "awaiting"
                counts["awaiting"] += 1
            elif slot.get("core"):
                state = "gap"
                counts["gaps"] += 1
            else:
                state = "proposed"
                counts["proposed"] += 1
            row = {"id": slot["id"], "label": slot.get("label") or slot["id"],
                   "words": slot.get("words") or "", "core": bool(slot.get("core")),
                   "state": state, "entries": held, "stale": stale,
                   "fills": waiting.get(key, []), "attempt": attempts.get(key)}
            if slot.get("signature"):
                row["signature"] = True
            slots.append(row)
        families.append({"id": fam["id"], "label": fam.get("label") or fam["id"],
                         "about": fam.get("about") or "", "slots": slots})
    # Placements the current plan no longer knows (a family file changed
    # under them) stay visible with the loose pool rather than vanishing.
    for held in placed.values():
        loose.extend(held)
    plates = [{"path": e["path"], "tags": entry_tags(e), "exists": e["exists"]}
              for e in entries if is_plate(e) and is_current(e)]
    counts["plates"] = len(plates)
    return {"subject": {"id": doc["id"], "type": doc["type"], "name": doc["name"]},
            "sample": refs.get("sample"), "families": families,
            "loose": loose, "pool": entries, "counts": counts,
            "plates": plates,
            "design_changes": refs.get("design_changes") or []}


def plate_entries(store: Store, type_id: str, subject_id: str) -> list[dict]:
    """The subject's current plate entries (#2896), in pool order: the
    pictures that stand as its plates, wherever they sit in the pool."""
    doc = _doc(store, type_id, subject_id)
    return [e for e in _refs_of(doc)["pool"] if is_plate(e) and is_current(e)]


def plates_for_form(store: Store, type_id: str, subject_id: str,
                    form: str | None = None) -> list[dict]:
    """The subject's current plates for one form: the plates carrying the
    form as a tag — the read a compositor makes when a panel names the
    form. With no form named, every current plate. A plate carrying no
    form tag is the subject's general plate: it answers no form by
    name — a form read never returns it — and it is the plate channel
    for a placement that names no form, the composite's formless read
    (issue #3079)."""
    plates = plate_entries(store, type_id, subject_id)
    if form is None:
        return plates
    return [e for e in plates if form in entry_tags(e)]


# ---- selection: what one run is fed ------------------------------------------------

# The derived-frame cap (stage 2 of the #1213 fix): how many frames of
# one video one run is fed at most. A run's references are pictures, and
# a video's contribution is a small spread of its moments — the resting
# pose and the pose extremes — not the clip unrolled; four is room for
# both ends of a loop and the turns between, without a motion reference
# crowding the pictures out of the run's room.
DERIVED_FRAME_CAP = 4

# The frames cache lives under the pool folder, in a subfolder of its
# own: the pool sweep names files sitting in the pool folder that no
# entry names, and a cache directory is none of its business.
FRAMES_DIR = "frames"
FRAMES_MANIFEST = "frames.json"


def _video_stamp(file: Path) -> str:
    """A video file's content stamp: its path, size and mtime, hashed.

    The stamp keys the frames cache: the same file untouched reuses its
    frames, and any byte replacement — a corrected clip filed over the
    old one — lands under a new stamp, so no run is ever fed frames of
    a video that is no longer the file on disk."""
    st = file.stat()
    seed = f"{file}|{st.st_size}|{st.st_mtime_ns}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def _frames_cache_dir(store: Store, type_id: str, subject_id: str,
                      entry: dict, file: Path) -> Path:
    """Where one video entry's derived frames are cached: under the
    subject's pool folder, one directory per video per content stamp."""
    stem = Path(str(entry.get("path") or file.name)).stem
    return (subject_folder(store, type_id, subject_id) / POOL_DIR / FRAMES_DIR
            / f"{stem}-{_video_stamp(file)}")


def _derive_frames(store: Store, type_id: str, subject_id: str,
                   entry: dict, extract_frames=None,
                   format_time=None) -> list[dict]:
    """The run rows one current video entry contributes: its derived
    frames, in the video's pool place (the caller splices them where
    the entry sits).

    Extraction reuses the codebase's one frame sampler
    (`video_ingest.extract_frames`), handed in by the caller as
    `extract_frames`, with the family's moment format
    (`video_ingest.format_time`) handed in beside it as
    `format_time` — the store reaches into no machinery to fetch
    either (issue #1794) — and the derived set is
    its kept frames in time order, the first frame first, capped at
    DERIVED_FRAME_CAP per video per run. The frames are cached under
    the pool folder keyed by the video's content stamp, with a small
    manifest carrying each frame's timestamp, so a repeat read
    re-derives nothing and the cache travels with the game like the
    pool copies do; extraction is lazy, so a video no run touches
    costs nothing. Each derived row carries the video entry's
    family/slot/source and tags (#2561) and two provenance fields: `derived_from` (the
    video entry's record path) and `at` (the frame's moment in the
    video, in the citation shape video_ingest writes). Derived frames
    are never pool entries — they exist only as run inputs computed
    from the current record — so re-seating or replacing a video can
    leave no orphans: the next read derives from the video as it now
    sits, and a superseded video is never read at all (the caller
    passes current entries only).

    A video whose file is not there derives nothing: it stays in the
    read as itself, `exists` False, so the assembly's missing-file
    warnings name it the way they name a missing picture. A video
    whose file is there but cannot be read refuses the read in plain
    words naming it — a run must never silently be fed less than the
    pool promises. A fresh derivation needs the caller's two
    hand-ins — the sampler and the moment format, which the derived
    rows carry from then on — and a derivation asked without them
    refuses in plain words, naming the hand-in it needs."""
    from depthdriver.clip import ClipError

    path = str(entry.get("path") or "")
    file = _abs(store, path)
    base = {"family": entry.get("family"), "slot": entry.get("slot"),
            "source": entry.get("source"), "tags": entry_tags(entry)}
    if not file.is_file():
        return [{"path": path, "name": Path(path).name, "file": file,
                 "exists": False, **base}]
    cache = _frames_cache_dir(store, type_id, subject_id, entry, file)
    manifest = cache / FRAMES_MANIFEST
    rows: list[dict] | None = None
    if manifest.is_file():
        try:
            kept = json.loads(manifest.read_text(encoding="utf-8"))["frames"]
            if all((cache / str(r["file"])).is_file() for r in kept):
                rows = [{"file": str(r["file"]), "t": float(r["t"]),
                         "at": str(r["at"])} for r in kept]
        except (ValueError, KeyError, TypeError, OSError):
            rows = None  # a cache that cannot be read is no cache: re-derive
    if rows is None:
        if extract_frames is None:
            raise ValueError(
                f"{subject_id}'s video ref {Path(path).name} ({path}) could not be "
                f"read for the frames a run is fed — the read was handed no "
                f"frame sampler; frame derivation is the caller's machinery "
                f"to hand in (issue #1794)")
        if cache.exists():
            shutil.rmtree(cache)
        try:
            extracted = extract_frames(file, cache)
        except (ValueError, ClipError) as exc:
            raise ValueError(
                f"{subject_id}'s video ref {Path(path).name} ({path}) could not be "
                f"read for the frames a run is fed — {exc}") from exc
        if format_time is None:
            raise ValueError(
                f"{subject_id}'s video ref {Path(path).name} ({path}) could not be "
                f"read for the frames a run is fed — the read was handed no "
                f"moment format; the frame family's format is the caller's "
                f"machinery to hand in beside its sampler (issue #1794)")
        rows = [{"file": str(r["file"]), "t": float(r["t"]),
                 "at": format_time(float(r["t"]))} for r in extracted]
        manifest.write_text(json.dumps({"video": path, "frames": rows}, indent=1),
                            encoding="utf-8")
    out = []
    for row in rows[:DERIVED_FRAME_CAP]:
        frame = cache / row["file"]
        out.append({"path": _rel(store, frame), "name": frame.name,
                    "file": frame, "exists": frame.is_file(),
                    "derived_from": path,
                    "at": row["at"], **base})
    return out


def run_pool(store: Store, type_id: str, subject_id: str,
             extract_frames=None, format_time=None) -> list[dict]:
    """The subject's pool as the run assembly reads it: every **current**
    entry with its record path, family/slot/source, its tags (#2561),
    the file on disk (absolute) and whether it is there. Pool order is
    the record's order.
    A superseded entry is pool history (#1100): it is left out here, so no
    layer of the assembly — pick, association, Situation, default — can
    feed a picture the subject has replaced. A video entry (#1213) is
    expanded in its own pool place into its derived frames (see
    `_derive_frames`): a run's references are pictures, so frames are
    the only form a run can take a motion reference in — the video
    itself is never a row here, and a slot the tree reports as a gap
    can still feed a run this way, because derivation is a run read,
    not a fill. The frame family's two hands are the caller's to
    hand in — its sampler (`extract_frames`) and its moment format
    (`format_time`); a pool whose current videos all stand cached
    or missing reads whole without them, and a fresh derivation
    without them refuses in plain words (issue #1794)."""
    doc = _doc(store, type_id, subject_id)
    out = []
    for entry in _refs_of(doc)["pool"]:
        if not is_current(entry):
            continue
        if Path(str(entry.get("path") or "")).suffix.lower() in VID_EXTS:
            out.extend(_derive_frames(store, type_id, subject_id, entry,
                                      extract_frames=extract_frames,
                                      format_time=format_time))
            continue
        path = str(entry.get("path") or "")
        file = _abs(store, path)
        out.append({"path": path, "name": Path(path).name,
                    "family": entry.get("family"), "slot": entry.get("slot"),
                    "source": entry.get("source"), "tags": entry_tags(entry),
                    "file": file,
                    "exists": file.is_file()})
    return out


def _family_entries(pool: list[dict], fam: dict, extra: list[dict] | tuple = ()) -> list[dict]:
    """One family's entries from a read pool, in the plan's own order: the
    family's slots in declaration order, pool order within a slot — then
    any extra slots the subject's own declarations add (its signature
    expressions, for the expressions family), in declaration order."""
    out = []
    for slot in list(fam.get("slots") or []) + list(extra):
        out.extend(e for e in pool if e["family"] == fam["id"] and e["slot"] == slot["id"])
    return out


def identity_entries(store: Store, type_id: str, subject_id: str,
                     extract_frames=None, format_time=None) -> list[dict]:
    """The game default layer: the subject's identity entries in the plan's
    own order — the identity family's slots in declaration order, pool order
    within a slot. Identity leads a run's references because the first
    reference slot of a multi-ref run is read as the figure: the identity
    family's slots ARE the primary references, as data, never a flag."""
    families = load_families(store.game)
    fam = family_for(families, "identity")
    if fam is None or fam not in families_for_type(families, type_id):
        return []
    return _family_entries(run_pool(store, type_id, subject_id,
                                    extract_frames=extract_frames,
                                    format_time=format_time), fam)


def _named(pool: list[dict], name: str) -> dict | None:
    """One pool entry named by its record path, or by its file name when
    exactly one entry carries it (the `_find_entry` rule, on read entries)."""
    for entry in pool:
        if entry["path"] == name:
            return entry
    named = [e for e in pool if e["name"] == name]
    return named[0] if len(named) == 1 else None


# ---- selection rules: Situations ------------------------------------------------
#
# A rule (a Situation, in the studio's word; `ref_rules` in the data) says
# when a run matches — a step, a kind of run, a workflow — use these
# families or slots of the subject's pool, in this order. One shape at two
# levels: on the subject's record (its own Situations) and in the type's
# declaration (Situations every subject of the type follows). Rules name
# families and slots, never files: files are the pool's business, and a
# rule that named one would break the day the pool changed.

WHEN_KEYS = ("step", "kind", "workflow")


def _check_use_name(game: Game, type_id: str, name: str,
                    signatures: list[dict] | tuple = ()) -> None:
    """One `use` name must be a family that plans for this type, or a slot
    of one, written `family` or `family/slot`. Plain-words refusals.
    A slot of the expressions family may also be one of the subject's own
    declared signatures, when the subject is in hand (its own rules);
    a type's rules are judged without a subject, so a signature name is
    refused there — a type rule speaks for every subject of the type,
    and a signature belongs to one."""
    if not isinstance(name, str) or not name.strip() or name.strip() != name:
        raise ValueError(f"a Situation's use names are words like 'expressions' or "
                         f"'expressions/laughing' — got {name!r}")
    family, _, slot = name.partition("/")
    families = load_families(game)
    fam = family_for(families, family)
    if fam is None:
        known = ", ".join(f["id"] for f in families.get("families") or [])
        raise ValueError(f"no reference family {family!r} — the families are: {known}")
    if fam not in families_for_type(families, type_id):
        raise ValueError(f"the {family} family does not plan for a {type_id}")
    if slot and slot not in [s["id"] for s in fam.get("slots") or []]:
        if family == SIGNATURE_FAMILY and slot in [s["id"] for s in signatures]:
            return
        known = ", ".join(s["id"] for s in fam.get("slots") or [])
        raise ValueError(f"the {family} family has no slot {slot!r} — its slots are: {known}")


def validate_rule(game: Game, type_id: str, rule,
                  signatures: list[dict] | tuple = ()) -> dict:
    """One selection rule, checked and normalised, or refused in plain words.

    The shape: {"when": {...}, "use": [...]}. The `when` names at least one
    of a step of the type, a kind of run, or a workflow — a Situation with
    no when would fire on every run, and the game default already speaks
    for every run. The `use` names at least one family or slot of the
    subject's plan. Nothing else rides on a rule. `signatures` is the
    subject's declared signature expressions, when the rule is the
    subject's own; a type's rules are validated without them.
    """
    if not isinstance(rule, dict):
        raise ValueError("a Situation is an object with a when and a use")
    for key in rule:
        if key not in ("when", "use"):
            raise ValueError(f"a Situation carries a when and a use, not {key!r}")
    when = rule.get("when")
    if not isinstance(when, dict) or not when:
        raise ValueError("a Situation needs a when — name a step, a kind of run, or a workflow "
                         "it is for; a rule for every run is the game default's job, not a Situation's")
    for key in when:
        if key not in WHEN_KEYS:
            raise ValueError(f"a Situation's when names a step, a kind or a workflow, not {key!r}")
    out_when: dict[str, str] = {}
    for key in WHEN_KEYS:
        value = when.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"a Situation's {key} must be a name")
        out_when[key] = value.strip()
    if "step" in out_when and out_when["step"] not in game.steps(type_id):
        known = ", ".join(game.steps(type_id))
        raise ValueError(f"a {type_id} has no step {out_when['step']!r} — its steps are: {known}")
    if "kind" in out_when:
        kinds = sorted({w["kind"] for w in _shipped_workflows(game)})
        if out_when["kind"] not in kinds:
            raise ValueError(f"no kind of run is called {out_when['kind']!r} — the kinds are: "
                             f"{', '.join(kinds)}")
    if "workflow" in out_when and _shipped_workflow(game, out_when["workflow"]) is None:
        raise ValueError(f"no workflow is called {out_when['workflow']!r}")
    use = rule.get("use")
    if not isinstance(use, list) or not use:
        raise ValueError("a Situation needs a use — name at least one family or slot of the pool "
                         "it feeds, like 'expressions' or 'expressions/laughing'")
    for name in use:
        _check_use_name(game, type_id, name, signatures)
    return {"when": out_when, "use": [str(n) for n in use]}


def subject_ref_rules(store: Store, type_id: str, subject_id: str) -> list[dict]:
    """The subject's own Situations, as stored on its record."""
    refs = _refs_of(_doc(store, type_id, subject_id))
    rules = refs.get("ref_rules")
    return [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []


def type_ref_rules(game: Game, type_id: str) -> list[dict]:
    """The type's Situations: the `ref_rules` its declaration carries, which
    every subject of the type follows. The type file's schema checks the
    shape at load; the names in them are judged when they are read here."""
    doc = game.types.get(type_id) or {}
    rules = doc.get("ref_rules")
    return [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []


def rule_matches(rule: dict, situation: dict | None) -> bool:
    """Whether a rule speaks for one run: every name in its `when` is the
    run's own — the run's step, the kind of workflow it runs, the workflow
    itself. A run that cannot name one of them (no situation at all) is
    matched by no rule."""
    if not situation:
        return False
    when = rule.get("when") or {}
    return all(situation.get(key) == value for key, value in when.items())


def _resolve_use(pool: list[dict], families: dict, type_id: str, name: str,
                 signatures: list[dict] | tuple = ()):
    """One `use` name against a read pool: (entries, problem). A family
    resolves to its entries in plan order; a slot to its entries in pool
    order. A name the plan no longer knows resolves to nothing with the
    problem in words — assembly warns and carries on, because a game edit
    that renamed a family must not break every run the rule touches.
    The subject's declared signatures are part of its plan here: a
    signature slot resolves to its entries, and the expressions family
    whole includes them, after the family's own slots."""
    family, _, slot = str(name).partition("/")
    fam = family_for(families, family)
    if fam is None or fam not in families_for_type(families, type_id):
        return [], f"the {family} family, which the plan no longer has for a {type_id}"
    if slot:
        if slot not in [s["id"] for s in fam.get("slots") or []] \
                and not (family == SIGNATURE_FAMILY
                         and slot in [s["id"] for s in signatures]):
            return [], f"the {family}/{slot} slot, which the plan no longer has"
        return [e for e in pool if e["family"] == family and e["slot"] == slot], None
    extra = signatures if family == SIGNATURE_FAMILY else ()
    return _family_entries(pool, fam, extra), None


def rule_entries(pool: list[dict], families: dict, type_id: str, rule: dict,
                 signatures: list[dict] | tuple = ()):
    """What one matching rule feeds, in its `use` order: (entries, warnings).

    An entry whose file is not there is skipped with a warning, as the
    default layer skips it — the pool sweep flags the entry itself. A use
    name the plan no longer knows is skipped with a warning naming it.
    """
    out: list[dict] = []
    warnings: list[str] = []
    for name in rule.get("use") or []:
        entries, problem = _resolve_use(pool, families, type_id, name, signatures)
        if problem:
            warnings.append(f"a Situation names {problem}, so that part fed nothing")
            continue
        for entry in entries:
            if not entry["exists"]:
                warnings.append(f"a Situation names {entry['name']}, whose file is not there, "
                                f"so it was not fed — dd check flags the pool entry")
                continue
            out.append(entry)
    return out, warnings


def rule_feed(store: Store, type_id: str, subject_id: str, rule: dict,
              extract_frames=None, format_time=None) -> dict:
    """What one rule would feed from the subject's pool as it stands now:
    the entries (in feeding order, files that are there), the use names
    that hold no picture at all, and the entries whose file is missing.
    This is the editor's preview and the rule list's own reading — what a
    Situation would do for the next run it matches, answered from the pool
    itself, never promised from the rule's shape alone."""
    pool = run_pool(store, type_id, subject_id,
                    extract_frames=extract_frames,
                    format_time=format_time)
    families = load_families(store.game)
    signatures = subject_signatures(_doc(store, type_id, subject_id))
    fed: list[dict] = []
    seen: set[str] = set()
    empty: list[str] = []
    missing: list[str] = []
    for name in rule.get("use") or []:
        entries, problem = _resolve_use(pool, families, type_id, name, signatures)
        if problem:
            empty.append(str(name))
            continue
        held = False
        for entry in entries:
            held = True
            if not entry["exists"]:
                if entry["path"] not in missing:
                    missing.append(entry["path"])
                continue
            if entry["path"] not in seen:
                seen.add(entry["path"])
                fed.append(entry)
        if not held:
            empty.append(str(name))
    return {"fed": fed, "empty": empty, "missing": missing}


def _step_label(game: Game, type_id: str, step: str) -> str:
    for s in (game.types.get(type_id) or {}).get("steps") or []:
        if s.get("id") == step:
            return str(s.get("label") or step)
    return step


def _kind_words(game: Game, kind: str) -> str:
    words = _shipped_kind_words(game).get(kind, kind)
    if len(words) > 1 and words[1].islower():
        words = words[0].lower() + words[1:]
    return words


def use_words(game: Game, type_id: str, name: str,
              signatures: list[dict] | tuple = ()) -> str:
    """One `use` name in words: the family's label, or family — slot.
    A signature slot reads with the label the subject declared for it,
    when the subject's declarations are in hand."""
    family, _, slot = str(name).partition("/")
    families = load_families(game)
    fam = family_for(families, family)
    if fam is None:
        return str(name)
    label = str(fam.get("label") or family)
    if not slot:
        return label
    for s in fam.get("slots") or []:
        if s["id"] == slot:
            return f"{label} — {s.get('label') or slot}"
    if family == SIGNATURE_FAMILY:
        for s in signatures:
            if s["id"] == slot:
                return f"{label} — {s['label']}"
    return f"{label} — {slot}"


def rule_words(game: Game, type_id: str, rule: dict,
               signatures: list[dict] | tuple = ()) -> str:
    """One rule read in plain words, the sentence the studio shows and the
    CLI prints: "When the run is the Portrait step, use Expressions, then
    Identity." Total — a rule whose names the plan no longer knows still
    reads, with the names it carries."""
    when = rule.get("when") or {}
    parts = []
    if when.get("step"):
        parts.append(f"the run is the {_step_label(game, type_id, str(when['step']))} step")
    if when.get("kind"):
        parts.append(f"the run makes {_kind_words(game, str(when['kind']))}")
    if when.get("workflow"):
        wf = _shipped_workflow(game, str(when["workflow"]))
        parts.append(f"the run uses the {(wf or {}).get('label') or when['workflow']} workflow")
    uses = ", then ".join(use_words(game, type_id, n, signatures)
                          for n in rule.get("use") or [])
    return f"When {' and '.join(parts)}, use {uses}."


# ---- associations: what a workflow or brick declares it works from --------------
#
# An association is a `refs:` declaration living with the machinery that
# needs the pictures: on a workflow's catalog entry, on a brick file (the
# whole brick), or on one named step of a brick. It names families or
# slots of whatever subject the run is for ("this brick always works from
# the turnaround sheet"), specific shared pictures ("this exact texture
# sheet, whoever the subject is"), and named shared ref sets — never a
# subject's pool entries by name, because the pool is the subject's
# business and the declaration must hold for every subject the machinery
# runs on. In the assembly the association layer speaks between the pick
# and the Situations (design §4): the knowledge lives with the machinery,
# once, instead of in the user's head on every run.

ASSOC_KEYS = ("families", "files", "sets")


def _check_family_name(game: Game, name) -> None:
    """One `families:` name in an association: a family that exists, or a
    slot of one, written `family` or `family/slot` (the rules' grammar,
    judged for existence only — whether the family plans for a run's type
    is the assembly's question, answered per run, because a declaration is
    written once for every type the machinery runs on). Plain words."""
    if not isinstance(name, str) or not name.strip() or name.strip() != name:
        raise ValueError(f"an association's families are words like 'expressions' or "
                         f"'expressions/laughing' — got {name!r}")
    family, _, slot = name.partition("/")
    families = load_families(game)
    fam = family_for(families, family)
    if fam is None:
        known = ", ".join(f["id"] for f in families.get("families") or [])
        raise ValueError(f"no reference family {family!r} — the families are: {known}")
    if slot and slot not in [s["id"] for s in fam.get("slots") or []]:
        known = ", ".join(s["id"] for s in fam.get("slots") or [])
        raise ValueError(f"the {family} family has no slot {slot!r} — its slots are: {known}")


def validate_ref_declaration(game: Game, decl, *, where: str = "a ref association") -> dict:
    """One `refs:` declaration, checked and normalised, or refused in plain
    words. The shape: {"families": [...], "files": [...], "sets": [...]} —
    each part optional, at least one naming something. `families` names
    families or slots of the run's subject, judged for existence here;
    `files` names shared pictures by content-relative path (an absolute
    path is refused — the declaration travels with the game); `sets` names
    the game's shared ref sets, judged when fed, because a set is a
    game-side name a shipped workflow cannot be refused for. Nothing else
    rides on a declaration."""
    if not isinstance(decl, dict):
        raise ValueError(f"{where} is an object with families, files and/or sets")
    for key in decl:
        if key not in ASSOC_KEYS:
            raise ValueError(f"{where} carries families, files and/or sets, not {key!r}")
    out: dict[str, list[str]] = {}
    families = decl.get("families")
    if families is not None:
        if not isinstance(families, list) or not families:
            raise ValueError(f"{where}'s families must name at least one family or slot, "
                             f"like 'identity' or 'identity/front'")
        for name in families:
            try:
                _check_family_name(game, name)
            except ValueError as exc:
                raise ValueError(f"{where}: {exc}") from None
        out["families"] = [str(n) for n in families]
    files = decl.get("files")
    if files is not None:
        if not isinstance(files, list) or not files:
            raise ValueError(f"{where}'s files must name at least one shared picture, "
                             f"by its path in the game's content folder")
        for name in files:
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"{where}'s files are paths like 'shared/sheet.png' "
                                 f"— got {name!r}")
            if Path(name).is_absolute():
                raise ValueError(f"{where} names {name!r}, an absolute path — a shared "
                                 f"picture is named by its path in the game's content "
                                 f"folder, so the declaration travels with the game")
            if Path(name).suffix.lower() not in PIC_EXTS:
                raise ValueError(f"{where} names {name!r}, which is not a picture "
                                 f"({', '.join(sorted(PIC_EXTS))})")
        out["files"] = [str(n) for n in files]
    sets = decl.get("sets")
    if sets is not None:
        if not isinstance(sets, list) or not sets:
            raise ValueError(f"{where}'s sets must name at least one shared ref set")
        for name in sets:
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"{where}'s sets are names like 'winter' — got {name!r}")
        out["sets"] = [str(n) for n in sets]
    if not out:
        raise ValueError(f"{where} names nothing — give it families, files and/or sets, "
                         f"or take the declaration off")
    return out


def ref_sets(game: Game) -> dict[str, list[str]]:
    """The game's named shared ref sets: the `[refs] sets` table in
    depthdriver.toml, each name a list of content-relative picture paths —
    the same move the style lock makes for its refs, generalised: name the
    pictures once, point many associations at the name. A set written in a
    shape that cannot be read (not a list of paths) is left out of the
    answer, so an association naming it reads as naming a set the game
    does not have, in words, wherever it is read."""
    raw = (game.config.get("refs") or {}).get("sets")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, list[str]] = {}
    for name, files in raw.items():
        if (isinstance(files, list) and files
                and all(isinstance(f, str) and f.strip() for f in files)):
            out[str(name)] = [str(f) for f in files]
    return out


def workflow_ref_declaration(game: Game, workflow_id: str) -> dict | None:
    """The `refs:` declaration on one workflow's catalog entry, validated —
    or None when the entry carries none. A declaration naming a family
    that does not exist is refused in plain words here, at the reading."""
    w = _shipped_workflow(game, workflow_id)
    if w is None:
        raise ValueError(f"no workflow is called {workflow_id!r}")
    decl = w.get("refs")
    if decl is None:
        return None
    return validate_ref_declaration(game, decl,
                                    where=f"the {w.get('label') or workflow_id} workflow's "
                                          f"refs declaration")


def brick_ref_declaration(game: Game, ref: str, step_id: str | None = None) -> dict | None:
    """The `refs:` declaration on one brick file — the whole brick's, or one
    named step's when `step_id` names it — validated, or None when the
    brick (or step) carries none. `ref` is the brick's name as an include
    line writes it (`paperdoll` or `paperdoll@1`)."""
    from depthdriver.catalog.bricks import resolve_brick

    doc = resolve_brick(game.root, ref)
    label = doc.get("label") or doc.get("id")
    if step_id is None:
        decl = doc.get("refs")
        if decl is None:
            return None
        return validate_ref_declaration(game, decl, where=f"the {label} brick's refs declaration")
    step = next((s for s in doc.get("steps") or []
                 if isinstance(s, dict) and s.get("id") == step_id), None)
    if step is None:
        known = ", ".join(str(s.get("id")) for s in doc.get("steps") or []
                          if isinstance(s, dict) and s.get("id"))
        raise ValueError(f"the {label} brick has no step {step_id!r} — its steps are: {known}")
    decl = step.get("refs")
    if decl is None:
        return None
    return validate_ref_declaration(game, decl,
                                    where=f"the {label} brick's {step_id} step's refs declaration")


def associations_for_run(game: Game, type_id: str, step_id: str,
                         workflow: dict | None) -> list[dict]:
    """The associations that speak for one run, most specific first: the
    declaration on the brick step the run's step came through (it rides
    the type's expanded step, include values already filled), then the
    whole brick's, then the workflow's. Each is {"decl", "via", "name"}:
    `via` the machine name the run record carries beside `association`
    ("brick:<id>/<step>", "brick:<id>", "workflow:<id>"), `name` the
    source in words ("the Paperdoll brick's Body step"). A run whose step
    came through no brick, under a workflow with no declaration, has none.
    Declarations are carried as written — their names are judged when
    they are fed, the way a type's Situations are."""
    out: list[dict] = []
    step_doc = next((s for s in (game.types.get(type_id) or {}).get("steps") or []
                     if isinstance(s, dict) and s.get("id") == step_id), None)
    if step_doc is not None and step_doc.get("brick"):
        from depthdriver.catalog.bricks import resolve_brick

        brick_id, _, version = str(step_doc["brick"]).partition("@")
        as_name = str(step_doc.get("as") or "")
        raw_step = (step_id[len(as_name) + 1:]
                    if as_name and step_id.startswith(as_name + ".") else step_id)
        doc = None
        try:
            major = version.split(".")[0] if version else ""
            doc = resolve_brick(game.root, f"{brick_id}@{major}" if major else brick_id)
        except ValueError:
            doc = None  # the expansion read this brick at load; a brick that
            # cannot be re-read now contributes its step's declaration only
        brick_label = (doc or {}).get("label") or brick_id
        if step_doc.get("refs") is not None:
            step_label = step_doc.get("label") or raw_step
            if doc is not None:
                raw = next((s for s in doc.get("steps") or []
                            if isinstance(s, dict) and s.get("id") == raw_step), None)
                if raw is not None:
                    step_label = raw.get("label") or step_label
            out.append({"decl": step_doc["refs"], "via": f"brick:{brick_id}/{raw_step}",
                        "name": f"the {brick_label} brick's {step_label} step"})
        if doc is not None and doc.get("refs") is not None:
            out.append({"decl": doc["refs"], "via": f"brick:{brick_id}",
                        "name": f"the {brick_label} brick"})
    if workflow is not None and workflow.get("refs") is not None:
        out.append({"decl": workflow["refs"], "via": f"workflow:{workflow.get('id')}",
                    "name": f"the {workflow.get('label') or workflow.get('id')} workflow"})
    return out


def _resolve_association(store: Store, type_id: str, subject_id: str, assoc: dict,
                         extract_frames=None, format_time=None):
    """One association resolved against the subject's pool and the game's
    shared pictures: (entries, empty, missing, warnings). Families resolve
    the way a Situation's use names do; sets expand to their pictures, then
    `files` follow — shared entries shaped like the style lock's (no family
    or slot: they are not the subject's). A name the plan no longer knows,
    a set the game does not have, and a picture whose file is not there
    each feed nothing and say so — the declaration is machinery data, and
    a stale name must not break every run it touches."""
    game = store.game
    decl = assoc.get("decl") if isinstance(assoc.get("decl"), dict) else {}
    name = assoc.get("name") or "an association"
    pool = run_pool(store, type_id, subject_id,
                    extract_frames=extract_frames,
                    format_time=format_time)
    families = load_families(game)
    signatures = subject_signatures(_doc(store, type_id, subject_id))
    entries: list[dict] = []
    empty: list[str] = []
    missing: list[str] = []
    warnings: list[str] = []
    for use in decl.get("families") or []:
        resolved, problem = _resolve_use(pool, families, type_id, str(use), signatures)
        if problem:
            warnings.append(f"{name} names {problem}, so that part fed nothing")
            empty.append(str(use))
            continue
        held = False
        for entry in resolved:
            held = True
            if not entry["exists"]:
                warnings.append(f"{name} names {entry['name']}, whose file is not there, "
                                f"so it was not fed — dd check flags the pool entry")
                if entry["path"] not in missing:
                    missing.append(entry["path"])
                continue
            entries.append(entry)
        if not held:
            empty.append(str(use))
    sets = ref_sets(game)
    shared: list[str] = []
    for set_name in decl.get("sets") or []:
        files = sets.get(str(set_name))
        if files is None:
            warnings.append(f"{name} names the {set_name} set, which the game does not "
                            f"have, so that part fed nothing")
            empty.append(str(set_name))
            continue
        shared += files
    shared += [str(p) for p in decl.get("files") or []]
    for rel in shared:
        path = game.content / rel
        if not path.is_file():
            warnings.append(f"{name} names {rel}, whose file is not there, so it was not fed")
            if rel not in missing:
                missing.append(rel)
            continue
        entries.append({"path": rel, "name": Path(rel).name, "family": None,
                        "slot": None, "file": path})
    return entries, empty, missing, warnings


def association_entries(store: Store, type_id: str, subject_id: str, assoc: dict,
                        extract_frames=None, format_time=None):
    """What one association feeds a run, in feeding order: (entries,
    warnings) — the assembly's reading of `_resolve_association`."""
    entries, _empty, _missing, warnings = _resolve_association(
        store, type_id, subject_id, assoc, extract_frames=extract_frames,
        format_time=format_time)
    return entries, warnings


def association_feed(store: Store, type_id: str, subject_id: str, assoc: dict,
                     extract_frames=None, format_time=None) -> dict:
    """What one association would feed from the subject's pool and the
    game's shared pictures as they stand now: the entries (in feeding
    order, each picture once, files that are there), the names that hold
    no picture at all, and the pictures whose file is missing. The read
    surfaces' preview — what the association would do for a run of this
    subject, answered from the pool itself, mirroring `rule_feed`."""
    entries, empty, missing, _warnings = _resolve_association(
        store, type_id, subject_id, assoc, extract_frames=extract_frames,
        format_time=format_time)
    fed: list[dict] = []
    seen: set[Path] = set()
    for entry in entries:
        key = entry["file"].resolve()
        if key in seen:
            continue
        seen.add(key)
        fed.append(entry)
    return {"fed": fed, "empty": empty, "missing": missing}


def all_associations(game: Game) -> list[tuple[dict, str | None]]:
    """Every association the game can run under, as (assoc, refusal): every
    workflow catalog entry and every brick (the game's own first, then the
    shipped ones) carrying a `refs:` declaration — the whole brick's and
    each step's own. A declaration that will not validate rides with its
    refusal in words, so a survey names it instead of dying on it."""
    from depthdriver.catalog.bricks import list_bricks, resolve_brick

    rows: list[tuple[dict, str | None]] = []

    def add(decl, via: str, name: str, where: str) -> None:
        assoc = {"decl": decl, "via": via, "name": name}
        try:
            assoc["decl"] = validate_ref_declaration(game, decl, where=where)
        except ValueError as exc:
            rows.append((assoc, str(exc)))
            return
        rows.append((assoc, None))

    for w in _shipped_workflows(game):
        if w.get("refs") is not None:
            add(w["refs"], f"workflow:{w['id']}", f"the {w.get('label') or w['id']} workflow",
                f"the {w.get('label') or w['id']} workflow's refs declaration")
    for summary in list_bricks(game.root)["bricks"]:
        try:
            doc = resolve_brick(game.root, summary["id"])
        except ValueError:
            continue  # list_bricks already names it under broken
        label = doc.get("label") or doc.get("id")
        if doc.get("refs") is not None:
            add(doc["refs"], f"brick:{doc.get('id')}", f"the {label} brick",
                f"the {label} brick's refs declaration")
        for step in doc.get("steps") or []:
            if isinstance(step, dict) and step.get("refs") is not None:
                add(step["refs"], f"brick:{doc.get('id')}/{step.get('id')}",
                    f"the {label} brick's {step.get('label') or step.get('id')} step",
                    f"the {label} brick's {step.get('id')} step's refs declaration")
    return rows


def association_words(game: Game, type_id: str, assoc: dict) -> str:
    """One association read in plain words, the sentence the surfaces show:
    "The Paperdoll brick brings Identity — Front, then the winter set,
    then sheet.png." Total — a declaration whose names the plan no longer
    knows still reads, with the names it carries."""
    decl = assoc.get("decl") or {}
    parts = [use_words(game, type_id, n) for n in decl.get("families") or []]
    parts += [f"the {n} set" for n in decl.get("sets") or []]
    parts += [Path(str(p)).name for p in decl.get("files") or []]
    name = str(assoc.get("name") or "an association")
    return f"{name[:1].upper()}{name[1:]} brings {', then '.join(parts)}."


def assemble_refs(store: Store, type_id: str, subject_id: str, style_refs,
                  *, pick=None, drop=None, room: int | None = None,
                  refuse_overflow: bool = False, situation: dict | None = None,
                  associations: list[dict] | None = None,
                  extract_frames=None, format_time=None) -> dict:
    """Assemble the reference pictures one run is fed, in layer order.

    The layers, highest first (design §4):

    1. **the per-request pick** — pool entries the user named for this run
       alone, in the order they named them; a name may also be a tag
       (#2561), which names every current entry carrying it, in pool
       order — an entry's own path or file name wins over a tag, so a
       word that is both names the entry;
    2. **workflow/brick associations** — the `refs:` declarations the
       run's machinery carries (`associations`, as `associations_for_run`
       resolves them: the brick step's, the brick's, the workflow's), in
       the order they are given;
    3. **the subject's Situations** — its `ref_rules` matching the run's
       `situation` (its step, the workflow's kind, the workflow), in the
       order they are written;
    4. **the type's Situations** — the `ref_rules` the type's declaration
       carries, matching the same situation;
    5. **the game default** — the subject's identity entries, in plan
       order;
    6. **the style lock's refs** — `style_refs`, the composed paths, as
       the floor beneath everything.

    A picture named by two layers is fed once, credited to the higher
    layer. `drop` names refs to leave out of this run (pool entries by
    path, file name or tag, shared and style refs by path or file name); a name in both
    the pick and the drop, a pick naming no pool entry, a pick whose file
    is not there, and a drop naming nothing the run would be fed are all
    refused in plain words — a run must never silently feed, or silently
    not feed, a picture somebody named. One refinement (#1585): a drop
    may name a single derived frame of a picked video, and for that
    frame the drop wins — the frame entered the pick only through the
    video's expansion, which the caller never named frame by frame, so
    naming it to leave out is not naming it both ways. Naming the video
    itself in both, or a frame the pick named itself, still refuses. An entry a rule, an association
    or the default names whose file is not there is skipped with a warning (the pool
    check flags the entry; the run can still be made from the rest), and
    so is a rule or association naming a family or slot the plan no longer knows.

    `room` is how many of the workflow's picture slots the references may
    fill (the run's working pictures keep theirs first — they are not
    references). When the assembly outnumbers the room, it is trimmed
    from the bottom — style refs first, then the default, then the
    type's Situations, then the subject's, then the associations, then the pick, each dropped
    ref named in `dropped` and in a warning. Within the pick, a picked
    video's derived frames give up their tail before the pictures the
    caller named one by one (#1702): the caller named the pictures;
    the frames are an expansion the system chose, so the expansion is
    what gives way, wherever in the pick the caller named the picture. With `refuse_overflow` (a
    run carrying no working pictures, the case §4 states), a pick +
    identity that alone outnumber the room refuse the run in plain words
    instead of being trimmed — with one exception (#1585): when the
    pick carries a video's derived frames, the caller has asked the
    system to fit an expansion into the room, so the assembly trims by
    the order above instead (the frames give up their tail in pool
    order, the default before them, every drop named, the fed frames
    carrying their provenance as the record of what was used). The
    refusal then stands only for the pictures the caller named one by
    one: those alone outnumbering the room have nowhere honest to go.

    Returns {"fed": [...], "dropped": [...], "warnings": [...]}: fed and
    dropped entries are {"path", "name", "chose", "family", "slot",
    "file"} — `path` the record path for a pool entry, the content-
    relative path (else the path as composed) for a style ref; `chose`
    is "pick", "association", "rule", "default" or "style", and an
    association's or a rule's entries also carry `via` — for a rule,
    "subject" or "type", the level whose Situation chose them; for an
    association, the workflow or brick that declared it ("workflow:<id>",
    "brick:<id>", "brick:<id>/<step>"). A fed frame derived from a
    pooled video (#1213) also carries `derived_from` (the video entry's
    record path) and `at` (its moment in the video), and the pick and
    the drop learn videos with it: naming a video entry — by its path
    or file name — names its derived frames, the only form a run can
    take it in. Fed and dropped pool entries also carry `tags`, the
    entry's per-entry dimension (#2561), so the record shows the words
    a tag pick selected by.
    """
    pool = run_pool(store, type_id, subject_id,
                    extract_frames=extract_frames,
                    format_time=format_time)
    pick_names = [str(n).strip() for n in pick or [] if str(n).strip()]
    drop_names = [str(n).strip() for n in drop or [] if str(n).strip()]

    def entry_matches(entry: dict, name: str) -> bool:
        """Whether one run name speaks for one pool row: by the row's own
        record path or file name — or, for a derived frame, by the video
        it came from, named by its record path or file name — or by one
        of the row's tags (#2561: a name that is a tag speaks for every
        row carrying it, a video's frames carrying the video's tags).
        The pick and the drop both read names this way, so naming a
        video names its frames everywhere in this run's assembly
        (#1213), and naming a tag names its entries."""
        if entry["path"] == name or entry["name"] == name:
            return True
        if name in entry_tags(entry):
            return True
        src = entry.get("derived_from")
        return bool(src) and (src == name or Path(src).name == name)

    picked: list[dict] = []
    for name in pick_names:
        entry = _named(pool, name)
        if entry is not None:
            chosen = [entry]
        else:
            # No row carries the name itself: a video's rows are its
            # frames, which carry the video as their derived_from — a
            # pick naming the video resolves to them (the A4 repair) —
            # and a name that is a tag resolves to every row carrying
            # it, frames included (#2561). An entry's own name wins over
            # a tag: the branch above runs first, so a word that is both
            # names the entry.
            chosen = [e for e in pool if entry_matches(e, name)]
            if not chosen:
                raise ValueError(f"no ref {name!r} in {subject_id}'s pool — "
                                 f"the pick names pool entries, by their path or "
                                 f"file name, or a tag entries carry")
        for entry in chosen:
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
        return any(entry_matches(entry, name) for name in drop_names)

    def is_named(entry: dict, name: str) -> bool:
        return entry_matches(entry, name)

    # The Situations that speak for this run, subject's first, then the
    # type's — each matching rule's entries in its own use order.
    ruled: list[tuple[dict, str]] = []
    rule_warnings: list[str] = []
    if situation:
        families = load_families(store.game)
        signatures = subject_signatures(_doc(store, type_id, subject_id))
        for via, rules in (("subject", subject_ref_rules(store, type_id, subject_id)),
                           ("type", type_ref_rules(store.game, type_id))):
            for rule in rules:
                if not rule_matches(rule, situation):
                    continue
                entries, warnings = rule_entries(pool, families, type_id, rule, signatures)
                rule_warnings += warnings
                ruled += [(entry, via) for entry in entries]

    # The associations that speak for this run, in the order the caller
    # resolved them (brick step, brick, workflow) — each one's entries in
    # its own feeding order, credited to the association that declared it.
    assoc_fed: list[tuple[dict, str]] = []
    assoc_warnings: list[str] = []
    for assoc in associations or []:
        entries, warnings = association_entries(store, type_id, subject_id, assoc,
                                                extract_frames=extract_frames,
                                                format_time=format_time)
        assoc_warnings += warnings
        assoc_fed += [(entry, str(assoc.get("via") or "")) for entry in entries]

    default = identity_entries(store, type_id, subject_id,
                               extract_frames=extract_frames,
                               format_time=format_time)

    def expansion_only(entry: dict) -> bool:
        """A picked entry the caller never named itself: a derived frame
        that entered the pick only through its video's expansion
        (#1585). A drop naming such a frame speaks for the frame alone,
        so the drop wins for it instead of reading as both-ways."""
        return bool(entry.get("derived_from")) and entry["path"] not in pick_names \
            and entry["name"] not in pick_names

    for name in drop_names:
        hits = [e for e in picked if entry_matches(e, name)]
        if hits:
            # The name reads as both-ways when it names, in the same
            # voice, something the pick named: the name is itself a pick
            # name, it names a picked entry's source video (by the
            # video's path or file name), or a hit was itself named by
            # the pick. A name that only reaches frames the expansion
            # brought in is the drop's own surgical word (#1585, A).
            names_the_video = any(
                e.get("derived_from") and (e["derived_from"] == name
                                           or Path(e["derived_from"]).name == name)
                for e in hits)
            if name in pick_names or names_the_video \
                    or not all(expansion_only(e) for e in hits):
                raise ValueError(f"ref {name!r} is named both to use and to leave out of "
                                 f"this run — name it once")
        # Match this name only. dropped_by_name asks whether an entry is in
        # the whole drop list, which is right for the filter below and wrong
        # here: one real name would satisfy it for every other name too.
        going_in = (picked + [e for e, _ in assoc_fed] + [e for e, _ in ruled]
                    + default + style_in)
        if not any(is_named(e, name) for e in going_in):
            raise ValueError(f"no ref {name!r} is going into this run, so there is nothing "
                             f"to leave out")

    warnings: list[str] = list(assoc_warnings) + list(rule_warnings)
    fed: list[dict] = []
    fed_layers: list[str] = []
    seen_files: set[Path] = set()

    def offer(entry: dict, chose: str, layer: str, via: str | None = None) -> None:
        key = entry["file"].resolve()
        if key in seen_files:
            return  # named by two layers: fed once, credited to the higher
        seen_files.add(key)
        fed.append({**entry, "chose": chose, **({"via": via} if via else {})})
        fed_layers.append(layer)

    for entry in picked:
        if not dropped_by_name(entry):
            offer(entry, "pick", "pick")
    for entry, via in assoc_fed:
        if not dropped_by_name(entry):
            offer(entry, "association", "association", via=via)
    for entry, via in ruled:
        if not dropped_by_name(entry):
            offer(entry, "rule", f"rule:{via}", via=via)
    for entry in default:
        if dropped_by_name(entry):
            continue
        if not entry["exists"]:
            warnings.append(f"{subject_id}'s identity ref {entry['name']} names a file that "
                            f"is not there, so it was not fed — dd check flags the pool entry")
            continue
        offer(entry, "default", "default")
    for entry in style_in:
        if not dropped_by_name(entry):
            offer(entry, "style", "style")

    dropped: list[dict] = []
    if room is not None and len(fed) > room:
        if refuse_overflow:
            core = [e for e in fed if e["chose"] in ("pick", "default")]
            if len(core) > room:
                picked_frames = [e for e in fed if e["chose"] == "pick"
                                 and e.get("derived_from")]
                if not picked_frames:
                    names = ", ".join(e["name"] for e in core)
                    raise ValueError(f"the refs this run must lead with — {names} — are "
                                     f"{len(core)} pictures, but the workflow takes {room} "
                                     f"reference picture(s); leave some out for this run, "
                                     f"or use a workflow with more picture slots")
                # A picked video changes the bargain (#1585, B): fitting
                # its expansion into the room is what the caller asked
                # for, so the trim below runs instead of the refusal —
                # unless the pictures the caller named one by one, the
                # pick beside the video, alone outnumber the room. Those
                # must lead as named, and no fitting can put them there.
                named_picks = [e for e in fed if e["chose"] == "pick"
                               and not e.get("derived_from")]
                if len(named_picks) > room:
                    names = ", ".join(e["name"] for e in named_picks)
                    raise ValueError(f"the refs this run must lead with — {names} — are "
                                     f"{len(named_picks)} pictures named one by one for "
                                     f"this run, but the workflow takes {room} reference "
                                     f"picture(s); leave some out for this run, or use a "
                                     f"workflow with more picture slots")
        # Trim from the bottom: the floor goes first, then the default,
        # then the type's Situations, then the subject's, then the
        # associations, then the pick — the user's own words for this run
        # are the last thing a run gives up, and every drop is named,
        # never silent. Inside the pick, the derived frames of a picked
        # video go before the pictures the caller named one by one
        # (#1702): the "pick:derived" pass below takes the frames' tail
        # wherever the named pictures sit in the pick's order.
        for layer in ("style", "default", "rule:type", "rule:subject",
                      "association", "pick:derived", "pick"):
            for i in range(len(fed) - 1, -1, -1):
                if len(fed) <= room:
                    break
                if layer == "pick:derived":
                    match = (fed_layers[i] == "pick"
                             and fed[i].get("derived_from"))
                else:
                    match = fed_layers[i] == layer
                if match:
                    dropped.append(fed.pop(i))
                    fed_layers.pop(i)
            if len(fed) <= room:
                break
        dropped.reverse()
        for entry in dropped:
            warnings.append(
                f"{entry['name']} was left out of this run — the workflow takes "
                f"{room} reference picture(s)")
    return {"fed": fed, "dropped": dropped, "warnings": warnings}


def _style_record_path(store: Store, path: Path) -> str:
    """A style ref's path as the run record names it: relative to the
    content root when it lives under it, else the path as composed."""
    try:
        return path.resolve().relative_to(_content_root(store).resolve()).as_posix()
    except ValueError:
        return str(path)


# ---- writing: the verbs --------------------------------------------------------------

def _check_tags(tags, what: str = "tags") -> list[str]:
    """Tags as recorded (#2561): a list of words, each stripped, none
    blank, none repeated. The words themselves are the game's own —
    their shape is all that is checked, never their meaning."""
    if tags is None:
        return []
    if isinstance(tags, str) or not isinstance(tags, (list, tuple)):
        raise ValueError(f"{what} are a list of words")
    out: list[str] = []
    for tag in tags:
        word = str(tag).strip()
        if not word:
            raise ValueError("a tag is a word — a blank tag names nothing")
        if word not in out:
            out.append(word)
    return out


def _key_plate_file(store: Store, entry: dict) -> None:
    """Run the plate keying pass (imaging/platekey.py, #3081) over a
    plate entry's standing file, in place, and record the pass's
    account on the entry as its `keying`. The pass runs at the acts
    that make a picture a plate — filed with the mark, a standing
    entry marked, a plate entry's bytes replaced — so a sheet
    crop's residue (its white wedge, its crop bar, its edge halo)
    is stripped at registration, not discovered at composite time.
    The file is rewritten only when the pass changed it; a jpg's
    keyed figure flattens over the generated plates' magenta, the
    ground a laid composite keys away. A filing whose bytes do not
    decode as a picture stands under the record's-word contract
    exactly as it did — the pass does not run, no account is
    recorded, and registration never refuses on keying. The pass
    itself is handed in on the game at the load (game.plate_keyer,
    #1794's form): the data layer drives no imaging machinery of
    its own, and a game that never came through the load carries
    no pass — its plates file under the record's word alone."""
    from PIL import Image

    keyer = getattr(store.game, "plate_keyer", None)
    if keyer is None:
        return
    path = _abs(store, str(entry.get("path") or ""))
    try:
        with Image.open(path) as im:
            im.load()
            picture = im.copy()
    except Exception:
        return
    out, account = keyer(picture)
    if account.get("changed"):
        if path.suffix.lower() in (".jpg", ".jpeg"):
            flat = Image.new("RGB", out.size, (255, 0, 255))
            flat.paste(out, mask=out.getchannel("A"))
            out = flat
        out.save(path)
    entry["keying"] = account


def add_ref(store: Store, type_id: str, subject_id: str, source,
            family: str | None = None, slot: str | None = None,
            source_kind: str = "provided", by: str | None = None,
            replace: bool = False, provenance: str | None = None,
            tags=None, plate: bool = False) -> dict:
    """Add one picture — or one video, a motion reference (#1213) — to a
    subject's pool, placed in a slot when named.

    `source` is the file's path on this machine. A file already inside
    the subject's folder is named where it sits; any other is copied into
    the pool folder (`subjects/<type>/<id>/pool/`) — one canonical home,
    committed with the game. Adding the same picture again changes nothing
    when it already sits where it was asked to sit, and refuses in plain
    words when it sits somewhere else (place it instead). A different
    picture with the same file name is filed beside the one already there,
    so the old bytes stay. `replace` writes the new bytes over that file
    instead and keeps the same pool entry (issue #1212). Nothing is
    written on a refusal.

    `provenance`, when given, is recorded on a NEW entry as its `from` —
    where this picture came from, the way an approved fill records the
    picture it was made from. An entry already in the pool keeps the
    provenance it was filed with.

    `tags`, when given, is recorded on a NEW entry as its per-entry
    dimension (#2561) — the words a sort classifies it by. An entry
    already in the pool keeps the tags it stands with; tag_ref is the
    verb that changes a standing entry's.

    `plate` files the picture as the subject's plate (#2896): its entry
    carries kind: plate, and its form rides its `tags`. A plate fills
    no slot and supersedes nothing, wherever it is filed. A video
    refuses the mark in plain words — a plate is a picture. An entry
    already in the pool keeps the kind it stands with; plate_ref is
    the verb that marks a standing entry. Filing with the mark runs
    the plate keying pass over the picture (#3081): the filed file
    is re-stood keyed clean when the pass changes it, and the pass's
    account is recorded on the entry as its `keying`. `replace` over
    a plate entry runs the pass the same way.

    A picture filed into an occupied slot takes the slot over (#1100):
    the slot's previous current entry is marked superseded, and when the
    slot is a primary (identity) one, the filing is a design change —
    every other current ref is stamped as predating it. `replace` over
    an identity entry is a design change the same way.
    """
    doc = _doc(store, type_id, subject_id)
    if source_kind not in SOURCES:
        raise ValueError(f"a ref's source is one of {', '.join(SOURCES)}")
    tags = _check_tags(tags)
    _check_placement(store.game, type_id, family, slot, subject_signatures(doc))
    src = Path(source)
    if not src.is_file():
        raise ValueError(f"no picture at {source}")
    if src.suffix.lower() not in REF_EXTS:
        raise ValueError("references are pictures or videos: add a png, jpg, webp or mp4")
    if plate and src.suffix.lower() in VID_EXTS:
        raise ValueError(f"{src.name} is a video — a plate is a picture on a flat, "
                         f"keyable ground; file the video as a motion reference instead")
    folder = subject_folder(store, type_id, subject_id)
    if folder.resolve() in src.resolve().parents or src.resolve().parent == folder.resolve():
        entry_path = _rel(store, src)
    else:
        pool_dir = folder / POOL_DIR
        pool_dir.mkdir(parents=True, exist_ok=True)
        dest = pool_dir / src.name
        collision = dest.exists() and dest.read_bytes() != src.read_bytes()
        if collision and not replace:
            stem, suffix, n = src.stem, src.suffix, 2
            while dest.exists() and dest.read_bytes() != src.read_bytes():
                dest = pool_dir / f"{stem}-{n}{suffix}"
                n += 1
        if collision and replace:
            # Refuse before writing when the file already sits in another
            # slot. A correction replaces bytes; it does not move the entry.
            entry_path = _rel(store, dest)
            for entry in _refs_of(doc)["pool"]:
                if entry.get("path") != entry_path:
                    continue
                if (entry.get("family"), entry.get("slot")) != (family, slot):
                    where = (f"in {entry['family']}/{entry['slot']}" if entry.get("family")
                             else "in the loose pool")
                    raise ValueError(f"that picture is already in {subject_id}'s pool ({where}) — "
                                     f"place it instead of adding it again")
            shutil.copyfile(src, dest)
            replaced = next((e for e in _refs_of(doc)["pool"]
                             if e.get("path") == entry_path), None)
            if replaced is not None and is_plate(replaced):
                # A plate entry's bytes replaced: the new picture is
                # keyed at registration like a fresh plate filing.
                _key_plate_file(store, replaced)
            if replaced is not None and replaced.get("family") == "identity":
                # The primary picture's bytes were replaced: the design
                # moved under every other ref (#1100). The scan below
                # would return the record untouched, so record it here.
                note_design_change(doc, "refs",
                                   f"the identity/{replaced.get('slot')} reference "
                                   f"was replaced", by, cause=replaced)
                _sign(doc, by)
                return store.save(doc, propagate=False)
        elif not dest.exists():
            shutil.copyfile(src, dest)
        entry_path = _rel(store, dest)
    refs = _refs_of(doc)
    for entry in refs["pool"]:
        if entry.get("path") == entry_path:
            if (entry.get("family"), entry.get("slot")) == (family, slot):
                if is_current(entry):
                    return doc  # already in the pool, where it was asked to sit
                # A superseded picture filed again at its own slot takes
                # the slot back (#1100): seat it, superseding the current
                # occupant the way a fresh filing would.
                if family is None:
                    entry.pop("superseded", None)
                    displaced = []
                else:
                    displaced = _seat_and_note(doc, entry, family, slot, by)
                _sign(doc, by)
                return store.save(doc, propagate=False)
            where = (f"in {entry['family']}/{entry['slot']}" if entry.get("family")
                     else "in the loose pool")
            raise ValueError(f"that picture is already in {subject_id}'s pool ({where}) — "
                             f"place it instead of adding it again")
    entry = {"path": entry_path, "source": source_kind}
    if provenance:
        entry["from"] = provenance
    if tags:
        entry["tags"] = tags
    if src.suffix.lower() in VID_EXTS:
        entry["kind"] = "video"
    elif plate:
        entry["kind"] = "plate"
    if family is not None:
        entry["family"] = family
        entry["slot"] = slot
    refs["pool"].append(entry)
    if family is not None:
        _seat_and_note(doc, entry, family, slot, by)
    if plate:
        _key_plate_file(store, entry)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def place_ref(store: Store, type_id: str, subject_id: str, name: str,
              family: str | None = None, slot: str | None = None,
              by: str | None = None) -> dict:
    """Put one pool picture in a slot, or back in the loose pool (no family).

    Manual assignment is the user's word over the system's: it is how a
    slot the plan left empty, or a generated fill (a later slice), gets the
    picture the user actually means. Seating a picture in an occupied slot
    supersedes the slot's previous current entry (#1100) — the user's word
    includes which picture is the slot's now — and seating one in an
    identity slot over an occupant is a design change, the same as filing
    a new primary there. A picture placed back into a slot it was
    superseded out of is current again.
    """
    doc = _doc(store, type_id, subject_id)
    _check_placement(store.game, type_id, family, slot, subject_signatures(doc))
    entry = _find_entry(doc, name)
    if family is None:
        entry.pop("family", None)
        entry.pop("slot", None)
    else:
        entry["family"] = family
        entry["slot"] = slot
        _seat_and_note(doc, entry, family, slot, by)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def remove_ref(store: Store, type_id: str, subject_id: str, name: str,
               by: str | None = None) -> dict:
    """Take one picture out of the pool.

    The entry goes; a file the pool itself holds (one copied into the pool
    folder) goes with it — leaving it would manufacture the very drift the
    check sweep reports. A file elsewhere in the subject's folder is the
    subject's own art and stays. Removing the sample source clears the
    sample with it. Removing a video also drops its derived-frame cache:
    the frames are the video's machinery, not the subject's art.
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
    if is_video(entry):
        # A removed video's derived frames go with it (#1213): the cache
        # is the video's own machinery, keyed by a file that is no longer
        # the pool's, and leaving it would strand frames of a reference
        # the subject no longer holds. Cache directories are named for
        # the video's file stem and its content stamp.
        frames_root = subject_folder(store, type_id, subject_id) / POOL_DIR / FRAMES_DIR
        if frames_root.is_dir():
            stem = Path(str(entry.get("path") or "")).stem
            for cache in sorted(frames_root.iterdir()):
                if cache.is_dir() and cache.name.startswith(f"{stem}-"):
                    shutil.rmtree(cache, ignore_errors=True)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def tag_ref(store: Store, type_id: str, subject_id: str, name: str,
            add=None, remove=None, set=None, by: str | None = None) -> dict:
    """Record a sort on one standing pool entry (#2561): its tags.

    This is the verb a classification of the pool is written with, entry
    by entry: `add` words the entry does not carry yet (naming one it
    carries changes nothing), `remove` words it carries (naming one it
    does not changes nothing), or `set` the whole list at once. Exactly
    one of the three names the act; the entry is named the way every
    pool verb names one, by its record path or its file name. A tag is
    a word — its shape is checked, its meaning never is, the words
    being the game's own vocabulary for its own sort.
    """
    doc = _doc(store, type_id, subject_id)
    entry = _find_entry(doc, name)
    acts = [label for label, words in
            (("add", add), ("remove", remove), ("set", set)) if words is not None]
    if len(acts) != 1:
        raise ValueError("name the tags to record: add, remove or set, one of them")
    if set is not None:
        entry["tags"] = _check_tags(set, "the tags to set")
    elif add is not None:
        words = entry_tags(entry)
        for word in _check_tags(add, "the tags to add"):
            if word not in words:
                words.append(word)
        entry["tags"] = words
    else:
        drop = _check_tags(remove, "the tags to remove")
        entry["tags"] = [w for w in entry_tags(entry) if w not in drop]
    if not entry["tags"]:
        entry.pop("tags", None)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def plate_ref(store: Store, type_id: str, subject_id: str, name: str,
              plate: bool = True, by: str | None = None) -> dict:
    """Mark one standing pool entry as the subject's plate (#2896) — or
    take the mark off (`plate=False`).

    The mark is the entry's kind, the axis a motion reference carries
    kind: video on: marking declares that this picture is the subject's
    full-figure plate on a flat, keyable ground, the material a scene's
    layers composite from; its form rides its tags (tag_ref is the verb
    for those). Marking runs the plate keying pass over the entry's
    picture (#3081) and records its account on the entry as its
    `keying` — the file itself is re-stood keyed clean when the pass
    changes it; the entry's family, slot and tags stand as they were,
    and a plate fills no slot wherever it sits. A motion reference
    refuses the mark in plain words: a video is never a plate.
    Unmarking an entry that carries no plate mark changes nothing;
    unmarking a plate takes its `keying` account off with the mark.
    """
    doc = _doc(store, type_id, subject_id)
    entry = _find_entry(doc, name)
    if plate:
        if is_video(entry):
            raise ValueError(f"{name} is a motion reference — a plate is a picture "
                             f"on a flat, keyable ground, and a video is never one")
        entry["kind"] = "plate"
        _key_plate_file(store, entry)
    elif is_plate(entry):
        entry.pop("kind", None)
        entry.pop("keying", None)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def set_ref_rules(store: Store, type_id: str, subject_id: str, rules,
                  by: str | None = None) -> dict:
    """Replace a subject's Situations with a new list, whole.

    Every rule is validated first (validate_rule's plain words) and an
    exact repeat — the same when and use as another rule in the list —
    is refused: two identical Situations would feed the same pictures
    twice over in the reading, and the second adds nothing. Nothing is
    written on a refusal. The editor saves through here, so what the
    page shows is what the verb judged.
    """
    doc = _doc(store, type_id, subject_id)
    if not isinstance(rules, list):
        raise ValueError("Situations are a list of rules")
    signatures = subject_signatures(doc)
    checked = [validate_rule(store.game, type_id, rule, signatures) for rule in rules]
    seen: set[str] = set()
    for rule in checked:
        key = repr(sorted(rule["when"].items())) + "|" + ",".join(rule["use"])
        if key in seen:
            raise ValueError(f"that Situation is already in the list — "
                             f"{rule_words(store.game, type_id, rule, signatures)}")
        seen.add(key)
    refs = _refs_of(doc)
    refs["ref_rules"] = checked
    _sign(doc, by)
    return store.save(doc, propagate=False)


def add_ref_rule(store: Store, type_id: str, subject_id: str, rule,
                 by: str | None = None) -> dict:
    """Add one Situation to a subject's list, after the ones it has."""
    rules = subject_ref_rules(store, type_id, subject_id)
    rules.append(rule)
    return set_ref_rules(store, type_id, subject_id, rules, by=by)


def remove_ref_rule(store: Store, type_id: str, subject_id: str, number: int,
                    by: str | None = None) -> dict:
    """Take one Situation off a subject's list, by the number the rule
    lists show (the first rule is 1)."""
    rules = subject_ref_rules(store, type_id, subject_id)
    if not 1 <= number <= len(rules):
        raise ValueError(f"there is no Situation number {number} — {subject_id} has "
                         f"{len(rules)} of them" if rules else
                         f"there is no Situation number {number} — {subject_id} has none")
    del rules[number - 1]
    return set_ref_rules(store, type_id, subject_id, rules, by=by)


def seed_ref(store: Store, type_id: str, subject_id: str, name: str,
             slot: str = "front", by: str | None = None) -> dict:
    """Name one pool picture as the subject's sample source: "this is her."

    The sample is the picture generated fills will be made from, and the
    one entry the system will never propose replacing. A sample that sits
    loose is also filed into the identity family — the slot it depicts,
    the front by default — so the subject has an identity the moment it is
    seeded; a sample already placed keeps its place. Filing the sample
    into an occupied identity slot supersedes the occupant (#1100), and a
    superseded picture cannot be seeded at all: the sample is what the
    subject is generated from, so seeding history would grow the subject
    from a picture it has already replaced.
    """
    doc = _doc(store, type_id, subject_id)
    entry = _find_entry(doc, name)
    if not is_current(entry):
        mark = entry.get("superseded") or {}
        raise ValueError(f"that picture was superseded by {mark.get('replaced_by')} — "
                         f"seed the current picture, not the one it replaced")
    refs = _refs_of(doc)
    refs["sample"] = entry["path"]
    if not entry.get("family"):
        _check_placement(store.game, type_id, "identity", slot)
        entry["family"] = "identity"
        entry["slot"] = slot
        _seat_and_note(doc, entry, "identity", slot, by)
    _sign(doc, by)
    return store.save(doc, propagate=False)


# ---- the facet lift: a hand-written references note becomes record data --------
#
# Before the pool existed, the audits gave subjects a hand-declared `refs`
# facet — two prose fields, `primary` and `pool`, naming the subject's
# pictures in words. The lift is the one-off helper that turns that note
# into real pool entries: the primary picture becomes the identity front
# and the sample source; every picture the pool prose names (a file, or
# every picture in a named folder) becomes a loose entry. Paths in the
# note are named from the game's root, the way the style lock names them.
# The lift only ever lifts pictures it can see: a path that names nothing
# on disk, or a folder holding no pictures, is reported, not invented; a
# picture the note names twice (or one already in the pool) is reported
# as already there. The facet itself is left as written — it stays
# harmless, and the report says exactly what was taken from it.

_NOTE_PATH = re.compile(r"(?:refs/|depthdriver/subjects/)[^\s,;()\"'<>`]+")


def _note_paths(text: str) -> list[str]:
    """The paths a hand-written note names, in the order it names them:
    tokens rooted at the game's refs folder or at a subject folder (the
    two places the audited notes name pictures from), with punctuation
    that belongs to the sentence stripped off their tails."""
    out: list[str] = []
    for match in _NOTE_PATH.finditer(text or ""):
        token = match.group(0).rstrip(".")
        while token.endswith(("—", "–")):
            token = token[:-1].rstrip(".")
        if token and token not in out:
            out.append(token)
    return out


def _note_files(game: Game, token: str) -> tuple[list[Path], str | None]:
    """The pictures one named path stands for: (files, problem). A file
    names itself; a folder names every picture under it, sorted."""
    path = game.root / token
    if path.is_dir():
        files = sorted(p for p in path.rglob("*")
                       if p.is_file() and p.suffix.lower() in PIC_EXTS)
        if not files:
            return [], f"{token} holds no pictures"
        return files, None
    if path.is_file():
        if path.suffix.lower() not in PIC_EXTS:
            return [], f"{token} is not a picture"
        return [path], None
    return [], f"{token} names nothing on disk"


def facet_ref_note(store: Store, type_id: str, subject_id: str) -> dict | None:
    """A subject's hand-written references note: the `refs` facet's primary
    and pool prose, when the record carries them. None when it does not —
    the lift's raw material, and the studio's cue to offer it."""
    doc = _doc(store, type_id, subject_id)
    facet = (doc.get("facets") or {}).get("refs")
    if not isinstance(facet, dict):
        return None
    primary = facet.get("primary")
    pool = facet.get("pool")
    has_primary = isinstance(primary, str) and bool(primary.strip())
    has_pool = isinstance(pool, str) and bool(pool.strip())
    if not has_primary and not has_pool:
        return None
    return {"primary": primary if isinstance(primary, str) else "",
            "pool": pool if isinstance(pool, str) else ""}


def lift_facet_refs(store: Store, type_id: str, subject_id: str,
                    by: str | None = None) -> dict:
    """Lift a subject's hand-written references note into its pool.

    The primary note's picture (an in-folder copy winning over an outside
    file with the same bytes) is filed as the identity front and seeded
    as the sample source; every other picture either note names joins the
    loose pool. Returns a report — what was lifted, what was already
    there, and what was skipped with the reason in plain words. A subject
    with no note, or a note naming no pictures on disk, is reported, not
    refused: the lift is a helper run over many subjects at once, and one
    empty note must not stop the rest. Nothing is written when nothing
    lifts.
    """
    doc = _doc(store, type_id, subject_id)
    report: dict = {"subject": {"id": doc["id"], "type": doc["type"],
                                "name": doc["name"]},
                    "sample": None, "lifted": [], "already": [], "skipped": []}
    note = facet_ref_note(store, type_id, subject_id)
    if note is None:
        report["note"] = f"{subject_id} carries no hand-written references note to lift"
        return report
    game = store.game
    # What the pool already holds, by picture: a note naming a picture the
    # pool already has is answered "already there", never a second entry.
    pooled: dict[str, dict] = {}
    for entry in _refs_of(doc)["pool"]:
        file = _abs(store, str(entry.get("path") or ""))
        if file.is_file():
            pooled.setdefault(hashlib.sha256(file.read_bytes()).hexdigest(), entry)

    def add_picture(path: Path) -> tuple[dict, bool]:
        """One picture into the pool, loose; (entry, added?) — added is
        False when the pool already held the same picture."""
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in pooled:
            return pooled[digest], False
        add_ref(store, type_id, subject_id, str(path), by=by)
        doc_now = _doc(store, type_id, subject_id)
        for entry in _refs_of(doc_now)["pool"]:
            file = _abs(store, str(entry.get("path") or ""))
            if file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == digest:
                pooled[digest] = entry
                return entry, True
        raise ValueError(f"{path.name} was added but does not read back in the pool")

    def take(path: Path, token: str, as_what: str | None = None) -> dict | None:
        """Add one picture and record the outcome; the entry, or None."""
        try:
            entry, added = add_picture(path)
        except ValueError as exc:
            report["skipped"].append({"name": token, "why": str(exc)})
            return None
        row = {"path": entry["path"], "from": token}
        if as_what:
            row["as"] = as_what
        report["lifted" if added else "already"].append(row)
        return entry

    # The primary: every picture its prose names, an in-folder copy first
    # (it is home already; the outside original is its duplicate).
    primary_files: list[tuple[str, Path]] = []
    for token in _note_paths(note["primary"]):
        files, problem = _note_files(game, token)
        if problem:
            report["skipped"].append({"name": token, "why": problem})
        primary_files += [(token, f) for f in files]
    if primary_files:
        folder = subject_folder(store, type_id, subject_id).resolve()
        primary_files.sort(key=lambda tf: 0 if folder in tf[1].resolve().parents
                           or tf[1].resolve().parent == folder else 1)
        token, first = primary_files[0]
        entry = take(first, token, "the primary reference")
        if entry is not None:
            try:
                doc_now = _doc(store, type_id, subject_id)
                current = _find_entry(doc_now, str(entry["path"]))
                if not current.get("family"):
                    place_ref(store, type_id, subject_id, str(entry["path"]),
                              family="identity", slot="front", by=by)
                seed_ref(store, type_id, subject_id, str(entry["path"]), by=by)
            except ValueError as exc:
                report["skipped"].append({"name": token, "why": str(exc)})
        for token2, extra in primary_files[1:]:
            take(extra, token2, "named in the primary note")
    # The pool prose: files, and every picture in a named folder.
    for token in _note_paths(note["pool"]):
        files, problem = _note_files(game, token)
        if problem:
            report["skipped"].append({"name": token, "why": problem})
            continue
        for file in files:
            take(file, token)
    doc = _doc(store, type_id, subject_id)
    report["sample"] = _refs_of(doc).get("sample")
    if not report["lifted"] and not report["already"]:
        report["note"] = "the note names no pictures on disk — nothing to lift"
    return report


# ---- bulk ingest: a harvested cell catalog into the pools (issue #1246) --------
#
# Production harvests can catalog hundreds of cells across a handful of
# subjects long before anyone files them. This is the bulk door onto the
# same single filing path (add_ref) the manual route uses — no second
# filing implementation — with the honesty a batch needs: every cell is
# reported as landed, already there, or refused with its reason, and one
# refusal never stops the rest.

_CELL_SUBJECT_COLUMNS = ("subject", "character")
_CELL_FILE_COLUMNS = ("file_path", "cell", "path")
_CELL_ID_COLUMNS = ("cell_id", "id")
_CELL_PROVENANCE_COLUMNS = ("provenance",)


def _catalog_value(row: dict, columns: tuple[str, ...]) -> str:
    for column in columns:
        value = row.get(column)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def read_cell_catalog(path) -> list[dict]:
    """The rows of a harvested cell catalog: {subject, cell, name, provenance}.

    A catalog is a CSV whose every row is one harvested cell: the subject
    it belongs to (a `subject` or `character` column), the cell's picture
    file (a `file_path`, `cell` or `path` column), and the cell's
    provenance — an explicit `provenance` column when the catalog carries
    one, else the row's remaining descriptive columns read together, with
    the `cell_id` (or `id`) column, when present, leading. `name` is how a
    report names the cell: its cell id, else its file's name.

    A row missing its subject or its cell file is kept as a row with the
    gap standing, so the ingest can refuse it by name instead of the
    reader dropping it silently. A file that is not a catalog at all —
    no subject column, or no cell column — is refused here, in plain
    words, as is a file that is not there.
    """
    catalog = Path(path)
    if not catalog.is_file():
        raise ValueError(f"no catalog at {path}")
    with catalog.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = [str(f or "").strip() for f in reader.fieldnames or []]
        if not any(f in fields for f in _CELL_SUBJECT_COLUMNS):
            raise ValueError(f"{catalog.name} has no subject column (one of "
                             f"{', '.join(_CELL_SUBJECT_COLUMNS)}) — it does not "
                             f"read as a cell catalog")
        if not any(f in fields for f in _CELL_FILE_COLUMNS):
            raise ValueError(f"{catalog.name} has no cell column (one of "
                             f"{', '.join(_CELL_FILE_COLUMNS)}) — it does not "
                             f"read as a cell catalog")
        rows = []
        for raw in reader:
            row = {str(k or "").strip(): ("" if v is None else str(v).strip())
                   for k, v in raw.items()}
            if not any(row.values()):
                continue  # a blank line in the file is not a cell
            subject = _catalog_value(row, _CELL_SUBJECT_COLUMNS)
            cell = _catalog_value(row, _CELL_FILE_COLUMNS)
            cell_id = _catalog_value(row, _CELL_ID_COLUMNS)
            provenance = _catalog_value(row, _CELL_PROVENANCE_COLUMNS)
            if not provenance:
                known = set(_CELL_SUBJECT_COLUMNS + _CELL_FILE_COLUMNS
                            + _CELL_ID_COLUMNS + _CELL_PROVENANCE_COLUMNS)
                described = [row[f] for f in fields
                             if f not in known and row.get(f)]
                provenance = ", ".join(part for part in [cell_id, *described] if part)
            rows.append({"subject": subject, "cell": cell,
                         "name": cell_id or Path(cell).name or "an unnamed cell",
                         "provenance": provenance or cell})
    return rows


def ingest_cell_catalog(store: Store, type_id: str, rows: list[dict], base,
                        by: str | None = None) -> dict:
    """File a harvested cell catalog into its subjects' ref pools.

    Every row files through `add_ref` — the same path one picture filed
    by hand takes — loose in the pool, marked `external`, with the row's
    provenance on the entry. A relative cell path is read as written
    (against the working folder), then against `base` (the catalog's
    folder). Returns a
    report in `lift_facet_refs`' shape: `landed` (subject, cell, the
    entry's record path), `already` (the same picture, by its bytes —
    a re-run over the same catalog lands nothing twice, and a cell the
    pool already holds under any placement is already, never a second
    entry), and `refused` (subject, cell, the reason in plain words: no
    such subject, no picture at the path, a row naming no subject or no
    cell). One refused cell never stops the batch, and nothing refused
    is filed.
    """
    if type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    base = Path(base)
    report: dict = {"type": type_id, "landed": [], "already": [], "refused": []}
    pooled: dict[str, dict[str, dict]] = {}

    def pool_digests(subject_id: str) -> dict[str, dict] | None:
        """The subject's pooled pictures by content digest, or None when
        the store holds no such subject."""
        if subject_id in pooled:
            return pooled[subject_id]
        try:
            doc = _doc(store, type_id, subject_id)
        except ValueError:
            return None
        by_digest: dict[str, dict] = {}
        for entry in _refs_of(doc)["pool"]:
            file = _abs(store, str(entry.get("path") or ""))
            if file.is_file():
                by_digest.setdefault(
                    hashlib.sha256(file.read_bytes()).hexdigest(), entry)
        pooled[subject_id] = by_digest
        return by_digest

    for row in rows:
        subject = str(row.get("subject") or "").strip()
        cell = str(row.get("cell") or "").strip()
        name = str(row.get("name") or "").strip() or Path(cell).name or "an unnamed cell"

        def refused(why: str) -> None:
            report["refused"].append({"subject": subject, "cell": name, "why": why})

        if not subject:
            refused("the catalog row names no subject")
            continue
        if not cell:
            refused("the catalog row names no cell file")
            continue
        digests = pool_digests(subject)
        if digests is None:
            refused(f"no subject {subject}")
            continue
        source = Path(cell)
        if not source.is_absolute() and not source.is_file():
            beside = base / source
            if beside.is_file():
                source = beside
        if not source.is_file():
            refused(f"no picture at {cell}")
            continue
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest in digests:
            report["already"].append({"subject": subject, "cell": name,
                                      "path": digests[digest]["path"]})
            continue
        try:
            add_ref(store, type_id, subject, str(source), source_kind="external",
                    provenance=str(row.get("provenance") or "") or None, by=by)
        except ValueError as exc:
            refused(str(exc))
            continue
        doc = _doc(store, type_id, subject)
        landed = None
        for entry in _refs_of(doc)["pool"]:
            file = _abs(store, str(entry.get("path") or ""))
            if file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == digest:
                landed = entry
                break
        if landed is None:
            raise ValueError(f"{name} was added but does not read back in "
                             f"{subject}'s pool")
        digests[digest] = landed
        report["landed"].append({"subject": subject, "cell": name,
                                 "path": landed["path"]})
    return report


# ---- gap fills: the record of generated fills (slice 4) -----------------------------
#
# A fill is DD generating one planned slot's picture from the subject's
# sample source (or its filled identity front). The generation, the
# checklist gate and the tune repair live in drivers.ref_fill; what lives
# here is the record every surface shares: the fill history on the record,
# which gaps are worth spending generation on, the game's auto-accept
# reading, and the approve/reject verbs that settle a proposed fill into
# the pool (or turn it away, with the reason kept on the slot).

def subject_fills(store: Store, type_id: str, subject_id: str) -> list[dict]:
    """The subject's fill history, in the order the fills were made."""
    refs = _refs_of(_doc(store, type_id, subject_id))
    return [f for f in refs.get("fills") or [] if isinstance(f, dict)]


def _latest_fill(doc: dict, family: str, slot: str) -> dict | None:
    found = None
    for fill in _refs_of(doc).get("fills") or []:
        if isinstance(fill, dict) and fill.get("family") == family and fill.get("slot") == slot:
            found = fill
    return found


def auto_accept_families(game: Game) -> tuple[set[str], list[str]]:
    """The families whose clean-passed fills may join the pool without
    waiting for the user's word: the game's `[refs] auto_accept` list in
    depthdriver.toml, read with Vira's ruling enforced — approval is the
    default, the opt-in is per family, and **identity is never
    auto-accepted**: a config that names it is read with a warning and
    the identity family left out, whatever the file says. Returns the
    accepted set and the warnings the reading earned."""
    raw = (game.config.get("refs") or {}).get("auto_accept")
    warnings: list[str] = []
    if raw is None:
        return set(), warnings
    if not isinstance(raw, list):
        return set(), ["[refs] auto_accept in depthdriver.toml is not a list of family "
                       "names, so no family is auto-accepted"]
    families = load_families(game)
    out: set[str] = set()
    for name in raw:
        name = str(name)
        if name == "identity":
            warnings.append("identity is never auto-accepted — a generated identity fill "
                            "always waits for your word, so that part of [refs] auto_accept "
                            "is ignored")
            continue
        if family_for(families, name) is None:
            warnings.append(f"[refs] auto_accept names {name!r}, which is not a reference "
                            f"family — it is ignored")
            continue
        out.add(name)
    return out, warnings


def fill_targets(store: Store, type_id: str, subject_id: str,
                 only: list[str] | None = None) -> tuple[list[dict], list[dict]]:
    """The gaps a fill run would work on: (targets, skipped).

    A target is {family, slot, words, core, consumer} — the slot, the
    words a fill run makes it from, and who would consume the picture, in
    words. A gap is worth filling only when something would consume it
    (design §2): identity slots always (identity leads every run that is
    fed references); another family's slot when one of the subject's or
    its type's Situations names the family or the slot. Naming slots
    yourself (`only`, as `family` or `family/slot`) is its own consumer —
    you named it — and is the one way back into a slot whose last fill
    you rejected: a rejected slot is never re-offered by the sweep, so
    refilling one is always a deliberate act (the sweep still names it
    in `skipped`, with the rejection's reason, so the omission is never
    silent). Filled slots and slots with a fill already waiting are
    passed over quietly by the sweep and answered with their reason
    when named — a second fill over a waiting one would spend
    generation to ask the same question twice. The one filled slot the
    sweep does offer is a **stale** one (#1100): its picture predates a
    design change, so it is a regeneration need standing in a filled
    slot, offered under the same worth rules as a gap, with the design
    change named in its consumer words.
    """
    doc = _doc(store, type_id, subject_id)
    tree = ref_tree(store, type_id, subject_id)
    rows: dict[tuple[str, str], dict] = {}
    order: list[tuple[str, str]] = []
    for fam in tree["families"]:
        for slot in fam["slots"]:
            rows[(fam["id"], slot["id"])] = slot
            order.append((fam["id"], slot["id"]))
    targets: list[dict] = []
    skipped: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def offer(family: str, slot: str, consumer: str, explicit: bool) -> None:
        key = (family, slot)
        if key in seen or key not in rows:
            return
        seen.add(key)
        row = rows[key]
        label = f"{family}/{slot}"
        if row["state"] == "filled" and not row.get("stale"):
            if explicit:
                skipped.append({"family": family, "slot": slot,
                                "why": f"{label} is already filled"})
            return
        if row["fills"]:
            if explicit:
                skipped.append({"family": family, "slot": slot,
                                "why": f"a fill for {label} already waits for your word — "
                                       f"approve or reject it before making another"})
            return
        last = _latest_fill(doc, family, slot)
        if last is not None and last.get("state") == "rejected" and not explicit:
            skipped.append({"family": family, "slot": slot,
                            "why": f"you rejected the last fill for {label} "
                                   f"({last.get('reason') or 'no reason recorded'}) — "
                                   f"name the slot to fill it again"})
            return
        if row.get("stale"):
            consumer = (f"{consumer}; the picture there predates the design "
                        f"change of {row['stale'][0]['since']}")
        targets.append({"family": family, "slot": slot, "words": row["words"],
                        "core": row["core"], "consumer": consumer})

    if only:
        for name in only:
            _check_use_name(store.game, type_id, str(name), subject_signatures(doc))
            family, _, slot = str(name).partition("/")
            if slot:
                offer(family, slot, "you named it for this run", explicit=True)
            else:
                for key_family, key_slot in order:
                    if key_family == family:
                        offer(family, key_slot, "you named it for this run", explicit=True)
        return targets, skipped
    for key_family, key_slot in order:
        if key_family == "identity":
            offer(key_family, key_slot,
                  "identity leads every run that is fed references", explicit=False)
    for _via, rules in (("subject", subject_ref_rules(store, type_id, subject_id)),
                        ("type", type_ref_rules(store.game, type_id))):
        for rule in rules:
            words = rule_words(store.game, type_id, rule, subject_signatures(doc))
            for name in rule.get("use") or []:
                family, _, slot = str(name).partition("/")
                if slot:
                    offer(family, slot, f"the Situation: {words}", explicit=False)
                else:
                    for key_family, key_slot in order:
                        if key_family == family:
                            offer(family, key_slot, f"the Situation: {words}", explicit=False)
    return targets, skipped


def fill_picture_path(store: Store, type_id: str, subject_id: str,
                      family: str, slot: str) -> tuple[str, Path]:
    """Where a surviving fill's picture lands: the subject's own `refs`
    folder, named for its slot — `<family>-<slot>.png`, numbered when a
    kept picture (an earlier fill, kept or rejected) already holds the
    name. Returns the record path and the absolute path; nothing is
    written."""
    doc = _doc(store, type_id, subject_id)
    taken = {str(e.get("path") or "") for e in _refs_of(doc)["pool"]}
    taken |= {str(f.get("path") or "") for f in _refs_of(doc).get("fills") or []
              if isinstance(f, dict)}
    folder = subject_folder(store, type_id, subject_id) / FILLS_DIR
    n = 1
    while True:
        name = f"{family}-{slot}.png" if n == 1 else f"{family}-{slot}-{n}.png"
        path = folder / name
        if not path.exists() and _rel(store, path) not in taken:
            return _rel(store, path), path
        n += 1


def record_fill(store: Store, type_id: str, subject_id: str, fill: dict,
                by: str | None = None) -> dict:
    """Record one fill on the subject: its family and slot, where it
    stands, and the facts the surfaces show — the picture it made (when
    one survived), the picture it was made from, the checks' verdict,
    the tune's outcome, a rejection's reason. The fill's placement is
    judged like any placement; nothing is written on a refusal."""
    doc = _doc(store, type_id, subject_id)
    family, slot, state = fill.get("family"), fill.get("slot"), fill.get("state")
    _check_placement(store.game, type_id, family, slot, subject_signatures(doc))
    if state not in FILL_STATES:
        raise ValueError(f"a fill stands as one of {', '.join(FILL_STATES)} — got {state!r}")
    entry: dict = {"family": family, "slot": slot, "state": state, "at": now()}
    for key in ("path", "from", "reason"):
        if fill.get(key):
            entry[key] = str(fill[key])
    for key in ("checks", "tune"):
        if isinstance(fill.get(key), dict):
            entry[key] = fill[key]
    for key in ("auto", "simulated"):
        if fill.get(key):
            entry[key] = True
    _refs_of(doc).setdefault("fills", []).append(entry)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def _find_proposed_fill(doc: dict, name: str) -> dict:
    """One proposed fill named by its record path, its file name, or its
    `family/slot` (the latest proposed for that slot). Plain-words
    refusals, in the pool's own style."""
    fills = [f for f in _refs_of(doc).get("fills") or []
             if isinstance(f, dict) and f.get("state") == "proposed"]
    for fill in fills:
        if fill.get("path") == name:
            return fill
    if "/" in name and not name.endswith(tuple(PIC_EXTS)):
        family, _, slot = name.partition("/")
        found = [f for f in fills if f.get("family") == family and f.get("slot") == slot]
        if found:
            return found[-1]
    named = [f for f in fills if f.get("path") and Path(str(f["path"])).name == name]
    if len(named) == 1:
        return named[0]
    if len(named) > 1:
        raise ValueError(f"more than one waiting fill is called {name!r} — name it by its "
                         f"family/slot: " + ", ".join(f"{f['family']}/{f['slot']}" for f in named))
    raise ValueError(f"no fill {name!r} waits for {doc['id']} — fills wait as family/slot "
                     f"or by their picture's name")


def approve_fill(store: Store, type_id: str, subject_id: str, name: str,
                 by: str | None = None) -> dict:
    """Approve one proposed fill into the pool: the picture becomes a pool
    entry in its slot, marked generated, with the picture it was made
    from as its provenance. The fill record stays, settled as approved,
    so the slot keeps the story of how its picture arrived. Approving
    into an occupied slot supersedes the slot's previous current entry
    (#1100) — the approved picture is the slot's now — and over an
    identity occupant that is a design change, like any primary
    replacement."""
    doc = _doc(store, type_id, subject_id)
    fill = _find_proposed_fill(doc, name)
    _check_placement(store.game, type_id, fill["family"], fill["slot"],
                     subject_signatures(doc))
    path = str(fill.get("path") or "")
    if not path or not _abs(store, path).is_file():
        raise ValueError(f"the fill for {fill['family']}/{fill['slot']} names a picture "
                         f"that is not there ({path or 'none recorded'}) — it cannot join "
                         f"the pool; reject it and fill the slot again")
    entry = {"path": path, "family": fill["family"], "slot": fill["slot"],
             "source": "generated"}
    if fill.get("from"):
        entry["from"] = fill["from"]
    _refs_of(doc)["pool"].append(entry)
    _seat_and_note(doc, entry, fill["family"], fill["slot"], by)
    fill["state"] = "approved"
    _sign(doc, by)
    return store.save(doc, propagate=False)


def reject_fill(store: Store, type_id: str, subject_id: str, name: str, reason: str,
                by: str | None = None) -> dict:
    """Reject one proposed fill, with the reason kept on the slot: the
    tree shows "tried, rejected, why", and the slot is not offered for
    filling again until it is named deliberately. The picture stays in
    the subject's refs folder as the record of the attempt; it never
    joins the pool."""
    doc = _doc(store, type_id, subject_id)
    if not str(reason or "").strip():
        raise ValueError("a rejection keeps its reason — say why this fill is not her, "
                         "so the slot can show it and the next fill can do better")
    fill = _find_proposed_fill(doc, name)
    fill["state"] = "rejected"
    fill["reason"] = str(reason).strip()
    _sign(doc, by)
    return store.save(doc, propagate=False)


# ---- the check sweep (#737) -----------------------------------------------------------

def ref_pool_problems(store: Store) -> list[str]:
    """Plain-words problems with reference pools, for `dd check`.

    A pool entry naming a file that is not there is a problem — every run
    fed that ref would be fed a hole — and so is the same picture listed
    twice in one pool. A slot holding two **current** entries is a
    problem the same way (#1100): a slot holds one current picture, so a
    record claiming two was written around the verbs — one of them
    belongs marked superseded, or in the loose pool. Records are read as
    written, so a subject whose record cannot be loaded is still judged
    on what its pool claims.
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
        currents: dict[tuple[str, str], list[str]] = {}
        for entry in refs["pool"]:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                continue
            path = entry["path"]
            if path in seen:
                out.append(f"{doc['type']}/{doc['id']}: ref {path} is listed twice in the pool")
            seen.add(path)
            if not _abs(store, path).is_file():
                out.append(f"{doc['type']}/{doc['id']}: ref {path} names a file that is not there")
            # A current video beside the slot's picture is the record's
            # shape since the #1213 guard (a video seating supersedes
            # nothing), not a second filling: this count is of pictures.
            # A plate beside it is the same shape (#2896): a plate
            # seating supersedes nothing and fills nothing.
            if (entry.get("family") and entry.get("slot")
                    and not entry.get("superseded") and not is_video(entry)
                    and not is_plate(entry)):
                currents.setdefault((str(entry["family"]), str(entry["slot"])),
                                    []).append(path)
        for (family, slot), paths in sorted(currents.items()):
            if len(paths) > 1:
                out.append(f"{doc['type']}/{doc['id']}: {family}/{slot} holds more than one "
                           f"current ref ({', '.join(paths)}) — a slot holds one current "
                           f"picture; the rest belong superseded or loose")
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
            if path.is_file() and path.suffix.lower() in REF_EXTS and _rel(store, path) not in named:
                out.append(f"{doc['type']}/{doc['id']}: {path.name} sits in the pool folder "
                           f"but no ref names it — add it or take it out")
    return out


def ref_primary_notes(store: Store) -> list[str]:
    """Plain-words notes on subjects with refs but no primary, for `dd check`.

    The primary references are the identity family's entries — structural,
    never a flag — and they lead every run fed references: the assembly's
    default layer is the subject's identity entries, so a subject whose
    pool holds refs but seats none of them in the identity family leaves
    that layer empty, and what a run looks at is whatever crop a consumer
    picks by hand (#1245). A note, not a problem: a loose pool is a
    designed state, and a subject mid-harvest may be pool-only on its way
    somewhere — but the gap is named here, at filing time, instead of
    surfacing at generation time. A subject with no current refs at all
    is unstarted, not pool-only, and stays silent; a type the identity
    family does not plan for is out of scope — the model says the
    designation does not apply to it. Records are read as written, as in
    the pool sweep above.
    """
    families = load_families(store.game)
    fam = family_for(families, "identity")
    if fam is None:
        return []
    planned = {t for t in store.game.types if fam in families_for_type(families, t)}
    out: list[str] = []
    for entry_row in store.list_subjects():
        try:
            doc = store.load_raw(entry_row["id"])
        except (ValueError, OSError):
            continue
        if doc.get("type") not in planned:
            continue
        refs = doc.get("refs")
        if not isinstance(refs, dict) or not isinstance(refs.get("pool"), list):
            continue
        current = [e for e in refs["pool"] if isinstance(e, dict) and is_current(e)]
        if not current:
            continue
        if any(e.get("family") == fam["id"] for e in current):
            continue
        n = len(current)
        out.append(f"{doc['type']}/{doc['id']}: no primary (identity) reference among "
                   f"its {n} ref{'s' if n != 1 else ''} — a run fed its references has "
                   f"no designated primary to lead with; place one in the identity family")
    return out
