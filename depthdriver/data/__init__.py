"""Game data: facets, tags and typed links on subject records.

Slice 1 of the game-data store (spec item `game-data`): the shared layer
behind `dd data` and the studio JSON API (`/data/...`). One layer serves
the CLI, the studio and agents; the MCP server wraps it in a later PR.

A type declares `facets:` like it declares steps — `lore`, `dialog`, `tags`,
`stats` — and a record carries their values under `facets`. A list facet
(`tags`) holds words; every other facet holds field values. Typed links are
named once per game in `depthdriver/relations.yaml` (`dd.relations/1`); a
link is stored once, on the `from` record, and the inverse is computed when
reading. Without that file, links stay untyped as today.

A game may also name **datastreams** in `depthdriver/streams.yaml`
(`dd.streams/1`): groups of record homes (a step section, a facet, one
facet field, the links, the prompts), declared per subject type, that a
read may leave out by name — a read-time projection for ablation tests,
never a change to the stored record (see `project_record`).

The later game-data slices are built on this layer: the studio subject tabs
read it, `dd data export` regenerates the game's data file from it, and
`dd migrate` uses it to remove the mirrored link copies the old store wrote.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from depthdriver.config.host import who
from depthdriver.config.load import Game, read_or_refuse
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.store import ProjectedRecord, Store, _write
from depthdriver.data.progression import export_progression, load_progression
from depthdriver.data.refs import (  # noqa: F401  (the data layer's refs surface)
    FAMILIES_FILE, FAMILIES_SCHEMA, FILL_STATES, FILLS_DIR, PIC_EXTS, POOL_DIR,
    REF_EXTS, SIGNATURE_FAMILY, SOURCES, VID_EXTS, WHEN_KEYS,
    add_ref, add_ref_rule, add_signature, all_associations, approve_fill, assemble_refs,
    association_entries, association_feed, association_words, associations_for_run,
    auto_accept_families, brick_ref_declaration, cast_types, facet_ref_note,
    families_for_type, families_with_origin, family_for, fill_picture_path,
    fill_targets, game_families,
    identity_entries, ingest_cell_catalog, is_current, is_plate, is_video, lift_facet_refs,
    load_families, note_design_change, place_ref, plate_entries, plate_ref,
    plates_for_form, read_cell_catalog, record_fill,
    ref_pool_notes, ref_pool_problems, ref_primary_notes, ref_sets, ref_tree, reject_fill,
    remove_family, remove_ref, remove_ref_rule, remove_signature,
    rule_feed, rule_matches, rule_words, run_pool, seed_ref, set_family,
    set_ref_rules, subject_fills, subject_folder, subject_ref_rules,
    subject_signatures, tag_ref,
    type_ref_rules, use_words, validate_family,
    validate_ref_declaration, validate_rule, workflow_ref_declaration,
)
from depthdriver.data.bodyroute import (  # noqa: F401  (the sprite body read, #1218)
    build_sprite_read, sprite_read_view,
)
from depthdriver.data.drift import ref_drift  # noqa: F401  (the drift check, #1017)
from depthdriver.data.sheetcheck import (  # noqa: F401  (the pool-sheet pattern check, #2400)
    candidate_words, sheet_pattern_candidates,
)
from depthdriver.data.voice import (  # noqa: F401  (the data layer's voice surface)
    BASIS_FAMILY, FAMILIES as VOICE_FAMILIES, SOURCES as VOICE_SOURCES,
    add_voice_ref_rule, citation_of,
    confirm_subject_profile, current_refs, find_voice_ref,
    note_voice_design_change, profile_view, recast_subject_voice,
    record_subject_profile,
    remove_voice_ref_rule, rule_matches as voice_rule_matches, seat_voice_ref,
    set_voice_ref_rules, subject_voice_rules, validate_voice_rule, voice_feed,
    voice_rule_feed, voice_rule_words, voice_use_words, voice_view,
)
# Facet fields that carry a subject's words about itself: a change to one of
# these is "a description or lore line changes" (game-data.md §3.3a/§3.6).
WORDS_FIELDS = ("description", "lore")

# Facet and step fields whose words the pictures follow: setting one to new
# words is a design change (issue #1100) — the About prose (description,
# and an appearance field where a game declares one), the lore line
# itself, and the body step's shape, whose shipped field help calls it
# "plain description the pictures follow". A design change is recorded on
# the record and stamps the subject's refs as predating it
# (data.refs.note_design_change).
DESIGN_FIELDS = ("description", "appearance", "lore", "shape")

RELATIONS_SCHEMA = "dd.relations/1"
RELATIONS_FILE = "relations.yaml"
PROP_KINDS = ("text", "number", "bool", "choice")
PROP_DECL_KEYS = ("kind", "values", "many", "required")
# Pair records (#838, relation-model extension slice 1): a checked statement
# about a pair of subjects that asserts NO relation, stored on the
# from-subject's record in its own `pair_records` list, beside `links` and
# never inside it. The claim vocabulary is closed in the model — a game
# cannot declare more claim words — because the `dd check` contradiction
# rule and the studio's rendering both key off these four words.
PAIR_CLAIMS = ("absent", "unattested", "distinct", "co-present")
PAIR_RECORD_FIELDS = ("with", "claim", "about_rel", "scope", "note", "source")
# Link qualifiers (relation-model extension §0): model-level fields that
# live on a link beside `rel` and `id`. A prop is per-relation, declared in
# the game's relations.yaml and validated against that declaration; a
# qualifier is structural — it says what the link *is* (what it is about,
# which phase of its pair it is, whether an end names a kind, how much of
# the claim an end carries) — and means the same on every relation in
# every game, so it is available without declaration and is never a prop.
# The names are reserved: a game declaring a prop with one of these names
# has made a collision the model cannot read unambiguously, and `dd check`
# names it (see `stored_link_fit`). `about` landed with extension slice 2
# (#839), `phase` with slice 3 (#840), and the kind fields and
# `participation` with slice 4 (#841), completing the family; the names
# were reserved from slice 2 on, so the reservation and `_props_of`
# covered the whole family before every member landed.
LINK_QUALIFIERS = ("about", "phase", "from_kind", "to_kind", "participation")
# The `participation` qualifier's whole vocabulary (#841, design §4.2):
# a link's claim is part of a larger whole whose remainder is elsewhere
# and unstated. `partial` is the only value the model ships — it is
# qualitative by design: no percentages, no shares that must sum to
# one, and the remainder is allowed to stay permanently unknown.
PARTICIPATION_VALUES = ("partial",)
LORE_EXTS = (".md", ".markdown")
MAX_LORE_BYTES = 1_000_000  # a markdown lore file is small; anything bigger is refused in plain words


# ---- relations ---------------------------------------------------------------

def load_relations(game: Game) -> dict:
    """The game's typed links (`dd.relations/1`), or none when the game has no file.

    Refuses in plain words when the file is malformed, names an unknown type,
    repeats a relation, declares a prop of an unknown kind, or gives an
    inverse a name another relation already owns — as its id or as its own
    inverse. Relation ids and inverses are one namespace when links are read
    back (a link in is shown under its relation's inverse, and a recipe's
    `{tags: <name>}` pools by that shown name), so two relations sharing one
    name would mix their links under it. A symmetric relation's inverse is
    its own id, which stays allowed: the name is still that one relation's.
    """
    path = game.content / RELATIONS_FILE
    if not path.is_file():
        return {"schema": RELATIONS_SCHEMA, "relations": []}
    doc = read_or_refuse(path, RELATIONS_FILE) or {}
    problems = validate_schema(doc, "relations", RELATIONS_FILE)
    if problems:
        raise ValueError("; ".join(problems))
    seen: set[str] = set()
    for rel in doc["relations"]:
        if rel["id"] in seen:
            raise ValueError(f"relations.yaml: relation {rel['id']!r} is listed twice")
        seen.add(rel["id"])
        for side in ("from", "to"):
            for t in rel[side]:
                if t not in game.types:
                    raise ValueError(f"relations.yaml: relation {rel['id']!r} names unknown type {t!r}")
        for name, declared in (rel.get("props") or {}).items():
            _check_prop_decl(rel["id"], name, declared)
        interactions = rel.get("interactions") or []
        if len(set(interactions)) != len(interactions):
            raise ValueError(f"relations.yaml: relation {rel['id']!r} lists an interaction twice")
    _check_inverse_names(doc["relations"])
    return doc


def _check_inverse_names(relations: list) -> None:
    """Refuse an inverse name another relation already owns, in plain words.

    Ids and inverses are one namespace on the read side: a link in is shown
    under its relation's inverse, and `{tags: <name>}` pools the neighbours a
    subject shows under that name. An inverse equal to a different relation's
    id, or shared as the inverse of two relations, would mix both relations'
    links under one name. A symmetric relation's inverse is its own id —
    the name belongs to that one relation, so it stays allowed.
    """
    ids = {rel["id"] for rel in relations}
    inverse_owner: dict[str, str] = {}
    for rel in relations:
        inverse = rel.get("inverse")
        if inverse is None:
            continue
        if inverse != rel["id"] and inverse in ids:
            raise ValueError(
                f"relations.yaml: relation {rel['id']!r} has inverse {inverse!r}, which is "
                f"relation {inverse!r} itself — ids and inverses are one namespace when links "
                "are read back, so the inverse must be a name no other relation uses")
        owner = inverse_owner.get(inverse)
        if owner is not None and owner != rel["id"]:
            raise ValueError(
                f"relations.yaml: relations {owner!r} and {rel['id']!r} share the inverse "
                f"{inverse!r} — ids and inverses are one namespace when links are read back, "
                "so each relation's inverse must be its own name")
        inverse_owner.setdefault(inverse, rel["id"])


def prop_decl(declared: object) -> dict:
    """One prop declaration in its full shape.

    A declaration is the bare kind word (`note: text`) or an object
    (`{kind: choice, values: [dutiful, lethal], many: true}`); both read
    as {kind, values, many, required} with the object's optional parts
    defaulted off. The shape is assumed valid — `load_relations` refuses
    a malformed declaration in plain words when the file is read.
    """
    if isinstance(declared, dict):
        return {"kind": declared.get("kind"),
                "values": list(declared.get("values") or []),
                "many": bool(declared.get("many")),
                "required": bool(declared.get("required"))}
    return {"kind": declared, "values": [], "many": False, "required": False}


def _check_prop_decl(rel_id: str, name: str, declared: object) -> None:
    """Refuse a malformed prop declaration in plain words.

    The bare kind word is the whole declaration for a plain prop; the
    object form adds `values` (a choice's list of allowed words), `many`
    (the value is a list of the kind) and `required` (a link must carry
    the prop). A choice must name its values, so it only exists in the
    object form.
    """
    where = f"relations.yaml: relation {rel_id!r} prop {name!r}"
    if isinstance(declared, str):
        if declared == "choice":
            raise ValueError(f"{where} is a choice, so declare it as an object naming its values: "
                             "{kind: choice, values: [...]}")
        if declared not in PROP_KINDS:
            raise ValueError(f"{where} has kind {declared!r} (want text, number or bool, "
                             "or an object: {kind: choice, values: [...]})")
        return
    if not isinstance(declared, dict):
        raise ValueError(f"{where} must be a kind word (text, number or bool) or an object: "
                         "{kind: ..., values: [...], many: ..., required: ...}")
    for key in declared:
        if key not in PROP_DECL_KEYS:
            raise ValueError(f"{where} declares unknown key {key!r} (want kind, values, many or required)")
    kind = declared.get("kind")
    if kind not in PROP_KINDS:
        raise ValueError(f"{where} has kind {kind!r} (want text, number, bool or choice)")
    values = declared.get("values")
    if kind == "choice":
        if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
            raise ValueError(f"{where} is a choice, so its values must be a non-empty list of words")
        if len(set(values)) != len(values):
            raise ValueError(f"{where} lists a value twice in its choice values")
    elif values is not None:
        raise ValueError(f"{where} names values, but only a choice prop has a list of values")
    for flag in ("many", "required"):
        if flag in declared and not isinstance(declared[flag], bool):
            raise ValueError(f"{where} declares {flag} as {declared[flag]!r} (want true or false)")


def relation_for(relations: dict, rel_id: str) -> dict | None:
    for rel in relations.get("relations") or []:
        if rel["id"] == rel_id:
            return rel
    return None


def inverse_of(relations: dict, rel_id: str) -> str:
    rel = relation_for(relations, rel_id)
    return rel["inverse"] if rel else rel_id


def is_symmetric(rel: dict | None) -> bool:
    """Whether a declared relation names itself as its own inverse (`related`,
    whose inverse is `related`): the link reads the same from both ends, so
    there is only the one link, whichever side it was added from."""
    return rel is not None and rel.get("inverse") == rel.get("id")


def _link_between(links: list, rel_id: str, other_id: str) -> dict | None:
    """The stored link with this relation to this subject, or None."""
    for link in links:
        if link.get("rel") == rel_id and link.get("id") == other_id:
            return link
    return None


# ---- streams -----------------------------------------------------------------

STREAMS_SCHEMA = "dd.streams/1"
STREAMS_FILE = "streams.yaml"


def load_streams(game: Game) -> dict:
    """The game's named datastreams (`dd.streams/1`), or none when the game has no file.

    A stream names the homes its data lives in, per subject type: a whole
    step section (`sections.<step>`), a whole facet (`facets.<facet>`), one
    facet field (`facets.<facet>.<field>`), the links (`links`) or the
    prompts (`prompts`) — that is the whole grammar. The key `all` gives
    the homes for every type; a type's own list replaces `all` for that
    type, never merges with it. Refuses in plain words when the file is
    malformed, repeats a stream or a home, names an unknown type, or names
    a section, facet or field the type does not have.
    """
    path = game.content / STREAMS_FILE
    if not path.is_file():
        return {"schema": STREAMS_SCHEMA, "streams": []}
    doc = read_or_refuse(path, STREAMS_FILE) or {}
    problems = validate_schema(doc, "streams", STREAMS_FILE)
    if problems:
        raise ValueError("; ".join(problems))
    seen: set[str] = set()
    for stream in doc["streams"]:
        if stream["id"] in seen:
            raise ValueError(f"streams.yaml: stream {stream['id']!r} is listed twice")
        seen.add(stream["id"])
        for type_key, homes in (stream.get("homes") or {}).items():
            if type_key != "all" and type_key not in game.types:
                raise ValueError(f"streams.yaml: stream {stream['id']!r} names unknown type {type_key!r}")
            if len(set(homes)) != len(homes):
                raise ValueError(f"streams.yaml: stream {stream['id']!r} lists a home twice for {type_key}")
            targets = list(game.types) if type_key == "all" else [type_key]
            for home in homes:
                for target in targets:
                    _check_home(game, stream["id"], target, home)
    return doc


def _check_home(game: Game, stream_id: str, type_id: str, home: object) -> None:
    """One stream home must fit the closed grammar and name something the type has."""
    where = f"streams.yaml: stream {stream_id!r} home {home!r}"
    if home in ("links", "prompts"):
        return
    parts = home.split(".") if isinstance(home, str) else []
    if len(parts) == 2 and parts[0] == "sections":
        if parts[1] not in game.steps(type_id):
            raise ValueError(f"{where}: {type_id} has no step {parts[1]!r}")
        return
    if len(parts) in (2, 3) and parts[0] == "facets":
        spec = game.facet_spec(type_id, parts[1])
        if spec is None:
            raise ValueError(f"{where}: {type_id} has no facet {parts[1]!r}")
        if len(parts) == 3:
            fields = {f["key"] for f in spec.get("fields") or [] if f.get("key")}
            if parts[2] not in fields:
                raise ValueError(f"{where}: {type_id} facet {parts[1]!r} has no field {parts[2]!r}")
        return
    raise ValueError(f"{where}: a home is sections.<step>, facets.<facet>, "
                     f"facets.<facet>.<field>, links or prompts")


def stream_for(streams: dict, stream_id: str) -> dict | None:
    for stream in streams.get("streams") or []:
        if stream["id"] == stream_id:
            return stream
    return None


# ---- reading -----------------------------------------------------------------

def row(doc: dict) -> dict:
    """The public summary of a record: id, type, name, project and tags.

    The project rides along (#1244) so a name search states whose design
    each match is: two records for one character in two projects come
    back with their projects named, not as two indistinguishable rows a
    consumer picks between silently. A record with no project stated
    says None — unstated, the state of every record written before the
    field existed.
    """
    return {"id": doc["id"], "type": doc["type"], "name": doc["name"],
            "project": doc.get("project"),
            "tags": list((doc.get("facets") or {}).get("tags") or [])}


def get(store: Store, type_id: str, subject_id: str, exclude=None) -> dict:
    """One record. Refuses when there is no such subject, or it is another type.

    With `exclude` — stream names the game declares in `streams.yaml` —
    the record comes back as a projection instead: a copy with those
    streams' homes removed (see `project_record`). The stored record is
    never touched, and the projection can never be saved.
    """
    if type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    doc = store.load(subject_id)
    if doc["type"] != type_id:
        raise ValueError(f"{subject_id} is a {doc['type']}, not a {type_id}")
    if exclude is None:
        return doc
    return project_record(store.game, doc, exclude)


def _held(value: object) -> bool:
    """Whether a record home holds anything — an empty block ablates nothing."""
    return value not in (None, "", [], {})


def _remove_home(doc: dict, home: str) -> bool:
    """Take one home out of a projected copy; True when it held data to take."""
    if home in ("links", "prompts"):
        if home not in doc:
            return False
        value = doc.pop(home)
        if home == "prompts" and isinstance(value, dict):
            return _held(value.get("detail")) or _held(value.get("steps"))
        return _held(value)
    parts = home.split(".")
    if parts[0] == "sections":
        sections = doc.get("sections")
        if not isinstance(sections, dict) or parts[1] not in sections:
            return False
        value = sections.pop(parts[1])
        return _held(value.get("data")) if isinstance(value, dict) else _held(value)
    facets = doc.get("facets")
    if not isinstance(facets, dict):
        return False
    if len(parts) == 2:
        if parts[1] not in facets:
            return False
        return _held(facets.pop(parts[1]))
    holder = facets.get(parts[1])
    if isinstance(holder, dict) and parts[2] in holder:
        del holder[parts[2]]
        return True
    return False


def project_record(game: Game, doc: dict, exclude) -> ProjectedRecord:
    """A copy of one record with the named streams' homes removed.

    The read-time projection the streams exist for: pull a subject with
    one stream left out, feed the copy onward, and the ablation is
    attributable — the copy says which streams it left out (`excluded`:
    the ones that removed something; `absent`: the ones that removed
    nothing on this record's type, because the type has no homes for
    them or the homes held nothing). Stream names, never raw paths: the
    homes map is the game's declaration in `streams.yaml`. An unknown
    name refuses in plain words, and so does any exclusion in a game
    that declares no streams — silently returning the whole record
    would fake a successful block.

    The stored record is never altered, and the copy can never be
    saved: it is a `ProjectedRecord`, which `Store.save` refuses (a
    save would refill the removed homes as empty and silently blank
    the streams' real data). A projected record is for reading and
    feeding onward, never for saving.
    """
    names = list(exclude or [])
    streams = load_streams(game)
    declared = [s["id"] for s in streams.get("streams") or []]
    if names and not declared:
        raise ValueError("this game declares no streams — name them in depthdriver/streams.yaml "
                         "before asking to leave one out of a read")
    for name in names:
        if name not in declared:
            raise ValueError(f"unknown stream {name!r} — this game declares: {', '.join(declared)}")
    out = ProjectedRecord(copy.deepcopy(doc))
    out.excluded = []
    out.absent = []
    homes_by_stream = {s["id"]: (s.get("homes") or {}) for s in streams.get("streams") or []}
    for name in names:
        homes = homes_by_stream[name]
        paths = homes[doc["type"]] if doc["type"] in homes else homes.get("all") or []
        removed = False
        for home in paths:
            removed = _remove_home(out, home) or removed
        (out.excluded if removed else out.absent).append(name)
    return out


def find(store: Store, type_id: str | None = None, tag: str | None = None,
         name: str | None = None) -> list[dict]:
    """Subjects matching every filter given: type, one tag, words in the name.

    Type and name are compared on the index row, and the tag is answered
    from the backend's tag index, so only the matching records are loaded
    (issue #1962) — the tag is then checked on the loaded record itself,
    as it always was, so the answer is the records' own. (The index row
    carries the record's name as the backend wrote it; an index that has
    drifted from its records is `dd check`'s catch, issue #1957.)
    """
    if type_id is not None and type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    tagged = store.ids_with_tag(tag) if tag is not None else None
    out: list[dict] = []
    for entry in store.list_subjects():
        if type_id is not None and entry["type"] != type_id:
            continue
        if name is not None and name.lower() not in entry["name"].lower():
            continue
        if tagged is not None and entry["id"] not in tagged:
            continue
        doc = store.load(entry["id"])
        if tag is not None and tag not in ((doc.get("facets") or {}).get("tags") or []):
            continue
        out.append(row(doc))
    return out


def _project_words(doc: dict) -> str:
    """A record's stated project, in words for a sentence: its name, or
    "no stated project" when the record carries none (#1244)."""
    project = doc.get("project")
    return f"project {project}" if isinstance(project, str) and project.strip() else "no stated project"


def resolve_subject(store: Store, name: str, type_id: str | None = None,
                    project: str | None = None) -> dict:
    """Bind one name to one record, with the binding stated — never silent.

    A store can hold one character's records for several projects (#1244):
    each record states its project, and a step that resolves the character
    by name must bind the caller's project's record, or say plainly what
    it bound instead. `project` is the caller's project; left out, it is
    the store's own (the game's fixed id — its display name while the
    game carries no id yet, #1959). Matching is the whole name, case
    aside — a search for words in names is `find`'s job; this is the
    binding a generation or anchoring step acts on.

    The answer is {"record": the bound record, "project": its stated
    project or None, "note": the binding in plain words}. The rules:

    - A candidate in the caller's project binds. When same-name records
      in other projects (or with none stated) were passed over, the note
      names them — the crossing existed and the answer says so.
    - No candidate in the caller's project, but exactly one candidate:
      it binds, and the note names the crossing — another project's
      record, or one with no project stated, serving the caller.
    - Candidates spanning projects with none in the caller's, or several
      in the caller's own project: refused, every candidate named with
      its project. Choosing would be a guess, and a guess is how the
      wrong project's design ships.
    - No candidate at all: refused, in plain words.
    """
    if type_id is not None and type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name is required")
    caller = project if isinstance(project, str) and project.strip() else store.game.project_id
    wanted = name.strip().lower()
    candidates: list[dict] = []
    for entry in store.list_subjects():
        if type_id is not None and entry["type"] != type_id:
            continue
        # The name is compared on the index row first (issue #1962):
        # only the records actually named `name` are loaded, and the
        # binding below reads them exactly as it always did.
        if entry["name"].strip().lower() != wanted:
            continue
        doc = store.load(entry["id"])
        if doc["name"].strip().lower() == wanted:
            candidates.append(doc)
    if not candidates:
        raise ValueError(f"no subject named {name.strip()!r}")
    mine = [d for d in candidates if d.get("project") == caller]
    others = [d for d in candidates if d.get("project") != caller]
    if len(mine) > 1:
        named = ", ".join(f"{d['type']}/{d['id']}" for d in mine)
        raise ValueError(f"{name.strip()!r} names {len(mine)} records in project {caller} "
                         f"({named}) — say which one by id")
    if mine:
        bound = mine[0]
        note = f"bound {bound['type']}/{bound['id']} — project {caller}, the caller's project"
        if others:
            passed = ", ".join(f"{d['type']}/{d['id']} ({_project_words(d)})" for d in others)
            note += f"; passed over same-name records outside it: {passed}"
        return {"record": bound, "project": bound.get("project"), "note": note}
    if len(candidates) == 1:
        bound = candidates[0]
        note = (f"bound {bound['type']}/{bound['id']} — {_project_words(bound)}, not the "
                f"caller's project {caller}: the only record named {name.strip()!r}, "
                f"bound across the project line and named here so the crossing is visible")
        return {"record": bound, "project": bound.get("project"), "note": note}
    named = ", ".join(f"{d['type']}/{d['id']} ({_project_words(d)})" for d in candidates)
    raise ValueError(f"{name.strip()!r} names records in more than one project and none in "
                     f"project {caller} ({named}) — refusing to choose silently; "
                     f"say which one by id")


# ---- creating ----------------------------------------------------------------

def create_subject(store: Store, type_id: str, name: str, subject_id: str | None = None,
                   template: str | None = None, by: str | None = None) -> dict:
    """A new subject of a type: blank, or copied from a template subject.

    The one creation path every surface shares (the CLI, the MCP server,
    lore uploads, the studio and scenarios all end at `Store.create`), so
    the validation is the store's own: an unknown type, a name with nothing
    in it, a reserved or taken id, an id that does not fit the id shape, or
    a template of another type are each refused in plain words, and a
    refusal writes nothing. With no id given, the id is the name's slug.
    The store stamps the creation on the record (`created` / `created_by`,
    issue #2547); `by` names the acting identity where the surface knows
    it, the way the edit paths' `_sign` does.
    """
    return store.create(type_id, name, subject_id, template, by=by)


# ---- values ------------------------------------------------------------------

def _bad(kind: str, value: object) -> str | None:
    """Plain-words reason the value does not fit its kind, or None when it fits."""
    if kind in ("text", "long", "color", "subject"):
        return None if isinstance(value, str) else f"want words, got {type(value).__name__}"
    if kind == "image":
        if not isinstance(value, str) or not value.strip():
            return "want the name of a picture file"
        if Path(value).is_absolute():
            return "want the name of a picture file in the game, not a path on this machine"
        if Path(value).suffix.lower() not in PIC_EXTS:
            return "want the name of a picture file (a .png, .jpg or .webp)"
        return None
    if kind == "number":
        return None if isinstance(value, (int, float)) and not isinstance(value, bool) else "want a number"
    if kind == "bool":
        return None if isinstance(value, bool) else "want yes or no (true or false)"
    if kind == "choice":
        return None if isinstance(value, str) else "want one word, got " + type(value).__name__
    if kind in ("multi", "list"):
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            return "want a list of words"
        return None
    if kind == "table":
        if not isinstance(value, list) or any(not isinstance(v, dict) for v in value):
            return "want a list of rows"
        return None
    if kind == "group":
        return None if isinstance(value, dict) else "want an object"
    return f"unknown kind {kind!r}"


def check_value(field: dict, value: object, where: str) -> None:
    """Raise ValueError in plain words when the value does not fit the field."""
    kind = field.get("kind") or "text"
    bad = _bad(kind, value)
    if bad:
        raise ValueError(f"{where}: {bad}")
    options = field.get("options")
    if kind == "choice" and isinstance(options, list) and value not in options:
        raise ValueError(f"{where}: {value!r} is not one of {', '.join(options)}")
    if kind == "multi" and isinstance(options, list):
        missing = [v for v in value if v not in options]  # type: ignore[union-attr]
        if missing:
            raise ValueError(f"{where}: {', '.join(missing)} is not in {', '.join(options)}")
    if kind == "table":
        columns = {c["key"]: c for c in field.get("columns") or [] if c.get("key")}
        for i, item in enumerate(value):  # type: ignore[union-attr]
            for key in item:
                if key not in columns:
                    raise ValueError(f"{where} row {i + 1}: no column {key!r}")
            for key, col in columns.items():
                if key in item:
                    check_value(col, item[key], f"{where} row {i + 1} {key}")
    if kind == "group":
        subs = {f["key"]: f for f in field.get("fields") or [] if f.get("key")}
        for key in value:  # type: ignore[union-attr]
            if key not in subs:
                raise ValueError(f"{where}: no field {key!r}")
        for key, sub in subs.items():
            if key in value:  # type: ignore[operator]
                check_value(sub, value[key], f"{where}.{key}")


def _parse_list_value(value: object) -> list[str]:
    """A list facet's value: a list already, or words split on commas."""
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    raise ValueError("tags want words, separated by commas")


def set_chain_edits(store: Store, type_id: str, subject_id: str, edits: object,
                    by: str | None = None) -> dict:
    """Replace a subject's chain edits — the same edits the studio's steps editor
    writes (`bypass`, `remove`, `move`, `insert`, `params`, `link`, `unlink`).

    The edits must fit the subject's chain: `chain.apply_edits` names the first
    problem in plain words and nothing is written. An empty list takes the
    chain off the record, so the subject follows its type again. Cable problems
    the edits cause are `dd check`'s to name (its sweep walks every subject's
    chain), the same division as saving a record by hand.
    """
    doc = get(store, type_id, subject_id)
    _apply_chain_edits(store, doc, type_id, edits, by=by)
    return store.save(doc, propagate=False)


def _apply_chain_edits(store: Store, doc: dict, type_id: str, edits: object,
                       by: str | None = None) -> None:
    """`set_chain_edits` without the save: validate and edit `doc` in memory."""
    if edits in (None, []):
        doc.pop("chain", None)
    else:
        if not isinstance(edits, list):
            raise ValueError("chain edits must be a list of changes")
        # The chain edit-applier is handed in on the game at the load
        # (issue #1794), as at the store's save.
        apply_edits = store.game.chain_edits
        if apply_edits is None:
            raise ValueError("this game was loaded without its chain editor — "
                             "load it through load_game, which hands it in")
        _, problems = apply_edits(store.game, type_id, edits)
        if problems:
            raise ValueError(problems[0])
        doc["chain"] = {"edits": copy.deepcopy(edits)}
    _sign(doc, by)


def set_pictures(store: Store, doc: dict, value: object,
                 by: str | None = None) -> dict:
    """Set the subject's picture registry — the whole list of its pictures.

    The registry is the record's own top-level `pictures` block (#1951):
    store-owned, and the same one the Studio judges in, so a standing set
    here is the standing the export reads. Each row names its file and
    carries its standing (its `state` — pending, approved, rejected or
    hidden; pending when the row states none) and whatever else the
    caller keeps beside it — its provenance, a pose, anchors, a note —
    in the row's own keys. The value is the whole list: a row naming a
    file the registry already holds keeps that picture's id and any
    field the row does not name (a kept copy, a judgement's view), and
    a picture the list does not name leaves the registry. A row naming
    its standing `status` is refused in plain words — the standing's
    one name is `state` now. Anything else malformed is refused the
    same way and nothing is written.
    """
    _apply_pictures(doc, value, by=by)
    return store.save(doc, propagate=False)


def _apply_pictures(doc: dict, value: object, by: str | None = None) -> None:
    """The pictures setter, without the save: validate and edit `doc` in memory."""
    from depthdriver.core import pictures as picreg

    if not isinstance(value, list) or any(not isinstance(e, dict) for e in value):
        raise ValueError("pictures: want a list of rows")
    for i, entry in enumerate(value):
        if not isinstance(entry.get("file"), str) or not entry["file"].strip():
            raise ValueError(f"pictures row {i + 1}: each picture needs its file, in words")
        if "status" in entry:
            raise ValueError(f"pictures row {i + 1}: a picture's standing is its state now "
                             f"(pending, approved, rejected or hidden), not status")
        if "state" in entry and entry["state"] not in picreg.STATES:
            raise ValueError(f"pictures row {i + 1}: state is pending, approved, "
                             f"rejected or hidden, not {entry['state']!r}")
    scratch = {"id": doc.get("id"), "pictures": {}}
    for entry in value:
        existing = picreg.find_by_file(doc, entry["file"])
        merged = dict(existing) if existing else {}
        merged.update(entry)
        picreg.add_picture(scratch, merged)
    doc["pictures"] = scratch["pictures"]
    _sign(doc, by)


def set_section_field(store: Store, type_id: str, subject_id: str, step: str,
                      field_key: str, value: object, by: str | None = None) -> dict:
    """Set one field of one step's section (`sections.dialog.lines`).

    A record holds each step's own data under `sections` — the lines an NPC
    says, the clips it animates with, the notes on its details step. The
    value must fit the field the step declares, checked with the same
    `check_value` a facet field goes through; anything else is refused in
    plain words and nothing is written. The section's other fields are left
    as they are. The pictures are no section at all — they are the
    record's own registry, set through the `pictures` path instead
    (see `set_pictures`).
    """
    doc = get(store, type_id, subject_id)
    _apply_section_field(store, doc, type_id, step, field_key, value, by=by)
    return store.save(doc, propagate=False)


def _apply_section_field(store: Store, doc: dict, type_id: str, step: str,
                         field_key: str, value: object,
                         by: str | None = None, gate=None) -> None:
    """`set_section_field` without the save: validate and edit `doc` in memory.

    `gate` is the Studio's step gate, supplied by the Studio's set
    operations (DD #2873): a callable that refuses in plain words when
    the step may not change. The record writer itself carries no gate —
    the hook is how an operation applies the Studio's law to a write
    that passes through this body."""
    if step not in store.game.steps(type_id):
        if step == "pictures":
            raise ValueError("the pictures are the record's own registry now, "
                             "not a section: set them with the path `pictures`")
        raise ValueError(f"{type_id} has no step {step!r}")
    spec = store.game.step_spec(type_id, step)
    fields = {f["key"]: f for f in spec.get("fields") or [] if f.get("key")}
    field = fields.get(field_key)
    if field is None:
        raise ValueError(f"{type_id} step {step} has no field {field_key!r}")
    if gate is not None:
        gate(doc, step)
    check_value(field, value, f"{step}.{field_key}")
    section = doc.setdefault("sections", {}).setdefault(step, {"data": {}})
    data = section.setdefault("data", {})
    # A design field set to the words it already holds changes nothing,
    # so it records nothing (the set_field rule, #1100).
    design_changed = field_key in DESIGN_FIELDS and data.get(field_key) != value
    data[field_key] = value
    _sign(doc, by)
    if design_changed:
        note_design_change(doc, "prose", f"sections.{step}.{field_key} was rewritten", by)
        note_voice_design_change(doc, "prose",
                                 f"sections.{step}.{field_key} was rewritten", by)


def set_field(store: Store, type_id: str, subject_id: str, path: str,
              value: object, by: str | None = None, gate=None) -> dict:
    """Set one facet field (`lore.description`) or a whole list facet (`tags`).

    The value must fit the field the type declares; anything else is refused
    in plain words and nothing is written. A facet is addressed without a
    `facets.` prefix (`lore.description`, not `facets.lore.description`);
    a path that starts with that prefix is refused with the path written
    the accepted way. A first part that names a step of the type rather
    than a facet (`stats.hp`, where `stats` is a step) is refused with the
    `sections.<step>.<field>` path written out. The path `chain.edits` sets the subject's chain edits
    instead (a list of changes; see `set_chain_edits`), the path `project`
    sets the project the record's design belongs to (see `set_project`),
    `sections.<step>.<field>` sets one field of a step's section (see
    `set_section_field`), and `pictures` sets the subject's picture
    registry — the whole list of its pictures (see `set_pictures`). The record's
    `prompts` block (`prompts`, `prompts.detail`, `prompts.steps`) is a
    legacy block (issue #2062): stored and shown by `dd data get`, and a
    stream may name it as a home, but it is not a facet, no run reads
    it and no write path maintains it — it is not where a subject's
    words for a run live (those are the style lock, the step recipe and
    the step's own prose fields) — so a path that starts with `prompts`
    is refused in plain words and nothing is written.
    """
    doc = get(store, type_id, subject_id)
    words_changed = _apply_field(store, doc, type_id, subject_id, path, value, by=by, gate=gate)
    saved = store.save(doc, propagate=False)
    if words_changed and store.game.flag_linked(type_id):
        # The type opted in (game-data.md §3.6): the subjects linked to this
        # one, in either direction, are told its words changed. Every facet
        # edit goes through here — the CLI, the JSON API the studio uses,
        # the MCP set tool, the bulk set and lore uploads — so they all flag
        # the same way. Other facet edits flag nothing from this layer, the
        # way they never did; the store's own saves still flag as before.
        store.flag_linked(subject_id, by=by)
    return saved


def _apply_field(store: Store, doc: dict, type_id: str, subject_id: str,
                 path: str, value: object, by: str | None = None, gate=None) -> bool:
    """`set_field` without the load or the save: validate one item and edit
    `doc` in memory (issue #1964).

    Returns True when the item changed a words field (the caller flags
    linked subjects after its one save). A refusal raises `set_field`'s
    own ValueError before the caller has written anything, so a caller
    applying several items to one copy gets all-or-nothing from the
    single save it makes at the end.
    """
    if path and path.strip() == "chain.edits":
        _apply_chain_edits(store, doc, type_id, value, by=by)
        return False
    if path and path.strip() == "pictures":
        _apply_pictures(doc, value, by=by)
        return False
    if path and path.strip() == "project":
        _apply_project(doc, value, by=by)
        return False
    if not path or not path.strip():
        raise ValueError("say which facet field to set, for example lore.description")
    parts = path.strip().split(".")
    if parts[0] == "prompts":
        raise ValueError(
            "prompts is not a facet. The record stores prompts.detail and prompts.steps, "
            "and dd data get shows them, but the block is legacy: a run does not read them, "
            "and no write path maintains them. "
            "The words a run sends are the style lock and the step recipe. "
            "Set a facet field, for example lore.description")
    if parts[0] == "sections":
        if len(parts) != 3:
            raise ValueError(f"{path!r} does not name a section field: say sections.<step>.<field>, "
                             "for example sections.dialog.lines")
        _apply_section_field(store, doc, type_id, parts[1], parts[2], value, by=by, gate=gate)
        return False
    if parts[0] == "facets":
        # The record stores facets under that key, so a path copied from
        # the JSON starts with it. The set grammar does not (issue #1219).
        rest = ".".join(part for part in parts[1:] if part)
        shown = rest or "lore.description"
        raise ValueError(f"facets are addressed without the prefix: {shown}")
    if len(parts) > 2:
        raise ValueError(f"{path!r} is too deep: set one facet field, for example lore.description")
    facet_id, field_key = parts[0], parts[1] if len(parts) == 2 else None
    spec = store.game.facet_spec(type_id, facet_id)
    if spec is None:
        if facet_id in store.game.steps(type_id):
            # The first part names a step of the type, not a facet (issue
            # #1913: the design's own tuning example wrote `stats.hp`).
            # Refuse with the sections path written out, so the caller
            # can copy the correction instead of guessing at the grammar.
            field = field_key if field_key is not None else "<field>"
            raise ValueError(f"{type_id} has no facet {facet_id!r}: {facet_id} is a step of "
                             f"{type_id}, so set its fields as sections.{facet_id}.{field}")
        raise ValueError(f"{type_id} has no facet {facet_id!r}")
    facets = doc.setdefault("facets", {})
    words_changed = False
    design_changed = False
    if spec.get("kind") == "list":
        if field_key is not None:
            raise ValueError(f"{facet_id} is a list of words: set the whole list, not {path!r}")
        words = _parse_list_value(value)
        bad = _bad("list", words)
        if bad:
            raise ValueError(f"{facet_id}: {bad}")
        facets[facet_id] = words
    else:
        if field_key is None:
            raise ValueError(f"say which field of {facet_id} to set, for example {facet_id}.description")
        fields = {f["key"]: f for f in spec.get("fields") or [] if f.get("key")}
        field = fields.get(field_key)
        if field is None:
            raise ValueError(f"{type_id} facet {facet_id} has no field {field_key!r}")
        check_value(field, value, f"{facet_id}.{field_key}")
        holder = facets.setdefault(facet_id, {})
        # A description or lore field set to the words it already holds
        # changes nothing, so it flags nothing.
        words_changed = field_key in WORDS_FIELDS and holder.get(field_key) != value
        design_changed = field_key in DESIGN_FIELDS and holder.get(field_key) != value
        holder[field_key] = value
    _sign(doc, by)
    if design_changed:
        note_design_change(doc, "prose", f"{facet_id}.{field_key} was rewritten", by)
        note_voice_design_change(doc, "prose",
                                 f"{facet_id}.{field_key} was rewritten", by)
    return words_changed


def set_project(store: Store, type_id: str, subject_id: str, value: object,
                by: str | None = None) -> dict:
    """State the project a record's design belongs to (#1244).

    A new record is stamped with the store's own project at creation;
    this is how a record filed for another project says so — the contest
    store holding a game's character, a design kept for a second project.
    The value is the project's fixed id as words (#1959) — the identity
    that project's own records are stamped with; nothing (None or empty)
    clears the statement back to unstated, the state of every record
    written before the field existed. Anything that is not words is
    refused and nothing is written.
    """
    doc = get(store, type_id, subject_id)
    _apply_project(doc, value, by=by)
    return store.save(doc, propagate=False)


def _apply_project(doc: dict, value: object, by: str | None = None) -> None:
    """`set_project` without the save: validate and edit `doc` in memory."""
    if value is not None and not isinstance(value, str):
        raise ValueError("project must be the id of the project the record belongs to, or nothing")
    doc["project"] = value.strip() if isinstance(value, str) and value.strip() else None
    _sign(doc, by)


def linked_flags(store: Store, subject_id: str, by: str | None = None) -> list[dict]:
    """The subjects linked to this one that hold a "Might need a look" flag
    from it: each with its id, type, name and the flag(s) it holds. Surfaces
    that save through the data layer (or the store) use this to say who was
    flagged, the same list whichever way the save went.

    A flag names the editor whose change raised it (`by` on the flag,
    issue #1248) when that change was signed; a flag written before
    attribution existed carries no name and is answered as it stands.
    When the caller names the editor asking (`by`), each answered flag
    also carries `mine` — true only when that editor's own change raised
    it — so an editor's view puts their own change set's flags first
    class while every other flag stays visible, attributed to its raiser
    or unnamed. Without `by` the answer is the flags as they stand."""
    name = (by or "").strip()
    out: list[dict] = []
    for other_id in sorted(store.linked_ids(subject_id) - {subject_id}):
        if not store.exists(other_id):
            continue
        other = store.load(other_id)
        soft = [f for f in other["dirty"]["soft"] if f.get("source") == subject_id]
        if name:
            soft = [{**f, "mine": f.get("by") == name} for f in soft]
        if soft:
            out.append({"id": other_id, "type": other["type"], "name": other["name"], "soft": soft})
    return out


def set_many(store: Store, type_id: str | None = None, tag: str | None = None,
             name: str | None = None, path: str = "", value: object = None,
             by: str | None = None, gate=None) -> dict:
    """Apply one facet-field change to everything `find` matches, in order.

    The bulk form the design doc left undesigned (game-data.md §3.5): each subject goes
    through the same `set_field` validation, so a bad value is refused the same way
    a single set is. It stops at the first refusal, so the answer says exactly what
    changed, what was refused and why, and what was never attempted. No matches
    means nothing applied and no refusal.
    """
    applied: list[dict] = []
    skipped: list[dict] = []
    rows = find(store, type_id, tag, name)
    for i, row in enumerate(rows):
        try:
            set_field(store, row["type"], row["id"], path, value, by=by, gate=gate)
        except ValueError as exc:
            return {"applied": applied,
                    "refused": {"type": row["type"], "id": row["id"], "reason": str(exc)},
                    "skipped": [{"type": r["type"], "id": r["id"]} for r in rows[i + 1:]]}
        applied.append({"type": row["type"], "id": row["id"]})
    return {"applied": applied, "refused": None, "skipped": skipped}


def set_fields(store: Store, type_id: str, subject_id: str, items: object,
               by: str | None = None, gate=None) -> dict:
    """Set several fields on ONE subject, all-or-nothing (issue #1211).

    Writing a subject used to be a create plus one set per field — a
    long chain of independent calls, so an interrupted writer left a
    partial record the next writer had to inventory and resume field
    by field. A batch takes the whole list of {"path", "value"} items
    for one subject: each item goes through `set_field`'s validation
    and in-memory edit (`_apply_field`), so every refusal is
    set_field's own words, and the batch applies every item to one
    in-memory copy and calls `store.save` once (issue #1964). If any
    item refuses, the refusal returns before any write: no record
    write, no change row, and no flag raised on a linked subject —
    the batch leaves nothing behind. The answer names the applied
    paths in order, or the refused item with its reason and the
    paths that were rolled back — and a refusal's answer carries a
    note saying in so many words that nothing was applied, so the
    empty applied list is never misread as partial success (issue
    #2062).
    """
    if not isinstance(items, list) or not items:
        raise ValueError("a batch is a list of items, each {\"path\": ..., \"value\": ...}")
    for i, item in enumerate(items):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) \
                or "value" not in item:
            raise ValueError(f"batch item {i + 1} must be an object with a path and a value")
    doc = get(store, type_id, subject_id)
    applied: list[str] = []
    words_changed = False
    for item in items:
        try:
            words_changed = _apply_field(store, doc, type_id, subject_id,
                                         item["path"], item["value"], by=by, gate=gate) \
                or words_changed
        except ValueError as exc:
            return {"subject": {"type": type_id, "id": subject_id},
                    "applied": [],
                    "refused": {"path": item["path"], "reason": str(exc)},
                    "rolled_back": applied,
                    "note": "nothing was applied: the batch is all-or-nothing, "
                            "so this refusal leaves the record exactly as it stood"}
        applied.append(item["path"])
    store.save(doc, propagate=False)
    if words_changed and store.game.flag_linked(type_id):
        store.flag_linked(subject_id, by=by)
    return {"subject": {"type": type_id, "id": subject_id},
            "applied": applied, "refused": None, "rolled_back": []}


def _sign(doc: dict, by: str | None) -> None:
    """Record who wrote, from --by or the host file's [me] name; skip when unknown."""
    name = (by or "").strip() or who()
    if name:
        doc["updated_by"] = name


# ---- links -------------------------------------------------------------------

def _check_prop_value(key: str, decl: dict, value: object) -> object:
    """One prop's value against its declaration, as it should be stored.

    A `many` prop stores a list: one given value is stored as a one-item
    list, several are validated item by item, a repeat is refused, and an
    empty list carries nothing so it is refused too. A choice value must
    be one of the declared values; the refusal names the list, so the
    writer learns the vocabulary from the refusal itself.
    """
    kind = decl["kind"]

    def one(item: object) -> object:
        if kind == "text" and not isinstance(item, str):
            raise ValueError(f"link prop {key!r} wants words")
        if kind == "number" and (not isinstance(item, (int, float)) or isinstance(item, bool)):
            raise ValueError(f"link prop {key!r} wants a number")
        if kind == "bool" and not isinstance(item, bool):
            raise ValueError(f"link prop {key!r} wants yes or no (true or false)")
        if kind == "choice" and item not in decl["values"]:
            raise ValueError(f"link prop {key!r} must be one of {', '.join(decl['values'])}")
        return item

    if not decl["many"]:
        return one(value)
    items = list(value) if isinstance(value, list) else [value]
    if not items:
        raise ValueError(f"link prop {key!r} wants at least one value")
    seen: set = set()
    for item in items:
        one(item)
        if item in seen:
            raise ValueError(f"link prop {key!r} lists {item!r} twice")
        seen.add(item)
    return items


def _check_props(rel: dict | None, props: dict) -> dict:
    """Props against the relation's declared props; returns them as they should be stored.

    With no declared relation the link is untyped: any props go, as long
    as they are plain values. With one, an undeclared prop name is
    refused, each value is checked against its declaration (see
    `_check_prop_value`), and a prop the declaration marks required
    must be there.
    """
    if rel is None:
        for key, value in props.items():
            if not isinstance(value, (str, int, float, bool)):
                raise ValueError(f"link prop {key!r} must be words, a number or yes/no")
        return dict(props)
    declared = rel.get("props") or {}
    for key in props:
        if key not in declared:
            raise ValueError(f"relation {rel['id']!r} has no prop {key!r}")
    out = {key: _check_prop_value(key, prop_decl(declared[key]), value)
           for key, value in props.items()}
    for key, raw in declared.items():
        if prop_decl(raw)["required"] and key not in props:
            raise ValueError(f"relation {rel['id']!r} needs its {key!r} prop: "
                             f"every {rel['id']} link must carry it")
    return out


def _parse_target(store: Store, target: str) -> tuple[str, str]:
    """A link target as (type, id), refusing in plain words when it is not one."""
    if not target or "/" not in target:
        raise ValueError("say which subject the link points at, as type/id (for example item/wolf-pelt)")
    target_type, _, target_id = target.partition("/")
    if not target_type or not target_id:
        raise ValueError("say which subject the link points at, as type/id (for example item/wolf-pelt)")
    if target_type not in store.game.types:
        raise ValueError(f"unknown type {target_type!r}")
    return target_type, target_id


def _symmetric_partners(store: Store, subject_id: str, rel_id: str) -> set[str]:
    """Every subject a symmetric relation links this one to, from either side:
    the targets of its own stored links, plus the subjects whose records hold
    the link pointing back (the copy lives on whichever side added it)."""
    partners: set[str] = set()
    for entry in store.list_subjects():
        doc = store.load(entry["id"])
        for link in doc["links"]:
            if link.get("rel") != rel_id:
                continue
            if entry["id"] == subject_id:
                partners.add(link["id"])
            elif link.get("id") == subject_id:
                partners.add(entry["id"])
    return partners


def _about_pair(about: object) -> tuple[str, str] | None:
    """A stored link's `about` as (type, id), or None when it is not one."""
    if not isinstance(about, str):
        return None
    type_id, _, subject_id = about.partition("/")
    if not type_id or not subject_id or "/" in subject_id:
        return None
    return type_id, subject_id


def _phase_seq(link: dict) -> int | None:
    """A stored link's phase seq, when its `phase` is well-formed: a
    positive integer. Anything else (no phase, a hand-edited shape) is
    None — reads never judge a stored link; the sweep names the shape."""
    phase = link.get("phase")
    if not isinstance(phase, dict):
        return None
    seq = phase.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        return None
    return seq


def _check_phase(phase: object) -> dict:
    """A link's `phase` as it should be stored: `{"seq": <positive int>,
    "scope": <text>}` with scope present only when stated. The seq is
    the phase's place in its pair's sequence — author-asserted story
    order, never derived from the scope's words — and the scope names
    the span the phase covers. Refuses in plain words."""
    if not isinstance(phase, dict):
        raise ValueError("a link's phase must be an object, for example "
                         "{\"seq\": 1, \"scope\": \"the first telling\"}")
    for key in phase:
        if key not in ("seq", "scope"):
            raise ValueError(f"a phase has no field {key!r}; its fields are seq and scope")
    seq = phase.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        raise ValueError("a phase's seq must be a positive whole number — its place in "
                         "the pair's sequence")
    stored: dict = {"seq": seq}
    scope = phase.get("scope")
    if scope is not None:
        if not isinstance(scope, str) or not scope.strip():
            raise ValueError("a phase's scope must be words naming the span it covers")
        stored["scope"] = scope.strip()
    return stored


def _check_kind_flag(value: object, field: str) -> bool:
    """A stated kind flag (`from_kind` / `to_kind`, #841) as a boolean:
    True says that end of the link names a kind — the subject as the
    name of a class of beings — not the individual. Unstated (None) is
    the individual, as links have always read. Anything that is not
    true or false refuses in plain words: there is exactly one
    alternative reading to mark, so the field is a boolean and the
    model builds no quantifier vocabulary on it."""
    if value is None:
        return False
    if not isinstance(value, bool):
        raise ValueError(f"link field {field!r} must be true or false: true says that end "
                         f"of the link names a kind, not the individual")
    return value


def _check_participation(value: object) -> str | None:
    """A stated `participation` (#841) as it should be stored: the one
    shipped value, or None when unstated (the link asserts as stated,
    unqualified). The value is a claim about causation — the event is
    attested and this link carries part of it — never a percentage or
    a share, so any other word refuses, naming the one value."""
    if value is None:
        return None
    if value not in PARTICIPATION_VALUES:
        raise ValueError(f"a link's participation is 'partial' or unstated — {value!r} is "
                         f"not a value it takes; 'partial' says the link carries part of "
                         f"the claim and the rest is elsewhere, never a percentage")
    return value


def _participation_of(link: dict) -> str | None:
    """A stored link's participation, well-formed: the shipped value,
    or None. Anything else (unstated, a hand-edited word) reads as
    None — reads never judge a stored link; the sweep names the shape."""
    value = link.get("participation")
    return value if value in PARTICIPATION_VALUES else None


def _link_matching(links: list, rel_id: str, other_id: str, about: str | None,
                   seq: int | None = None) -> dict | None:
    """The stored link with this relation to this subject carrying this
    `about` (None: the unqualified link) at this phase seq (None: the
    unphased link), or None. Link identity is (from, rel, to, about,
    phase.seq): two links between the same pair under one relation are
    two links exactly when their `about` differs — a reporter links to
    one recipient about several subjects — or when they are phases at
    different seqs of the pair's one sequence."""
    for link in links:
        if (link.get("rel") == rel_id and link.get("id") == other_id
                and link.get("about") == about and _phase_seq(link) == seq):
            return link
    return None


def _refuse_qualifier_props(props: dict) -> None:
    """Refuse a prop named for a link qualifier: the qualifier lives on
    the link beside its props, and a prop of the same name would leave
    the stored link unreadable — which field is the qualifier and which
    the prop? The write paths name the clash in plain words."""
    for key in props:
        if key in LINK_QUALIFIERS:
            raise ValueError(f"link prop {key!r} clashes with the link field of the same name — "
                             f"{key!r} is a link field, not a prop")


def _check_about(store: Store, about: str, type_id: str, subject_id: str,
                 target_type: str, target_id: str) -> str:
    """A link's `about` as it should be stored: the `type/id` of a third
    subject — one that is there, and is neither end of the link. A link
    about the subject it points at is an ordinary link carrying a note;
    a link about its own holder is a facet claim; both refuse here, in
    plain words, as does an about-subject that is not there."""
    parsed = _about_pair(about)
    if parsed is None:
        raise ValueError("say what the link is about, as type/id (for example item/wolf-pelt)")
    about_type, about_id = parsed
    if about_type not in store.game.types:
        raise ValueError(f"unknown type {about_type!r}")
    about_doc = store.load(about_id)
    if about_doc["type"] != about_type:
        raise ValueError(f"{about_id} is a {about_doc['type']}, not a {about_type}")
    if (about_type, about_id) == (type_id, subject_id):
        raise ValueError(f"a link cannot be about {about_type}/{about_id}: that is the subject "
                         f"holding it — 'about' names a third subject")
    if (about_type, about_id) == (target_type, target_id):
        raise ValueError(f"a link cannot be about {about_type}/{about_id}: that is the subject "
                         f"it points at — 'about' names a third subject")
    return f"{about_type}/{about_id}"


def _link_pair(store: Store, type_id: str, subject_id: str, rel_id: str,
               target: str, verb: str) -> tuple[str, str, str, dict, dict]:
    """The two records a link write names, with the relation tidied and
    the target read as (type, id): the head add_link, remove_link and
    update_link share — the relation named (the refusal speaks the
    caller's own `verb`), the target parsed, both records loaded and
    the target's stated type checked against its record."""
    if not rel_id or not rel_id.strip():
        raise ValueError(f"say which relation to {verb}, for example drops")
    rel_id = rel_id.strip()
    target_type, target_id = _parse_target(store, target)
    doc = get(store, type_id, subject_id)
    other = store.load(target_id)
    if other["type"] != target_type:
        raise ValueError(f"{target_id} is a {other['type']}, not a {target_type}")
    return rel_id, target_type, target_id, doc, other


def _link_relation(store: Store, rel_id: str, type_id: str,
                   target_type: str) -> dict | None:
    """The declared relation a link write runs under, or None when the
    game declares no such relation: a declared relation binds both ends
    to its declared types, refused in plain words when either end is
    outside them."""
    relations = load_relations(store.game)
    rel = relation_for(relations, rel_id)
    if rel is not None:
        if type_id not in (rel.get("from") or []):
            raise ValueError(f"relation {rel_id!r} does not start from {type_id}")
        if target_type not in (rel.get("to") or []):
            raise ValueError(f"relation {rel_id!r} does not point at {target_type}")
    return rel


def add_link(store: Store, type_id: str, subject_id: str, rel_id: str,
             target: str, props: dict | None = None, by: str | None = None,
             about: str | None = None, phase: dict | None = None,
             from_kind: bool = False, to_kind: bool = False,
             participation: str | None = None) -> dict:
    """Link one subject to another. Stored once, on the `from` record.

    `target` is `type/id`. When the game declares the relation, both ends
    must be of a declared type, the `max` count is kept, and props must match
    the declared ones. Otherwise the link is untyped and any props go, as
    long as they are plain values. Adding the same link twice changes nothing.

    `about` (extension slice 2, #839) names a third subject the link is
    about — its subject matter — as `type/id`: the reporter links to the
    recipient *about* the person reported on. It is a link field, not a
    prop: available on every relation without declaration, never an end
    of the link, and nothing ever traverses it. It is part of the link's
    identity, so one pair under one relation may carry several links
    that differ only in what they are about; an about-qualified link
    counts toward the relation's `max` like any other link of it.

    `phase` (extension slice 3, #840) makes the link one phase of its
    pair's sequence: `{"seq": <positive int>, "scope": <text, optional>}`.
    A phase is a state that held for a span and was then replaced — the
    pair's phased links, under whatever relations, share ONE sequence,
    so a pair that already holds a phase at the stated seq refuses a
    second one. `phase.seq` is part of the link's identity, so the same
    pair under the same relation at different seqs is different links.
    An unphased link is a standing link: it asserts without a time bound
    and coexists with the pair's phases. A phased link counts toward
    the relation's `max` like any other link of it.

    `from_kind` / `to_kind` (extension slice 4, #841) mark an end of
    the link as naming a **kind**, not the individual: the subject as
    the name of a class of beings, so the claim is of members of that
    kind. They are booleans — there is exactly one alternative reading
    to mark, and the model builds no quantifier vocabulary (some/all)
    on it — and they are endpoint-neutral: the corpus's kind-level end
    is the actor, so either end may carry one. Absent, an end is the
    individual, as links have always read. `participation` (also
    #841) states that the claim this link makes is only **part** of
    the whole it belongs to — the remainder exists, is elsewhere, and
    may stay permanently unnamed; its one shipped value is
    `"partial"`, qualitative, never a percentage or a share. Neither
    half implies the other: a kind may be a sole cause, an individual
    a partial one. Both are link fields, not props — available on
    every relation without declaration — and both are part of what
    the link *states*: restating the same link with different kind
    flags or a different participation refuses like different values,
    while links that differ in `about` or phase may each carry their
    own (a pair's arc may be kind-level in one phase and individual
    in another). The model validates their shape only; which verbs
    are causal, and whether a claim should have been partial, is the
    author's statement to make, not a fit the declarations can judge.

    A symmetric relation (its inverse is itself, like `related`) is the one
    link from both sides: when the target's record already holds it pointing
    back, adding it from this side is that same link — nothing more is
    stored, so no mirrored copy is ever written for `dd migrate` to clean
    up. Asking for it with different values than the stored link carries is
    refused, the same as adding the same link twice with different values.
    """
    rel_id, target_type, target_id, doc, other = _link_pair(
        store, type_id, subject_id, rel_id, target, "link with")
    rel = _link_relation(store, rel_id, type_id, target_type)
    if props is not None and not isinstance(props, dict):
        raise ValueError("link props must be an object")
    _refuse_qualifier_props(props or {})
    about_ref = (_check_about(store, about, type_id, subject_id, target_type, target_id)
                 if about is not None else None)
    phase_stored = _check_phase(phase) if phase is not None else None
    seq = phase_stored["seq"] if phase_stored is not None else None
    from_kind_stated = _check_kind_flag(from_kind, "from_kind")
    to_kind_stated = _check_kind_flag(to_kind, "to_kind")
    participation_stored = _check_participation(participation)
    props = _check_props(rel, dict(props or {}))
    link = {"rel": rel_id, "id": target_id,
            **({"about": about_ref} if about_ref is not None else {}),
            **({"phase": phase_stored} if phase_stored is not None else {}),
            **({"from_kind": True} if from_kind_stated else {}),
            **({"to_kind": True} if to_kind_stated else {}),
            **({"participation": participation_stored}
               if participation_stored is not None else {}), **props}
    about_words = f" about {about_ref}" if about_ref is not None else ""
    phase_words = f" (phase {seq})" if seq is not None else ""
    if link in doc["links"]:
        return doc
    if _link_matching(doc["links"], rel_id, target_id, about_ref, seq) is not None:
        raise ValueError(f"{subject_id} already links {rel_id} to {target_id}{about_words}"
                         f"{phase_words} (with different values)")
    if is_symmetric(rel):
        back = _link_matching(other["links"], rel_id, subject_id, about_ref, seq)
        if back is not None:
            # The stored copy states its ends from its own holder's
            # side: its from end is this link's target and its to end
            # is this subject, so the kind flags compare swapped;
            # participation is the link's own and compares as stated.
            if (_props_of(back) == props
                    and (back.get("from_kind") is True) == to_kind_stated
                    and (back.get("to_kind") is True) == from_kind_stated
                    and _participation_of(back) == participation_stored):
                return doc  # the pair is already linked; the one stored copy is the link
            raise ValueError(f"{subject_id} already links {rel_id} to {target_id}{about_words}"
                             f"{phase_words} (with different values)")
    if seq is not None:
        # One sequence per pair (design §3.3): a phased link at a seq the
        # pair already holds — under any relation, stored on either
        # record — would put two states at one place in the pair's story.
        held = next((l for l in doc["links"]
                     if l.get("id") == target_id and _phase_seq(l) == seq), None)
        if held is None:
            held = next((l for l in other["links"]
                         if l.get("id") == subject_id and _phase_seq(l) == seq), None)
        if held is not None:
            raise ValueError(f"{subject_id} and {target_id} already have a phase {seq} "
                             f"({held['rel']}); phases of a pair share one sequence")
    if rel is not None and rel.get("max") is not None:
        if is_symmetric(rel):
            have = len(_symmetric_partners(store, subject_id, rel_id))
        else:
            have = len([l for l in doc["links"] if l.get("rel") == rel_id])
        if have >= int(rel["max"]):
            raise ValueError(f"{subject_id} already has {rel['max']} {rel_id} link(s)")
    doc["links"].append(link)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def _pick_link(own: list, back: list, about: str | None, seq: int | None,
               subject_id: str, rel_id: str, target_id: str,
               verb: str) -> tuple[dict | None, dict | None]:
    """The (own, back) stored copies a remove or update names, by their
    qualifiers: the `about` and the phase seq given narrow the copies;
    whichever is left unstated must leave exactly one link standing.

    When the pair's copies differ in a qualifier the write did not name
    — links about more than one subject, or phases at more than one
    seq — the write cannot tell which link is meant and refuses in
    plain words, asking for the qualifier that names it."""
    def named_by(link: dict) -> bool:
        if about is not None and link.get("about") != about:
            return False
        if seq is not None and _phase_seq(link) != seq:
            return False
        return True

    own = [l for l in own if named_by(l)]
    back = [l for l in back if named_by(l)]
    identities = {(l.get("about"), _phase_seq(l)) for l in own + back}
    if len(identities) > 1:
        if about is None and len({a for a, _ in identities}) > 1:
            named = ", ".join(sorted(a for a, _ in identities if a is not None))
            raise ValueError(f"{subject_id} links {rel_id} to {target_id} about more than one "
                             f"subject ({named}) — say which link to {verb}, with about")
        places = ", ".join("standing" if s is None else str(s)
                           for s in sorted((s for _, s in identities),
                                           key=lambda s: (s is not None, s or 0)))
        raise ValueError(f"{subject_id} links {rel_id} to {target_id} at more than one "
                         f"place in its phases ({places}) — say which link to {verb}, "
                         f"with phase")
    return (own[0] if own else None, back[0] if back else None)


def remove_link(store: Store, type_id: str, subject_id: str, rel_id: str,
                target: str, by: str | None = None, about: str | None = None,
                phase: int | None = None) -> dict:
    """Remove the link between two subjects, from whichever side it is named.

    The link is stored once, so removing it clears both sides' reading of
    it. A record pair that still holds a mirrored copy (written before the
    data layer, or by adding a symmetric relation from both sides before
    the second add became the same link) loses the copy too, so the pair
    ends unlinked, not half-linked — unless both copies carry values, which
    makes them two links, not a copy: then only this side's link is removed.
    Refuses in plain words when the pair holds no such link.

    `about` names which link, when the pair carries several under this
    relation about different subjects (#839); without one, that state
    refuses and asks for it, the way `remove_pair_record` asks for the
    claim. Removing one about-qualified link leaves the pair's others.
    `phase` — a phase's seq — names which link the same way, when the
    pair's links under this relation stand at more than one place in
    its phases (#840); removing one phase leaves the pair's others,
    and the sequence keeps its remaining seqs (nothing is renumbered).
    """
    rel_id, target_type, target_id, doc, other = _link_pair(
        store, type_id, subject_id, rel_id, target, "unlink")
    own_matches = [l for l in doc["links"] if l.get("rel") == rel_id and l.get("id") == target_id]
    back_matches = ([l for l in other["links"]
                     if l.get("rel") == rel_id and l.get("id") == subject_id]
                    if target_id != subject_id else [])
    own, back = _pick_link(own_matches, back_matches, about, phase,
                           subject_id, rel_id, target_id, "remove")
    if own is None and back is None:
        about_words = f" about {about}" if about is not None else ""
        phase_words = f" (phase {phase})" if phase is not None else ""
        raise ValueError(f"{subject_id} does not link {rel_id} to {target_id}"
                         f"{about_words}{phase_words}")
    both_propped = (own is not None and back is not None
                    and _carries_values(own) and _carries_values(back))
    if own is not None:
        doc["links"] = [l for l in doc["links"] if l is not own]
        _sign(doc, by)
        store.save(doc, propagate=False)
    if back is not None and not both_propped:
        other["links"] = [l for l in other["links"] if l is not back]
        _sign(other, by)
        store.save(other, propagate=False)
    return doc


def update_link(store: Store, type_id: str, subject_id: str, rel_id: str,
                target: str, props: dict | None = None, by: str | None = None,
                about: str | None = None, phase: int | None = None) -> dict:
    """Replace the values a stored link carries, in place.

    `props` is the link's whole new set of values, stated the way
    `add_link` states them and checked by the same `_check_props`, so an
    undeclared prop, a wrong-shaped value or a missing required prop
    refuses in the write path's own words — and refuses before anything
    is written, so a correction that does not fit leaves the link as it
    was. (Removing the link and adding it again cannot promise that: a
    refused re-add would leave the pair unlinked.) The link keeps its
    place in the record's links list, and keeps its qualifiers: `about`
    and `phase` are the link's identity, not its values, so an update
    states them to say *which* link is meant — never to change them.
    (Changing what a link is about, or which phase it is, is removing
    it and adding the new one.) The kind flags and `participation`
    (#841) are likewise part of what the link states, not values an
    update restates: an update preserves them as it finds them, and
    changing them is the same remove-and-add.

    The link is stored once, so the copy this names is the one on this
    subject's record. A symmetric relation's link may instead be stored
    on the other record (it was added from that side): that copy is the
    link, and is the one updated. A record pair still holding a mirrored
    copy of this link — both copies carrying the same values — has both
    copies updated, so the pair stays the one link; two copies carrying
    different values are two links, and only this side's is updated, the
    same line `remove_link` draws. Refuses in plain words when the pair
    holds no such link, and when the pair holds several the write cannot
    tell apart — about different subjects, or at different phases — and
    no qualifier names the one meant.
    """
    rel_id, target_type, target_id, doc, other = _link_pair(
        store, type_id, subject_id, rel_id, target, "update")
    rel = _link_relation(store, rel_id, type_id, target_type)
    if props is not None and not isinstance(props, dict):
        raise ValueError("link props must be an object")
    _refuse_qualifier_props(props or {})
    props = _check_props(rel, dict(props or {}))
    own_matches = [l for l in doc["links"] if l.get("rel") == rel_id and l.get("id") == target_id]
    back_matches = ([l for l in other["links"]
                     if l.get("rel") == rel_id and l.get("id") == subject_id]
                    if target_id != subject_id else [])
    own, back = _pick_link(own_matches, back_matches, about, phase,
                           subject_id, rel_id, target_id, "update")
    holders: list[tuple[dict, dict]] = []
    if own is not None:
        holders.append((doc, own))
        if back is not None and _props_of(back) == _props_of(own):
            holders.append((other, back))  # a mirrored copy of this same link
    elif back is not None and is_symmetric(rel):
        holders.append((other, back))  # the one link, stored from the other side
    if not holders:
        about_words = f" about {about}" if about is not None else ""
        phase_words = f" (phase {phase})" if phase is not None else ""
        raise ValueError(f"{subject_id} does not link {rel_id} to {target_id}"
                         f"{about_words}{phase_words}")
    for holder, link in holders:
        fresh = {"rel": rel_id, "id": link["id"],
                 **{key: link[key] for key in LINK_QUALIFIERS if key in link}, **props}
        holder["links"] = [fresh if l is link else l for l in holder["links"]]
        _sign(holder, by)
        store.save(holder, propagate=False)
    return doc


# ---- pair records ---------------------------------------------------------------
# A pair record records that a pair of subjects was checked and what the check
# found, under one of the closed claim words (PAIR_CLAIMS). It is not a link
# with a flag: it lives in the record's own `pair_records` list, no link read
# ever returns one, and there is no inference over records — no transitivity,
# no auto-expiry, no "undecided" claim word to park a modelling question in.

def _pair_target(record: dict) -> tuple[str, str] | None:
    """A pair record's `with` as (type, id), or None when it is not one."""
    ref = record.get("with") if isinstance(record, dict) else None
    if not isinstance(ref, str):
        return None
    target_type, _, target_id = ref.partition("/")
    if not target_type or not target_id or "/" in target_id:
        return None
    return target_type, target_id


def _pair_identity(record: dict) -> tuple:
    """What makes two pair records the same check: the pair, the claim, and
    the relation the claim is about. The record's words (scope, note,
    source) are its values, the way a link's props are the link's values."""
    return (record.get("with"), record.get("claim"), record.get("about_rel"))


def _check_claim(claim: object) -> str:
    """A pair record's claim word, refusing in plain words outside the four."""
    if not isinstance(claim, str) or claim.strip() not in PAIR_CLAIMS:
        raise ValueError(f"a pair record's claim must be one of {', '.join(PAIR_CLAIMS)}")
    return claim.strip()


def add_pair_record(store: Store, type_id: str, subject_id: str, record: dict,
                    by: str | None = None) -> dict:
    """Record a checked pair on a subject's record, in its `pair_records` list.

    `record` is `{"with": "type/id", "claim": <one of PAIR_CLAIMS>,
    "about_rel"?: <relation id>, "scope"?: text, "note"?: text,
    "source"?: text}`. The write path is deliberately stricter than
    `add_link`'s — a pair record has no untyped reading to fall back to, so
    a loose record would be worse than none: the `with` subject must exist
    and not be the subject itself, the claim must be one of the four words
    (the refusal names them), and an `about_rel` must name a relation the
    game declares. Recording the same check twice changes nothing;
    recording the same pair, claim and relation with different words is
    refused, the way `add_link` refuses a link restated with different
    values — correct the record by removing it and adding it again.
    """
    if not isinstance(record, dict):
        raise ValueError("a pair record must be an object")
    for key in record:
        if key not in PAIR_RECORD_FIELDS:
            raise ValueError(f"a pair record has no field {key!r}; its fields are "
                             f"{', '.join(PAIR_RECORD_FIELDS)}")
    target_type, target_id = _split_ref(record.get("with"),
                                        "which subject the pair was checked against")
    if target_type not in store.game.types:
        raise ValueError(f"unknown type {target_type!r}")
    doc = get(store, type_id, subject_id)
    other = store.load(target_id)
    if other["type"] != target_type:
        raise ValueError(f"{target_id} is a {other['type']}, not a {target_type}")
    if target_id == subject_id and target_type == type_id:
        raise ValueError("a pair record names two different subjects")
    claim = _check_claim(record.get("claim"))
    about_rel = record.get("about_rel")
    if about_rel is not None:
        if not isinstance(about_rel, str) or not about_rel.strip():
            raise ValueError("a pair record's about_rel must name a relation")
        about_rel = about_rel.strip()
        relations = load_relations(store.game)
        if relation_for(relations, about_rel) is None:
            raise ValueError(f"relation {about_rel!r} is not declared in relations.yaml — "
                             f"a pair record can only be about a relation the game declares")
    stored: dict = {"with": f"{target_type}/{target_id}", "claim": claim}
    if about_rel is not None:
        stored["about_rel"] = about_rel
    for field in ("scope", "note", "source"):
        value = record.get(field)
        if value is None:
            continue
        if not isinstance(value, str):
            raise ValueError(f"a pair record's {field} must be words")
        if value.strip():
            stored[field] = value
    records = doc.setdefault("pair_records", [])
    for existing in records:
        if _pair_identity(existing) == _pair_identity(stored):
            if existing == stored:
                return doc  # the same check, recorded again: nothing changes
            raise ValueError(f"{subject_id} already holds a {claim} record about "
                             f"{stored['with']} (with different words)")
    records.append(stored)
    _sign(doc, by)
    return store.save(doc, propagate=False)


def remove_pair_record(store: Store, type_id: str, subject_id: str, target: str,
                       claim: str | None = None, about_rel: str | None = None,
                       by: str | None = None) -> dict:
    """Remove a pair record between two subjects, from whichever side it is named.

    The record is stored once, on one subject's record; naming the pair from
    the other side removes that same record. `claim` and `about_rel` narrow
    which record goes when a pair holds several; without them, a pair
    holding more than one record is refused in plain words naming the
    claims present, so a removal never guesses which check is retracted.
    Refuses in plain words when the pair holds no matching record.
    """
    target_type, target_id = _split_ref(target, "which subject the pair was checked against")
    if target_type not in store.game.types:
        raise ValueError(f"unknown type {target_type!r}")
    if claim is not None:
        claim = _check_claim(claim)
    if about_rel is not None:
        about_rel = about_rel.strip() if isinstance(about_rel, str) else about_rel
    doc = get(store, type_id, subject_id)
    other = store.load(target_id)
    if other["type"] != target_type:
        raise ValueError(f"{target_id} is a {other['type']}, not a {target_type}")
    holders = [(doc, f"{target_type}/{target_id}")]
    if target_id != subject_id:
        holders.append((other, f"{type_id}/{subject_id}"))
    matches: list[tuple[dict, dict]] = []
    for holder, with_ref in holders:
        for existing in holder.get("pair_records") or []:
            if existing.get("with") != with_ref:
                continue
            if claim is not None and existing.get("claim") != claim:
                continue
            if about_rel is not None and existing.get("about_rel") != about_rel:
                continue
            matches.append((holder, existing))
    named = f"{claim} " if claim else ""
    if not matches:
        raise ValueError(f"{subject_id} holds no {named}pair record about {target}")
    if len(matches) > 1:
        claims = ", ".join(sorted({m.get("claim") or "?" for _, m in matches}))
        raise ValueError(f"{subject_id} holds {len(matches)} pair records about {target} "
                         f"(claims: {claims}) — say which claim to remove")
    holder, existing = matches[0]
    holder["pair_records"] = [r for r in holder["pair_records"] if r is not existing]
    _sign(holder, by)
    store.save(holder, propagate=False)
    return doc


def remove_subject(store: Store, type_id: str, subject_id: str,
                   by: str | None = None) -> dict:
    """Remove a subject from the game, with the ruled behaviour (issue #1954).

    The removal is never refused because other records name the subject.
    The links pointing at it come off the records that hold them, and so
    do the pair records naming it; a link that was *about* it keeps its
    ends and loses only its about, since the qualifier sweep would
    otherwise name a missing subject on a link that still stands. Every
    former neighbour is flagged "Might need a look" — the records edited
    here, and the subjects the removed record itself linked to or
    pair-checked, whose graph loses an end while their own record does
    not change — with a soft flag naming the removal, because the shape
    of their world changed under them.

    Two things are deliberately left standing. A copy's `template_of`
    naming the removed subject is provenance — a statement about where
    the copy came from — so it stays, and the referential sweep names it
    in `dd check` until a person decides what the copy is now. And the
    subject's folder — its art, its pool — is not the record and is
    never deleted here; the report names it and how many files it holds,
    for a person to keep or clear.

    A reference is taken when it names this subject as written: a link
    by its target id (ids are the store's own), a pair record or an
    about by its type/id. A record naming the id under another type
    names another (missing) subject, and the sweeps name that — it is
    not this removal's to rewrite.

    The report names the subject as it stood, every reference taken,
    every about cleared, and every neighbour flagged.
    """
    doc = get(store, type_id, subject_id)
    docs = _load_docs(store)
    removed_ref = f"{type_id}/{subject_id}"
    reason = f"linked {subject_id} was removed"
    links_removed: list[dict] = []
    pairs_removed: list[dict] = []
    about_cleared: list[dict] = []
    flagged: list[str] = []

    for other_id, other in docs.items():
        if other_id == subject_id:
            continue
        changed = False
        kept_links = []
        for link in other.get("links") or []:
            if not isinstance(link, dict):
                kept_links.append(link)
                continue
            if link.get("id") == subject_id:
                links_removed.append({"from": f"{other['type']}/{other_id}",
                                      "rel": link.get("rel"), "to": removed_ref})
                changed = True
                continue
            if _about_pair(link.get("about")) == (type_id, subject_id):
                link = {k: v for k, v in link.items() if k != "about"}
                about_cleared.append({"from": f"{other['type']}/{other_id}",
                                      "rel": link.get("rel"),
                                      "to": link.get("id")})
                changed = True
            kept_links.append(link)
        if kept_links != (other.get("links") or []):
            other["links"] = kept_links
        kept_records = []
        for record in other.get("pair_records") or []:
            if _pair_target(record) == (type_id, subject_id):
                pairs_removed.append({"from": f"{other['type']}/{other_id}",
                                      "with": removed_ref,
                                      "claim": record.get("claim")})
                changed = True
                continue
            kept_records.append(record)
        if kept_records != (other.get("pair_records") or []):
            other["pair_records"] = kept_records
        if changed:
            _sign(other, by)
            store._soft(other, reason, subject_id, by=by)
            store.save(other, propagate=False)
            flagged.append(other_id)

    # The removed record's own ends: the subjects it linked to and
    # pair-checked lose an inbound end; their records do not change, so
    # the flag is the whole of their part in the removal.
    neighbours: set[str] = set()
    for link in doc.get("links") or []:
        if isinstance(link, dict) and isinstance(link.get("id"), str):
            neighbours.add(link["id"])
    for record in doc.get("pair_records") or []:
        target = _pair_target(record)
        if target is not None:
            neighbours.add(target[1])
    for nid in sorted(neighbours):
        if nid == subject_id or nid in flagged:
            continue
        other = docs.get(nid)
        if other is None:
            continue
        store._soft(other, reason, subject_id, by=by)
        store.save(other, propagate=False)
        flagged.append(nid)

    store.remove(subject_id, by=by)
    folder = store.lay.subjects / type_id / subject_id
    folder_files = 0
    if folder.is_dir():
        folder_files = sum(1 for p in folder.rglob("*") if p.is_file())
    return {
        "subject": row(doc),
        "links_removed": links_removed,
        "pair_records_removed": pairs_removed,
        "about_cleared": about_cleared,
        "flagged": flagged,
        "folder": f"subjects/{type_id}/{subject_id}",
        "folder_files": folder_files,
    }


def graph(store: Store, type_id: str, subject_id: str) -> dict:
    """A subject and its neighbours: its own links out, and links in from others.

    Links in are shown under the inverse relation when the game declares one
    (a `drops` link in reads as `dropped_by`); otherwise under the same name.

    A relation that names itself in both directions (a declared symmetric
    relation, or any link in a game that declares none) states the one link
    from both sides: when this record already holds it pointing out, a copy
    stored on the other record — a mirrored copy left from before the data
    layer — is not a second neighbour, and is not shown twice. Two links
    that both carry values are two links, not a copy, and both are shown.

    The subject's pair records ride under their own `pair_records` key —
    this subject's records pointing out, and records other subjects hold
    about this one pointing in, each stated the way `find_pair_records`
    states it, plus its direction. They are never neighbours: a checked
    pair is not a link, and nothing here counts one as one.

    A neighbour whose link is about a third subject (#839) carries that
    subject under its `about` key ({id, type, name} or None) — a field of
    the link, never a neighbour of its own. Links *about this* subject —
    where it is the subject matter, not an end — ride under their own
    `subject_of` key, stated the way `find_links` states them: the real
    pair's link, which this subject is not part of. Being talked about
    is not being linked, and no reading here merges the two.

    A neighbour whose link is a phase of the pair's sequence (#840)
    carries the phase under its `phase` key ({"seq": ..., "scope": ...}
    or None): each phase is its own neighbour row, the way each phase
    is its own link — which phase is the pair's present one is
    `find_links(phase="current")`'s answer, and the studio's grouped
    row, not this read's to collapse.

    A neighbour whose link carries a kind-level end (#841) states it
    on the row: `from_kind` / `to_kind` say which end of the stored
    link names a kind rather than the individual, and `participation`
    carries the share the link claims in its whole ("partial", or
    None). The fields are the link's own, stated in its stored frame
    beside the row's `direction` — the qualifier is part of the claim,
    so no reading of the row may drop it and mistake a kind-level or
    partial claim for a plain individual one.
    """
    doc = get(store, type_id, subject_id)
    relations = load_relations(store.game)
    by_id = {r["id"]: r for r in store.list_subjects()}
    neighbours: list[dict] = []
    seen: set[tuple] = set()

    def add(rel: str, other_id: str, direction: str, link: dict) -> None:
        about_ref = _about_pair(link.get("about"))
        key = (rel, other_id, direction, link.get("about"), _phase_seq(link))
        if key in seen:
            return
        seen.add(key)
        entry = by_id.get(other_id) or {}
        about_entry = by_id.get(about_ref[1]) if about_ref is not None else None
        neighbours.append({"rel": rel, "id": other_id, "type": entry.get("type"),
                           "name": entry.get("name"), "direction": direction,
                           "props": _props_of(link),
                           "phase": link.get("phase") if _phase_seq(link) is not None else None,
                           "from_kind": link.get("from_kind") is True,
                           "to_kind": link.get("to_kind") is True,
                           "participation": _participation_of(link),
                           "about": {"id": about_ref[1],
                                     "type": (about_entry or {}).get("type") or about_ref[0],
                                     "name": (about_entry or {}).get("name")}
                                    if about_ref is not None else None})

    pair_records: list[dict] = []

    def add_pair(holder: dict, record: dict, direction: str, target: dict | None) -> None:
        target_ref = _pair_target(record)
        if target_ref is None:
            return  # a `with` that is not a subject reference is the sweep's to name
        stated = _pair_row(holder, record, target, target_ref)
        stated["direction"] = direction
        pair_records.append(stated)

    for link in doc["links"]:
        add(link["rel"], link["id"], "out", link)
    for record in doc.get("pair_records") or []:
        target_ref = _pair_target(record)
        target = None
        if target_ref is not None:
            try:
                target = store.load(target_ref[1])
            except ValueError:
                target = None
        add_pair(doc, record, "out", target)
    for entry in store.list_subjects():
        if entry["id"] == subject_id:
            continue
        other = store.load(entry["id"])
        for link in other["links"]:
            if link.get("id") == subject_id:
                shown = inverse_of(relations, link["rel"])
                if shown == link["rel"]:
                    mine = _link_matching(doc["links"], link["rel"], entry["id"],
                                          link.get("about"), _phase_seq(link))
                    if mine is not None and not (_carries_values(mine) and _carries_values(link)):
                        continue  # the same link, already shown pointing out
                add(shown, entry["id"], "in", link)
        for record in other.get("pair_records") or []:
            if _pair_target(record) == (type_id, subject_id):
                add_pair(other, record, "in", doc)
    neighbours.sort(key=lambda n: (n["direction"], n["rel"], n["id"],
                                   (n["about"] or {}).get("id") or "",
                                   (n["phase"] or {}).get("seq") or 0))
    pair_records.sort(key=lambda r: (r["direction"], r["with"]["id"], r["claim"] or ""))
    subject_of = find_links(store, about_ref=f"{type_id}/{subject_id}")
    return {"subject": row(doc), "neighbours": neighbours, "pair_records": pair_records,
            "subject_of": subject_of}


def _split_ref(ref: str, what: str) -> tuple[str, str]:
    """A `type/id` subject reference as (type, id), refusing in plain words."""
    type_id, _, subject_id = (ref or "").partition("/")
    if not type_id or not subject_id:
        raise ValueError(f"say {what}, as type/id (for example hero/hero)")
    return type_id, subject_id


def _load_docs(store: Store) -> dict[str, dict]:
    """Every subject's record by id, skipping the ones that do not load:
    the whole-store reading the link and fit sweeps share."""
    docs: dict[str, dict] = {}
    for entry in store.list_subjects():
        try:
            docs[entry["id"]] = store.load(entry["id"])
        except ValueError:
            continue
    return docs


def find_links(store: Store, rel: str | None = None, prop: str | None = None,
               value: object = None, from_ref: str | None = None,
               to_ref: str | None = None, from_type: str | None = None,
               to_type: str | None = None, about_ref: str | None = None,
               phase: object = None, endpoint_kind: str | None = None,
               participation: str | None = None) -> list[dict]:
    """Every stored link in the game matching all the filters given.

    The whole-game link query `graph` cannot answer (it reads one subject
    at a time): "every `protects` link whose stance includes `lethal`" is
    `find_links(store, rel="protects", prop="stance", value="lethal")`.
    The filters compose — the relation, the from/to subject (`from_ref` /
    `to_ref`, as `type/id`) or the from/to type, one prop condition, and
    `about_ref`: the subject a link is *about* (#839), as `type/id`.
    `prop` alone asks that the link carry the prop; with `value`, the
    prop must equal it, or hold it when the stored value is a list (a
    `many` prop like `stance`). A value with no prop names nothing to
    test it against and is refused in plain words, as are an unknown
    from/to type and a malformed subject reference.

    The `about_ref` filter is a *mention* query, not a connection: it
    returns the links whose subject matter is that subject — a report
    about someone surfaces from a query naming neither its holder nor
    its recipient — and it never returns a link merely for pointing at
    the subject. Aboutness is not a prop, so no prop condition tests it.

    The `phase` filter (#840) reads a pair's sequence. Unstated (or
    `"any"`), every link answers, phased and standing — the behaviour
    this function has always had. `"phased"` answers only phased links;
    a seq (a positive integer) answers only that phase's links.
    `"current"` answers what holds *now*: for each pair that has phased
    links, only the pair's highest-seq phased link — judged against the
    pair's whole stored sequence, so a superseded phase does not answer
    even when a relation filter names its relation and not the current
    phase's — and standing links always, since a standing link asserts
    without a time bound. Phase is not a prop either, so no prop
    condition tests it; anything else stated as `phase` refuses in
    plain words.

    The `endpoint_kind` and `participation` filters (#841) read a
    link's kind-level ends and its share in its claim.
    `endpoint_kind="from"` answers links whose from end names a kind,
    `"to"` those whose target end does, and `"any"` either; anything
    else refuses in plain words. `participation="partial"` answers
    links carrying that qualifier — the one value it takes, so any
    other stated value refuses, naming it. Neither is a prop, so no
    prop condition tests them.

    Each result names the from-subject, the relation, the target, what
    the link is about when it is about a subject (else None), the
    link's phase when it is phased (else None), whether each end
    names a kind (`from_kind` / `to_kind`), the link's participation
    ("partial", else None), and the link's whole props:
    `{"from": row, "rel": rel_id, "to": row, "about": row |
    None, "phase": {...} | None, "from_kind": bool, "to_kind": bool,
    "participation": "partial" | None, "props": {...}}` — a caller who
    never filters on the qualifiers still cannot mistake the claim,
    because the rows carry them whenever a link does. A row is the
    public summary `row()` gives (a target whose record is gone reads
    with no type or name; an about-subject gone reads with the type its
    reference names and no name — the sweep names the absence). A link
    is stored once, on its from record, so it is returned once, in its
    stored direction — a symmetric relation's one link likewise; `graph`
    is the per-subject read that states it from both sides. Results are
    sorted by from-subject and target, with a pair's phases in seq
    order among its links, so every surface (this layer, `dd data
    links`, the MCP `links` tool) answers identically on the same store.
    """
    if value is not None and prop is None:
        raise ValueError("a value needs its prop: say which prop it tests, for example prop='stance'")
    for type_id in (from_type, to_type):
        if type_id is not None and type_id not in store.game.types:
            raise ValueError(f"unknown type {type_id!r}")
    from_pair = _split_ref(from_ref, "which subject the link starts from") if from_ref else None
    to_pair = _split_ref(to_ref, "which subject the link points at") if to_ref else None
    about_pair = _split_ref(about_ref, "which subject the link is about") if about_ref else None
    phase_mode: str | None = None
    phase_seq: int | None = None
    if phase is not None:
        if phase == "any":
            pass
        elif phase in ("phased", "current"):
            phase_mode = phase
        elif isinstance(phase, int) and not isinstance(phase, bool) and phase >= 1:
            phase_mode, phase_seq = "seq", phase
        else:
            raise ValueError("phase must be 'any', 'phased', 'current' or a phase number")
    if endpoint_kind is not None and endpoint_kind not in ("from", "to", "any"):
        raise ValueError("endpoint_kind must be 'from', 'to' or 'any' — which end of the "
                         "link names a kind")
    if participation is not None and participation not in PARTICIPATION_VALUES:
        raise ValueError("participation must be 'partial' — the one value it takes — "
                         "or unstated")
    docs = _load_docs(store)
    # Each pair's present phase, from the whole stored sequence (both
    # stored directions — a pair's phases live on whichever record
    # holds them): the "current" reading is judged against this, never
    # against the rows the other filters happen to keep.
    pair_latest: dict[tuple[str, str], int] = {}
    for holder_id, holder in docs.items():
        for link in holder["links"]:
            seq = _phase_seq(link)
            if seq is None:
                continue
            key = (min(holder_id, link["id"]), max(holder_id, link["id"]))
            pair_latest[key] = max(pair_latest.get(key, 0), seq)
    out: list[dict] = []
    for entry in store.list_subjects():
        doc = docs.get(entry["id"])
        if doc is None:
            continue
        if from_type is not None and doc["type"] != from_type:
            continue
        if from_pair is not None and (doc["type"], doc["id"]) != from_pair:
            continue
        for link in doc["links"]:
            if rel is not None and link.get("rel") != rel:
                continue
            target_id = link.get("id")
            target = docs.get(target_id)
            if to_type is not None and (target or {}).get("type") != to_type:
                continue
            if to_pair is not None and ((target or {}).get("type"), target_id) != to_pair:
                continue
            link_about = _about_pair(link.get("about"))
            if about_pair is not None and link_about != about_pair:
                continue
            seq = _phase_seq(link)
            if phase_mode == "phased" and seq is None:
                continue
            if phase_mode == "seq" and seq != phase_seq:
                continue
            if phase_mode == "current" and seq is not None:
                key = (min(doc["id"], target_id), max(doc["id"], target_id))
                if pair_latest.get(key) != seq:
                    continue
            from_kind = link.get("from_kind") is True
            to_kind = link.get("to_kind") is True
            if endpoint_kind == "from" and not from_kind:
                continue
            if endpoint_kind == "to" and not to_kind:
                continue
            if endpoint_kind == "any" and not (from_kind or to_kind):
                continue
            link_participation = _participation_of(link)
            if participation is not None and link_participation != participation:
                continue
            props = _props_of(link)
            if prop is not None:
                if prop not in props:
                    continue
                if value is not None:
                    held = props[prop]
                    if isinstance(held, list):
                        if value not in held:
                            continue
                    elif held != value:
                        continue
            about_doc = docs.get(link_about[1]) if link_about is not None else None
            if about_doc is not None and about_doc["type"] != link_about[0]:
                about_doc = None
            out.append({"from": row(doc), "rel": link.get("rel"),
                        "to": row(target) if target is not None else
                              {"id": target_id, "type": None, "name": None, "tags": []},
                        "about": row(about_doc) if about_doc is not None else
                                 ({"id": link_about[1], "type": link_about[0],
                                   "name": None, "tags": []} if link_about is not None else None),
                        "phase": link.get("phase") if seq is not None else None,
                        "from_kind": from_kind, "to_kind": to_kind,
                        "participation": link_participation,
                        "props": props})
    out.sort(key=lambda r: (r["from"]["type"], r["from"]["id"], r["to"]["id"],
                            (r["phase"] or {}).get("seq") or 0, r["rel"],
                            (r["about"] or {}).get("id") or ""))
    return out


def _pair_row(holder: dict, record: dict, target: dict | None,
              target_ref: tuple[str, str]) -> dict:
    """One pair record as every read surface states it: the holder (`from`),
    the other subject (`with`), and the record's fields, with fields the
    record does not carry reading as None. A target whose record is gone
    reads with the type its reference names and no name — the sweep, not
    the read, is where that absence is named."""
    return {"from": row(holder),
            "with": row(target) if target is not None else
                    {"id": target_ref[1], "type": target_ref[0], "name": None, "tags": []},
            "claim": record.get("claim"), "about_rel": record.get("about_rel"),
            "scope": record.get("scope"), "note": record.get("note"),
            "source": record.get("source")}


def find_pair_records(store: Store, claim: str | None = None, about_rel: str | None = None,
                      from_ref: str | None = None, with_ref: str | None = None,
                      pair: str | None = None) -> list[dict]:
    """Every stored pair record in the game matching all the filters given.

    The pair records' own whole-game read — the question `find_links`
    must never answer, since a checked pair is not a link. The filters
    compose: the claim word, the relation a record is about, the holder
    (`from_ref`) or the other subject (`with_ref`), each as `type/id`,
    and `pair` — the two subjects as `type/id,type/id` — which answers
    "everything checked about this pair", records stored on either
    subject's record alike. A malformed subject reference is refused in
    plain words. Each result is stated the way `_pair_row` states it:
    `{"from": row, "with": row, "claim": ..., "about_rel": ...,
    "scope": ..., "note": ..., "source": ...}`. A record is stored once,
    on its holder's record, so it is returned once, in its stored
    direction; a record whose `with` is not a subject reference cannot
    be attributed to a pair and is skipped here — the `dd check` sweep
    names it. Results are sorted, so every surface (this layer,
    `dd data pairs`, the MCP `pairs` tool) answers identically on the
    same store.
    """
    from_pair = _split_ref(from_ref, "which subject holds the record") if from_ref else None
    with_pair = _split_ref(with_ref, "which subject the record is about") if with_ref else None
    pair_set: frozenset | None = None
    if pair is not None:
        parts = pair.split(",") if isinstance(pair, str) else []
        if len(parts) != 2:
            raise ValueError("say the pair as two subjects, type/id,type/id "
                             "(for example character/stepper,character/hauler)")
        pair_set = frozenset((_split_ref(parts[0].strip(), "the pair's first subject"),
                              _split_ref(parts[1].strip(), "the pair's second subject")))
    docs = _load_docs(store)
    out: list[dict] = []
    for entry in store.list_subjects():
        doc = docs.get(entry["id"])
        if doc is None:
            continue
        if from_pair is not None and (doc["type"], doc["id"]) != from_pair:
            continue
        for record in doc.get("pair_records") or []:
            target_ref = _pair_target(record)
            if target_ref is None:
                continue
            if claim is not None and record.get("claim") != claim:
                continue
            if about_rel is not None and record.get("about_rel") != about_rel:
                continue
            if with_pair is not None and target_ref != with_pair:
                continue
            if pair_set is not None and frozenset(((doc["type"], doc["id"]), target_ref)) != pair_set:
                continue
            target = docs.get(target_ref[1])
            if target is not None and target["type"] != target_ref[0]:
                target = None
            out.append(_pair_row(doc, record, target, target_ref))
    out.sort(key=lambda r: (r["from"]["type"], r["from"]["id"], r["with"]["type"] or "",
                            r["with"]["id"], r["claim"] or "", r["about_rel"] or ""))
    return out


def _lore_name(filename: str, text: str, name: str | None) -> str:
    """The name for an upload: given, else the file's first heading, else the file name."""
    if name and name.strip():
        return name.strip()
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# "):
            title = line[2:].strip()
            if title:
                return title
    stem = Path(filename).stem
    return stem.replace("-", " ").replace("_", " ").strip() or "Lore"


def upload_lore(store: Store, filename: str, text: str, name: str | None = None,
                by: str | None = None) -> dict:
    """An uploaded markdown file becomes a `lore` subject, through the same layer as every
    other write. The file's text is the lore facet; the original file is kept next to the
    record (`subjects/lore/<id>.md`). Plain markdown only: any other file, an empty file, or
    one over the size limit is refused in plain words and nothing is written. A leading
    byte-order mark is dropped before the name is read and before anything is stored.
    The text is never fetched or run, so image links and markup in it stay inert text."""
    if not filename or not isinstance(filename, str):
        raise ValueError("say which file this is")
    if "/" in filename or "\\" in filename:
        raise ValueError("say the file name, not a path")
    if Path(filename).suffix.lower() not in LORE_EXTS:
        raise ValueError("upload a markdown file (.md)")
    # Only a leading U+FEFF is a byte-order mark; one later in the text stays (issue #1895).
    if isinstance(text, str):
        text = text.removeprefix("\ufeff")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("the file is empty")
    if len(text.encode("utf-8")) > MAX_LORE_BYTES:
        raise ValueError("the file is over 1 MB")
    if "lore" not in store.game.types:
        raise ValueError("this game has no lore type")
    doc = store.create("lore", _lore_name(filename, text, name))
    set_field(store, "lore", doc["id"], "lore.lore", text, by=by)
    # The source file stays a file in both storage backends (only records
    # move); a SQLite store may not have created the subjects folder yet.
    source = store.lay.subjects / "lore" / f"{doc['id']}.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(text, encoding="utf-8")
    return store.load(doc["id"])


def tag_pool(store: Store, type_id: str, subject_id: str, exclude=None) -> dict:
    """The tags a prompt can reference for one subject: its own tags, then the tags of
    everything it links to (in either direction), each named once with the subject it came
    from and the relation it came through (`rel`, None for the subject's own tags — the
    name a recipe's `{tags: <relation>}` form matches, as `graph` names the link).
    Hand-written tags only; how tags are picked is decided (question 42).

    With `exclude` — stream names, as in `get` — the pool is built from the
    projected record: the subject's own tags are whatever survives the
    projection, and when a left-out stream's homes for this type hold the
    links, no neighbour tags arrive at all — the entries that came through
    links are that stream's contribution, so leaving the stream out takes
    them with it. The subject's own tags stay unless a stream homes them."""
    doc = get(store, type_id, subject_id, exclude=exclude)
    out: list[dict] = []
    seen: set[str] = set()

    def add(tag: str, source: str, source_name: str, rel: str | None) -> None:
        if isinstance(tag, str) and tag.strip() and tag not in seen:
            seen.add(tag)
            out.append({"tag": tag, "from": source, "name": source_name, "rel": rel})

    for tag in (doc.get("facets") or {}).get("tags") or []:
        add(tag, f"{type_id}/{subject_id}", doc["name"], None)
    links_out = False
    if exclude:
        streams = load_streams(store.game)
        for name in exclude:
            homes = (stream_for(streams, name) or {}).get("homes") or {}
            paths = homes[doc["type"]] if doc["type"] in homes else homes.get("all") or []
            if "links" in paths:
                links_out = True
    neighbours = [] if links_out else graph(store, type_id, subject_id)["neighbours"]
    for n in neighbours:
        other = store.load(n["id"])
        for tag in (other.get("facets") or {}).get("tags") or []:
            add(tag, f"{n['type']}/{n['id']}", n.get("name") or n["id"], n["rel"])
    return {"tags": out}


def known_relations(game: Game) -> set[str] | None:
    """Every relation name as it reads from a subject (declared ids and their inverses),
    or None when the game declares no relations — its links are untyped, so any name goes."""
    relations = load_relations(game)
    if not relations.get("relations"):
        return None
    out: set[str] = set()
    for rel in relations["relations"]:
        out.add(rel["id"])
        out.add(rel["inverse"])
    return out


# ---- mirrored links (migration) -------------------------------------------------

def _props_of(link: dict) -> dict:
    """A link's props: everything on the stored link that is neither its
    shape (`rel`, `id`) nor a model-level qualifier (LINK_QUALIFIERS).
    Qualifiers are not props — they are never validated against a
    relation's declared props, and a prop query never matches one."""
    return {k: v for k, v in link.items()
            if k not in ("rel", "id") and k not in LINK_QUALIFIERS}


def _carries_values(link: dict) -> bool:
    """Whether a stored link carries anything beyond its shape: props, or
    a qualifier. A mirrored copy (written before the data layer) carries
    neither, so this is the test that tells a link from its copy."""
    return bool(_props_of(link)) or any(key in link for key in LINK_QUALIFIERS)


def _carries_beyond_identity(link: dict) -> bool:
    """Whether a stored link carries anything beyond its identity: props,
    or a qualifier other than the identity's own (`about`, `phase` — the
    two ends of one link share those by construction). Judged within one
    identity, this is the test that tells a link from its mirrored copy:
    a copy carries nothing beyond the identity it repeats."""
    return bool(_props_of(link)) or any(
        key in link for key in LINK_QUALIFIERS if key not in ("about", "phase"))


def find_mirrored_links(store: Store) -> list[dict]:
    """Mirrored link copies left by the old store, one entry per copied link.

    Before the data layer, saving a subject copied each of its links onto the
    other record (same relation, pointing back, never any props). A link is
    stored once now, so a game whose records hold both directions of the same
    link carries a copy that only repeats the original — and `graph` reads the
    neighbour twice, once per direction. Each entry names the pair: `keep` is
    the record the link stays on, `drop` the record holding the copy, `rel`
    the relation; a copied link that is qualified carries its `about` and/or
    its phase `seq` in the entry too, so the migration deletes that link and
    no other.

    Copies are judged per link identity — (from, rel, to, about, phase.seq),
    the model's own identity — never per (relation, pair) alone: a pair may
    hold several distinct links under one relation (one about each of several
    subjects, one per phase), and only the link whose identity stands on both
    records can have a copy at all. Within one identity, which side is the
    original: the side carrying values beyond the identity (a copy never
    carries any); else the side a declared relation starts from; else the
    record whose id comes first. Two links of one identity that both carry
    values are two links, not a copy, and are left alone — as is every link
    whose identity stands on only one record, however many links the pair
    holds. A link to a missing subject cannot be checked and is left alone
    too.
    """
    docs = _load_docs(store)
    relations = load_relations(store.game)
    pair_keys: set[tuple[str, str, str]] = set()
    for sid in sorted(docs):
        for link in docs[sid]["links"]:
            other_id, rel_id = link.get("id"), link.get("rel")
            if not other_id or not rel_id or other_id == sid or other_id not in docs:
                continue
            pair_keys.add((rel_id, min(sid, other_id), max(sid, other_id)))
    found: list[dict] = []
    for rel_id, lo, hi in sorted(pair_keys):
        fwd = [l for l in docs[lo]["links"] if l.get("rel") == rel_id and l.get("id") == hi]
        back = [l for l in docs[hi]["links"] if l.get("rel") == rel_id and l.get("id") == lo]
        if not fwd or not back:
            continue
        identities = {(l.get("about"), _phase_seq(l)) for l in fwd + back}
        for about, seq in sorted(identities,
                                 key=lambda i: (i[0] is not None, i[0] or "",
                                                i[1] is not None, i[1] or 0)):
            mine = next((l for l in fwd
                         if l.get("about") == about and _phase_seq(l) == seq), None)
            theirs = next((l for l in back
                           if l.get("about") == about and _phase_seq(l) == seq), None)
            if mine is None or theirs is None:
                continue  # this identity stands on one record only: no copy
            mine_carries = _carries_beyond_identity(mine)
            theirs_carries = _carries_beyond_identity(theirs)
            if mine_carries and theirs_carries:
                continue  # both sides carry values: two links, not a copy
            if mine_carries or theirs_carries:
                keep, drop = (lo, hi) if mine_carries else (hi, lo)
            else:
                keep = drop = None
                rel = relation_for(relations, rel_id)
                if rel is not None:
                    if docs[lo]["type"] in (rel.get("from") or []) and docs[hi]["type"] in (rel.get("to") or []):
                        keep, drop = lo, hi
                    elif docs[hi]["type"] in (rel.get("from") or []) and docs[lo]["type"] in (rel.get("to") or []):
                        keep, drop = hi, lo
                if keep is None:
                    keep, drop = lo, hi
            entry = {"keep": keep, "drop": drop, "rel": rel_id}
            if about is not None:
                entry["about"] = about
            if seq is not None:
                entry["seq"] = seq
            found.append(entry)
    found.sort(key=lambda p: (p["drop"], p["rel"], p["keep"]))
    return found


def migrate_mirrored_links(store: Store) -> list[str]:
    """Remove mirrored link copies (see `find_mirrored_links`).

    The link stays on the record that made it; the copy on the other record is
    deleted. Nothing else about either record changes — no "Might need a look"
    flags, since nothing about the subjects changed — and running it again
    finds nothing. Returns what was removed, in plain words.
    """
    removed: list[str] = []
    drops: dict[str, list[dict]] = {}
    for pair in find_mirrored_links(store):
        drops.setdefault(pair["drop"], []).append(pair)
    for drop_id in sorted(drops):
        doc = store.load(drop_id)
        before = len(doc["links"])
        for pair in drops[drop_id]:
            # Delete the copy only: the one link on this record whose
            # identity the finder matched — never every link under the
            # relation to that record, which would take the pair's
            # distinct about- and phase-qualified links with it.
            doc["links"] = [l for l in doc["links"]
                            if not (l.get("rel") == pair["rel"] and l.get("id") == pair["keep"]
                                    and l.get("about") == pair.get("about")
                                    and _phase_seq(l) == pair.get("seq"))]
            removed.append(f"{drop_id} no longer holds a copy of the {pair['rel']} link "
                           f"from {pair['keep']} (the link stays on {pair['keep']})")
        if len(doc["links"]) != before:
            store.save(doc, propagate=False)
    return removed


# ---- stored-link sweep (dd check) -------------------------------------------------

def _stored_prop_problems(rel: dict, props: dict) -> list[str]:
    """Why a stored link's props do not fit the relation's declared props.

    The write path's judge (`_check_props`) refuses the first misfit it
    meets; a sweep names each one. Kind and choice fitness reuse
    `_check_prop_value`, so a stored value is judged in the very words a
    write would be refused with. A `many` prop stored as one bare value
    is the wrong shape — the write path stores a list, so a bare value
    only arrives by hand — and is named as such instead of being read
    as a one-item list.
    """
    out: list[str] = []
    declared = rel.get("props") or {}
    for key in props:
        if key not in declared:
            out.append(f"relation {rel['id']!r} has no prop {key!r}")
    for key, value in props.items():
        if key not in declared:
            continue
        decl = prop_decl(declared[key])
        if decl["many"] and not isinstance(value, list):
            out.append(f"link prop {key!r} is stored as one value, but it takes several "
                       f"(a list of {decl['kind']} values)")
            continue
        try:
            _check_prop_value(key, decl, value)
        except ValueError as exc:
            out.append(str(exc))
    for key, raw in declared.items():
        if prop_decl(raw)["required"] and key not in props:
            out.append(f"relation {rel['id']!r} needs its {key!r} prop: "
                       f"every {rel['id']} link must carry it")
    return out


def _partners_in(docs: dict, subject_id: str, rel_id: str) -> set[str]:
    """Every subject a symmetric relation links this one to, from either side,
    read from records already loaded (the sweep's copy of `_symmetric_partners`)."""
    partners = {link["id"] for link in docs[subject_id]["links"]
                if link.get("rel") == rel_id and link.get("id")}
    for other_id, other in docs.items():
        if other_id != subject_id and any(
                link.get("rel") == rel_id and link.get("id") == subject_id
                for link in other["links"]):
            partners.add(other_id)
    return partners


def stored_link_fit(store: Store) -> tuple[list[str], list[str]]:
    """Every stored link swept against the game's relation declarations:
    (problems, notes) for `dd check`.

    Reads never re-check a stored link, so a game that narrows a
    declaration — removes a type from a list, drops a prop, tightens a
    choice list, renames a relation — leaves stored links that no longer
    fit, flagged by nothing (design §4). This sweep is the answer. A prop
    declared under a link qualifier's reserved name (`about`, `phase`,
    `from_kind`, `to_kind`, `participation`) is a problem on the
    relations file itself: the field would be unreadable on every link
    carrying it. For a
    stored link whose relation **is** declared, a from/to type outside
    the declaration, a prop the relation does not declare, a value of
    the wrong kind or shape, a choice value outside the declared list,
    a missing required prop, or more links of the relation than its
    `max` is a problem naming subject, relation and target. For a
    stored link whose relation is **not** declared, in a game that
    declares others, the entry is a note, not a problem: the link reads
    as untyped — the designed fallback — but a rename is what an
    undeclared name usually means after an edit, so it is visible
    instead of silent. A game that declares no relations sweeps clean:
    its links are untyped by design. A link pointing at a subject that
    is not there cannot be type-checked and is left alone, as the
    mirrored-link sweep leaves it; its props are still swept.
    """
    try:
        relations = load_relations(store.game)
    except ValueError:
        return [], []  # the relations file itself is reported by run_check's own load
    declared = {rel["id"]: rel for rel in relations.get("relations") or []}
    if not declared:
        return [], []
    docs = _load_docs(store)
    problems: list[str] = []
    notes: list[str] = []
    # Reserved names (extension §0): a prop declared with a qualifier's
    # name makes every stored link carrying that field unreadable — the
    # model cannot tell the game's prop from the link's own field.
    for rel in declared.values():
        for name in rel.get("props") or {}:
            if name in LINK_QUALIFIERS:
                problems.append(f"prop {name!r} on relation {rel['id']!r} clashes with the "
                                f"link field of the same name")
    for sid in sorted(docs):
        doc = docs[sid]
        stype = doc["type"]
        counts: dict[str, int] = {}
        for link in doc["links"]:
            rel_id, target_id = link.get("rel"), link.get("id")
            if not rel_id or not target_id:
                continue
            target = docs.get(target_id)
            tname = f"{target['type']}/{target_id}" if target is not None else target_id
            rel = declared.get(rel_id)
            if rel is None:
                notes.append(f"{stype}/{sid}: link uses undeclared relation {rel_id!r} "
                             f"to {tname} — it reads as untyped")
                continue
            counts[rel_id] = counts.get(rel_id, 0) + 1
            where = f"{stype}/{sid}: link {rel_id!r} to {tname}"
            if stype not in (rel.get("from") or []):
                problems.append(f"{where} starts from {stype}, but relation {rel_id!r} "
                                f"does not start from {stype}")
            if target is not None and target["type"] not in (rel.get("to") or []):
                problems.append(f"{where} points at {target['type']}, but relation {rel_id!r} "
                                f"does not point at {target['type']}")
            for p in _stored_prop_problems(rel, _props_of(link)):
                problems.append(f"{where}: {p}")
        for rel_id in sorted(counts):
            rel = declared[rel_id]
            if rel.get("max") is None:
                continue
            have = (len(_partners_in(docs, sid, rel_id)) if is_symmetric(rel)
                    else counts[rel_id])
            if have > int(rel["max"]):
                problems.append(f"{stype}/{sid}: {have} stored {rel_id!r} links, but relation "
                                f"{rel_id!r} allows at most {rel['max']}")
    return problems, notes


def stored_pair_fit(store: Store) -> tuple[list[str], list[str]]:
    """Every stored pair record swept: (problems, notes) for `dd check`.

    The pair-record pass beside `stored_link_fit`, and stricter than it,
    the way the write path is: a pair record has no untyped reading, so
    this sweep runs even in a game that declares no relations. A record
    whose `with` is not a subject reference, names a subject that is not
    there, or names the holder itself is a problem; a claim outside the
    model's closed vocabulary is a problem (a hand-edited record, most
    likely — the write path refuses those); an `about_rel` naming no
    declared relation is a problem. A relations file that fails to load
    silences only the `about_rel` judgement — the file's own problem is
    reported by `run_check`'s load — never the rest.

    The contradiction rule: a record claiming a pair `absent` (with no
    `about_rel`) while any link joins the pair in either direction, or
    claiming a relation `unattested` or `distinct` while a link of that
    relation joins the pair, is a problem naming both records. Neither
    record is deleted or trumped: a contradiction means the corpus
    changed or the audit was wrong, and either way a human decides.
    `co-present` never contradicts a link — appearing together asserts
    nothing about relations — and no record contradicts a `co-present`
    one. Two records for the same pair with different claims that do not
    formally contradict (an absence scoped to one body of work beside a
    co-presence in a named part of it) are a note, not a problem: the
    sweep cannot judge scopes.
    """
    try:
        relations = load_relations(store.game)
        declared: set[str] | None = {rel["id"] for rel in relations.get("relations") or []}
    except ValueError:
        declared = None  # the relations file itself is reported by run_check's own load
    docs = _load_docs(store)
    links_by_pair: dict[frozenset, list[tuple[str, str]]] = {}
    for sid, doc in docs.items():
        for link in doc["links"]:
            rel_id, target_id = link.get("rel"), link.get("id")
            if rel_id and target_id and target_id != sid:
                links_by_pair.setdefault(frozenset((sid, target_id)), []).append((sid, rel_id))
    problems: list[str] = []
    notes: list[str] = []
    claims_by_pair: dict[frozenset, set[str]] = {}
    names_by_pair: dict[frozenset, tuple[str, str]] = {}
    contradicted: set[frozenset] = set()
    for sid in sorted(docs):
        doc = docs[sid]
        stype = doc["type"]
        for record in doc.get("pair_records") or []:
            where = f"{stype}/{sid}: pair record"
            if not isinstance(record, dict):
                problems.append(f"{where} is not an object")
                continue
            target_ref = _pair_target(record)
            if target_ref is None:
                problems.append(f"{where} names {record.get('with')!r} — 'with' must name "
                                f"a subject as type/id")
                continue
            ttype, tid = target_ref
            tname = f"{ttype}/{tid}"
            where = f"{where} about {tname}"
            claim = record.get("claim")
            if claim not in PAIR_CLAIMS:
                problems.append(f"{where} claims {claim!r} — a claim must be one of "
                                f"{', '.join(PAIR_CLAIMS)}")
            if (ttype, tid) == (stype, sid):
                problems.append(f"{where} names the subject itself — a pair record "
                                f"names two different subjects")
                continue
            target = docs.get(tid)
            if target is None or target["type"] != ttype:
                problems.append(f"{where} names a subject that is not there")
                continue
            about_rel = record.get("about_rel")
            if about_rel is not None and declared is not None and about_rel not in declared:
                problems.append(f"{where} is about relation {about_rel!r}, which is not "
                                f"declared — a pair record can only be about a declared relation")
            pair_key = frozenset((sid, tid))
            joined = links_by_pair.get(pair_key) or []
            hit: tuple[str, str] | None = None
            if claim == "absent" and about_rel is None:
                hit = joined[0] if joined else None
            elif claim in ("unattested", "distinct") and about_rel is not None:
                hit = next((link for link in joined if link[1] == about_rel), None)
            if hit is not None:
                if claim == "absent":
                    problems.append(f"{where} says no relation holds between {stype}/{sid} "
                                    f"and {tname} (absent), but a {hit[1]!r} link joins them")
                else:
                    problems.append(f"{where} says {about_rel!r} is {claim} between "
                                    f"{stype}/{sid} and {tname}, but a {about_rel!r} link "
                                    f"asserts it")
                contradicted.add(pair_key)
            if claim in PAIR_CLAIMS:
                claims_by_pair.setdefault(pair_key, set()).add(claim)
                names_by_pair[pair_key] = (f"{stype}/{sid}", tname)
    for pair_key in sorted(claims_by_pair, key=lambda key: sorted(key)):
        claims = claims_by_pair[pair_key]
        if len(claims) > 1 and pair_key not in contradicted:
            first, second = names_by_pair[pair_key]
            notes.append(f"pair records about {first} and {second} claim "
                         f"{' and '.join(sorted(claims))} — different claims about one "
                         f"pair, and no link contradicts either; whether the scopes "
                         f"explain it is a human look")
    return problems, notes


def stored_qualifier_fit(store: Store) -> tuple[list[str], list[str]]:
    """Every stored link's model-level qualifiers swept: (problems, notes)
    for `dd check`.

    The qualifier pass beside `stored_link_fit` and `stored_pair_fit`,
    built by extension slice 2 (#839) for `about`, extended by slice
    3 (#840) for `phase` and by slice 4 (#841) for the kind fields
    and `participation`, on the same pass. A qualifier is the model's
    own field, not the game's, so this pass runs in every game —
    declared relations or not — the way the pair-record pass does.
    Aboutness is either well-formed or it isn't: a stored link whose
    `about` is not a subject reference, names a subject that is not
    there, or names one of the link's own ends (its holder, or the
    subject it points at) is a problem. A phase is judged the same way
    where its shape is concerned — a malformed phase, or two of a
    pair's phased links at one seq, is a problem — but a gap in a
    pair's sequence is only a note: phases run 1, 3 may mean a missing
    phase or one that never existed, and the model cannot judge which.
    The kind fields and `participation` are judged on shape alone —
    a kind field that is not a boolean, or a participation outside
    its one shipped value, is a problem; whether a claim *should*
    have been kind-level or partial is an audit judgement over
    sources, never a fit this pass names. One consistency it can
    judge is a note: one pair under one relation stated once with
    `participation: "partial"` and once without (across its phases
    or abouts) is legal, but partiality usually colours the whole
    claim, so the mix is worth an auditor's look. Reads never judge
    a stored link, so a hand edit is the only way these arrive — and
    until this pass, nothing named them.
    """
    docs = _load_docs(store)
    problems: list[str] = []
    notes: list[str] = []
    phases_by_pair: dict[tuple[str, str], dict[int, list[str]]] = {}
    participation_by_claim: dict[tuple[str, str, str], list[bool]] = {}
    for sid in sorted(docs):
        doc = docs[sid]
        stype = doc["type"]
        for link in doc["links"]:
            rel_id, target_id = link.get("rel"), link.get("id")
            if not rel_id or not target_id:
                continue
            if "phase" in link:
                target = docs.get(target_id)
                tname = f"{target['type']}/{target_id}" if target is not None else target_id
                where = f"{stype}/{sid}: link {rel_id!r} to {tname}"
                phase = link.get("phase")
                if not isinstance(phase, dict):
                    problems.append(f"{where} carries phase {phase!r} — a phase is an "
                                    f"object with a seq (and a scope, when it has one)")
                else:
                    extra = [k for k in phase if k not in ("seq", "scope")]
                    seq = phase.get("seq")
                    if extra:
                        problems.append(f"{where} carries a phase field {extra[0]!r} — a "
                                        f"phase's fields are seq and scope")
                    elif isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
                        problems.append(f"{where} is phase {seq!r} — a phase's seq must be "
                                        f"a positive whole number")
                    elif "scope" in phase and (not isinstance(phase["scope"], str)
                                               or not phase["scope"].strip()):
                        problems.append(f"{where} carries a phase scope that is not words")
                    else:
                        key = (min(sid, target_id), max(sid, target_id))
                        phases_by_pair.setdefault(key, {}).setdefault(seq, []).append(where)
            if "from_kind" in link or "to_kind" in link or "participation" in link:
                target = docs.get(target_id)
                tname = f"{target['type']}/{target_id}" if target is not None else target_id
                where = f"{stype}/{sid}: link {rel_id!r} to {tname}"
                for field in ("from_kind", "to_kind"):
                    if field in link and not isinstance(link[field], bool):
                        problems.append(f"{where} carries {field} {link[field]!r} — a kind "
                                        f"field is true or false: true says that end names "
                                        f"a kind, not the individual")
                if ("participation" in link
                        and link["participation"] not in PARTICIPATION_VALUES):
                    problems.append(f"{where} carries participation "
                                    f"{link['participation']!r} — 'partial' is the one "
                                    f"value participation takes")
            participation_by_claim.setdefault((sid, rel_id, target_id), []).append(
                _participation_of(link) is not None)
            if "about" not in link:
                continue
            target = docs.get(target_id)
            tname = f"{target['type']}/{target_id}" if target is not None else target_id
            where = f"{stype}/{sid}: link {rel_id!r} to {tname}"
            about = link.get("about")
            pair = _about_pair(about)
            if pair is None:
                problems.append(f"{where} is about {about!r} — 'about' must name a subject "
                                f"as type/id")
                continue
            atype, aid = pair
            if (atype, aid) == (stype, sid):
                problems.append(f"{where} is about {stype}/{sid} — 'about' names a third "
                                f"subject, not the one holding the link")
                continue
            if target is not None and (atype, aid) == (target["type"], target_id):
                problems.append(f"{where} is about {tname} — 'about' names a third subject, "
                                f"not the one the link points at")
                continue
            about_doc = docs.get(aid)
            if about_doc is None or about_doc["type"] != atype:
                problems.append(f"{where} is about {atype}/{aid}, which is not there")
    for (first, second), by_seq in sorted(phases_by_pair.items()):
        for seq, wheres in sorted(by_seq.items()):
            if len(wheres) > 1:
                problems.append(f"{' and '.join(wheres)} — two phase {seq} links for one "
                                f"pair; phases of a pair share one sequence")
        seqs = sorted(by_seq)
        missing = [n for n in range(seqs[0], seqs[-1] + 1) if n not in by_seq]
        if missing:
            names = " and ".join(f"{docs[s]['type']}/{s}" if s in docs else s
                                 for s in (first, second))
            gaps = ", ".join(str(n) for n in missing)
            notes.append(f"{names}: phases run {', '.join(str(s) for s in seqs)} — "
                         f"phase {gaps} may be missing or may never have existed")
    for (sid, rel_id, target_id), stated in sorted(participation_by_claim.items()):
        if len(stated) > 1 and len(set(stated)) > 1:
            target = docs.get(target_id)
            tname = f"{target['type']}/{target_id}" if target is not None else target_id
            notes.append(f"{docs[sid]['type']}/{sid}: link {rel_id!r} to {tname} is stated "
                         f"once with participation 'partial' and once without — "
                         f"partiality usually colours the whole claim, so the mix is "
                         f"worth an auditor's look")
    return problems, notes


# ---- export -----------------------------------------------------------------------

DATA_EXPORT_SCHEMA = "dd.data-export/1"
DATA_EXPORT_FILE = "data.json"


def data_export_path(store: Store) -> Path:
    """Where the game's data export lives: the export folder, beside the art exports."""
    return store.lay.export / DATA_EXPORT_FILE


def export_decisions(store: Store) -> dict:
    """The decision-name index the data export carries: every subject that
    authors decisions, named as a picked leaf names it (type/id), with each
    decision's option ids in authored order — {subject: {decision: [option
    ids]}}, the shape `dialog_decisions` indexes. Names only, deliberately:
    enough for a game's condition checker to confirm a picked target exists
    in the one document it already loads, without opening subject files.
    The tables themselves (option text, beats, lines) stay in each
    subject's exported document, where section data lives."""
    indexed = dialog_decisions(store)
    return {f"{type_id}/{subject_id}": indexed[(type_id, subject_id)]
            for type_id, subject_id in sorted(indexed)}

def _dialog_lines_of(doc: dict) -> list | None:
    """The dialog lines a record's Dialog step (its `dialog` section)
    holds, under the export lift's picky rule (core/store.py's
    pack_contract): the section's `lines` list when it is a list of
    strings and/or objects, else None."""
    section = (doc.get("sections") or {}).get("dialog")
    data = section.get("data") if isinstance(section, dict) else None
    if not isinstance(data, dict):
        return None
    lines = data.get("lines")
    if isinstance(lines, list) and all(isinstance(i, (str, dict)) for i in lines):
        return lines
    return None


def _dialog_home_is_step(game: Game, type_id: str) -> bool:
    """Whether a type's dialog home is its Dialog step: it declares a
    `dialog` step and no `dialog` facet (issue #1952 — the starter
    types' shape since the owner ruling of 2026-12-13). An unknown
    type declares neither, so its records' homes are not stated
    here."""
    try:
        return "dialog" in game.steps(type_id) and "dialog" not in game.facets(type_id)
    except (KeyError, TypeError):
        return False


def export_data(store: Store, validate_conditions: bool = True) -> dict:
    """The game's data as one document the game loads: every subject's facets,
    links and pair records, in id order, the decision-name index, plus the
    game's progression definitions (flags, conditions) and its declared
    relations — everything a condition evaluator in the game needs, in the
    one document it already loads. Pair records ride under their own
    `pair_records` key, beside `links` and never inside it: a checked pair
    is not a link. No timestamps, so an unchanged game exports the same
    document and `dd check` can tell a stale export from a current one.

    A subject's dialog lines ride under its own `dialog` key, lifted
    from the Dialog step — the lines' one home (issue #1952) — in the
    same shape the per-subject export carries, so both documents carry
    the same lines for the same subject. A record still holding dialog
    in a `dialog` facet its type does not declare (the retired home)
    does not have that copy carried: `dd check` names the record so
    the lines can be moved, never silently dropped."""
    subjects = []
    for entry in sorted(store.list_subjects(), key=lambda r: r["id"]):
        doc = store.load(entry["id"])
        facets = copy.deepcopy(doc.get("facets") or {})
        if _dialog_home_is_step(store.game, doc["type"]):
            facets.pop("dialog", None)
        row = {"id": doc["id"], "type": doc["type"], "name": doc["name"],
               "facets": facets,
               "links": copy.deepcopy(doc.get("links") or []),
               "pair_records": copy.deepcopy(doc.get("pair_records") or [])}
        lines = _dialog_lines_of(doc)
        if lines is not None:
            row["dialog"] = copy.deepcopy(lines)
        subjects.append(row)
    return {"schema": DATA_EXPORT_SCHEMA,
            "generated": "Generated by dd data export — do not edit.",
            "subjects": subjects,
            "decisions": export_decisions(store),
            **export_progression(store, validate_conditions)}


def write_data_export(store: Store) -> tuple[Path, dict]:
    """Regenerate the data export and write it; returns the path and the document."""
    doc = export_data(store)
    # The data export is part of the game contract (docs/EXPORT.md): what is
    # written must fit the published schema, so a shape drift fails here,
    # where it is produced, instead of in the game's reader.
    problems = validate_schema(doc, "data-export", "data export")
    if problems:
        raise ValueError("the data export does not fit the export contract: " + "; ".join(problems[:3]))
    path = data_export_path(store)
    _write(path, doc)
    return path, doc


def export_problems(store: Store) -> list[str]:
    """Plain-words problems with the data export, for `dd check`.

    A game with no subjects has nothing to export, so a missing file is fine;
    a game with subjects needs a current one. A game whose catalogs
    (relations, progression) do not load cannot be judged here — `dd check`
    reports the catalog problem itself — so this returns nothing then.
    A catalog that loads but holds a broken condition is judged here:
    the condition refuses the export itself, and `progression_problems`
    already names it, so the refusal is not reported again — the
    comparison runs against the export as authored, its conditions
    carried unvalidated, and the staleness verdict still stands
    (issue #1897).
    """
    try:
        load_relations(store.game)
        load_progression(store.game)
    except ValueError:
        return []
    try:
        expected = export_data(store)
    except ValueError:
        expected = export_data(store, validate_conditions=False)
    path = data_export_path(store)
    if not path.is_file():
        return ["the game data has not been exported: run dd data export"] if expected["subjects"] else []
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["the data export (data.json) cannot be read: run dd data export"]
    if current != expected:
        return ["the data export is out of date: run dd data export"]
    return []


# ---- marker homes -------------------------------------------------------------

_MARKER_HOME_LABELS = {"facet": "the markers facet", "top": "the record's top level"}


def _marker_homes_of(doc: dict) -> dict[str, list]:
    """The marker lists a record holds, by home: the `markers` section
    (the one home — imaging/markergate.py's canonical read names it
    there), a `markers` facet and a top-level `markers` list (the
    retired homes). Only a non-empty list counts: an empty home holds
    no fact."""
    homes: dict[str, list] = {}
    section = (doc.get("sections") or {}).get("markers")
    data = section.get("data") if isinstance(section, dict) else None
    if isinstance(data, dict) and isinstance(data.get("markers"), list) and data["markers"]:
        homes["section"] = data["markers"]
    facet = (doc.get("facets") or {}).get("markers")
    if isinstance(facet, dict):
        facet = facet.get("markers")
    if isinstance(facet, list) and facet:
        homes["facet"] = facet
    top = doc.get("markers")
    if isinstance(top, list) and top:
        homes["top"] = top
    return homes


def marker_home_problems(store: Store) -> list[str]:
    """Plain-words problems with marker-list homes, for `dd check`
    (issue #1952). A marker list's one home is the record's `markers`
    section; a list standing in a retired home (a `markers` facet, a
    top-level `markers` list) is reported so it is moved, never
    silently dropped — the marker gate still reads it while the
    section is absent, and reads the section first when both stand,
    so a retired copy that differs is a divergence the game never
    sees coming."""
    out: list[str] = []
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        homes = _marker_homes_of(doc)
        retired = [h for h in ("facet", "top") if h in homes]
        if not retired:
            continue
        who = f"{doc['type']}/{doc['id']}: markers"
        where = " and ".join(_MARKER_HOME_LABELS[h] for h in retired)
        if "section" in homes:
            msg = (f"{who} stand in {where}, a retired home — the markers "
                   f"section is their home, so move them there")
            if any(homes[h] != homes["section"] for h in retired):
                msg += ("; they differ from the section's list, and the "
                        "section's is the one the marker gate reads")
            out.append(msg)
        elif len(retired) == 2 and homes["facet"] != homes["top"]:
            out.append(f"{who} stand in two retired homes — the markers facet "
                       f"and the record's top level — with different values; "
                       f"the markers section is their home, so move one list "
                       f"there and remove the other")
        else:
            out.append(f"{who} stand in {where}, a retired home — the markers "
                       f"section is their home, so move them there")
    return out


# ---- authored decisions (dialog and story scenes) ------------------------------

# A dialog id's shape: the ids feed the derived text keys, so an id is one
# lower-case word — the same shape subject ids take (core/store.py's _ID).
_DIALOG_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _dialog_data_of(doc: dict) -> list[dict]:
    """The dialog data a record carries: its dialog section's data and its
    dialog facet, whichever of them it holds. A type declares its dialog in
    one of the two (the npc template's dialog step, the hero facet), and a
    subject is judged on each container that carries the tables."""
    out: list[dict] = []
    section = (doc.get("sections") or {}).get("dialog")
    if isinstance(section, dict) and isinstance(section.get("data"), dict):
        out.append(section["data"])
    facet = (doc.get("facets") or {}).get("dialog")
    if isinstance(facet, dict):
        out.append(facet)
    return out


def _scene_data_of(doc: dict) -> list[dict]:
    """The script data a record carries: its script section's data, when it
    holds one. A story scene declares its decisions there, beside its beats
    (docs/design/dialogue-choices.md, "Decisions in story scenes") — the
    scene parallel of the dialog container, judged by the same validator."""
    section = (doc.get("sections") or {}).get("script")
    if isinstance(section, dict) and isinstance(section.get("data"), dict):
        return [section["data"]]
    return []


def _dialog_home_problems(store: Store, doc: dict) -> list[str]:
    """The one-home rule for dialog (issue #1952), as at most one
    problem for one record. The Dialog step is the dialog's home; a
    record holding dialog tables in a `dialog` facet its type does
    not declare holds them in a retired home — the exports carry the
    step's lines, so the facet's copy is dead data that can diverge
    in silence. A type that declares its dialog as a facet (a custom
    type's own shape) keeps that home; what is a problem on any type
    is the same fact standing in both homes with different values."""
    facet = (doc.get("facets") or {}).get("dialog")
    if not isinstance(facet, dict):
        return []
    facet_lines = facet.get("lines") if isinstance(facet.get("lines"), list) else None
    if not facet_lines and not facet.get("decisions") and not facet.get("options"):
        return []
    section_lines = _dialog_lines_of(doc)
    who = f"{doc['type']}/{doc['id']}: dialog"
    if _dialog_home_is_step(store.game, doc["type"]):
        msg = (f"{who}: the record's dialog stands in the dialog facet, a retired "
               f"home — this type's dialog home is the Dialog step, so move it "
               f"there; the facet's copy is not the one the exports carry")
        if section_lines and facet_lines is not None:
            if list(facet_lines) != list(section_lines):
                msg += ("; the facet's lines differ from the step's, and the "
                        "step's are the ones the game reads")
            else:
                msg += "; the step already holds the same lines, so the facet copy can simply be removed"
        return [msg]
    if facet_lines and section_lines and list(facet_lines) != list(section_lines):
        return [f"{who}: dialog lines stand in two homes — the dialog facet and "
                f"the Dialog step — with different values; the step's lines are "
                f"the ones the game reads, so move the facet's lines into the "
                f"step and remove the facet copy"]
    return []


def dialog_problems(store: Store) -> list[str]:
    """Plain-words problems with authored decisions, for `dd check`.

    A record whose dialog stands in a retired home, or in two homes
    with different values, is reported first (issue #1952: the Dialog
    step is the dialog's one home). Any subject whose dialog carries the `decisions` / `options` tables is
    judged on them (docs/design/dialogue-choices.md): ids well formed and
    unique where they must be, every reference between the tables and the
    lines resolving, each decision offering at least two options, an
    option's wording words when it is written, and an option's extras
    (a skill check, a consequence tag, an icon) the shapes the game reads. A story scene's script section is judged by the same
    list, plus the scene rules over its beats: a beat naming a decision
    the scene does not declare, a decision no beat names, a decision
    named by two beats, a decision beat carrying lines. A scene is also
    judged on its panel graph (issue #2120): panel ids unique within
    the scene, and every panel a beat or a variant set names declared
    by the scene's panels table — judged whether or not the scene
    carries any decisions, since the panels are the scene's visual
    spine and a scene with no decisions still plays them. What DepthDriver
    cannot judge it does not: `when` keys stay the game's own, as
    everywhere — a key naming no declared condition is never a problem
    here (a key one letter from a declared condition is
    condition_key_notes' to name, as a note); what a skill check names
    and what a consequence tag maps to are the game's vocabulary; an
    icon is judged only on naming a UI
    subject that exists — whether that subject's picture suits the option
    is a person's call at review.
    """
    ui_ids = {entry["id"] for entry in store.list_subjects() if entry.get("type") == "ui"}
    out: list[str] = []
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        out += _dialog_home_problems(store, doc)
        for data in _dialog_data_of(doc):
            if "decisions" not in data and "options" not in data:
                continue
            out += [f"{doc['type']}/{doc['id']}: dialog: {p}"
                    for p in _dialog_table_problems(data, ui_ids)]
        for data in _scene_data_of(doc):
            if ("decisions" not in data and "options" not in data
                    and not _beats_name_a_decision(data)):
                continue
            problems = _dialog_table_problems(data, ui_ids, noun="scene")
            problems += _scene_beat_problems(data)
            out += [f"{doc['type']}/{doc['id']}: script: {p}" for p in problems]
        out += [f"{doc['type']}/{doc['id']}: {where}: {p}"
                for where, p in _scene_panel_problems(doc)]
    return out


def _one_edit_apart(a: str, b: str) -> bool:
    """Whether two keys differ by exactly one edit: one letter swapped
    for another, one letter added or dropped, or two neighbouring
    letters transposed — the slips a hand makes copying a key."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diffs = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(diffs) == 1:
            return True
        if len(diffs) == 2:
            i, j = diffs
            return j == i + 1 and a[i] == b[j] and a[j] == b[i]
        return False
    if len(a) > len(b):
        a, b = b, a
    # a is the shorter by one letter: a single insertion apart.
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def _near_miss(key: str, declared: list[str]) -> tuple[str, str] | None:
    """(declared id, how the key differs) when a content key sits one
    slip from a declared condition, else None. A difference of letter
    case alone is its own slip — keys are case-sensitive, so a key
    differing only in case names the condition no more than a key
    differing by a letter does — and is the stronger signal, so it is
    judged first."""
    for cid in declared:
        if key.casefold() == cid.casefold():
            return cid, "differs only in letter case"
    for cid in declared:
        if _one_edit_apart(key, cid):
            return cid, "differs by one letter"
    return None


def _content_condition_keys(doc: dict) -> list[tuple[str, str, str]]:
    """Every condition key a record's content names, as (section, what,
    key) triples: the `when` on dialog lines, decisions and options, on
    a scene script's beats, decisions and options, on variant sets, and
    a scene's trigger. `what` names the key's home in plain words
    ("beat 2", "decision 'caught'", "the scene's trigger"). Blank and
    malformed values name nothing — the tables' own shapes are a
    dialog check's to judge."""
    out: list[tuple[str, str, str]] = []

    def take(section: str, what: str, value: object) -> None:
        if isinstance(value, str) and value.strip():
            out.append((section, what, value.strip()))

    def named(row: dict, field: str) -> str | None:
        value = row.get(field)
        return value.strip() if isinstance(value, str) and value.strip() else None

    def tables(section: str, data: dict) -> None:
        lines = data.get("lines")
        if isinstance(lines, list):
            for place, row in enumerate(lines, start=1):
                if isinstance(row, dict):
                    key = named(row, "key")
                    take(section, f"line {key!r}" if key else f"line {place}",
                         row.get("when"))
        for table, noun in (("decisions", "decision"), ("options", "option")):
            rows = data.get(table)
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                rid = named(row, "id")
                what = f"{noun} {rid!r}" if rid else f"a {noun}"
                if table == "options":
                    did = named(row, "decision")
                    if rid and did:
                        what = f"option {rid!r} of decision {did!r}"
                take(section, what, row.get("when"))

    for data in _dialog_data_of(doc):
        tables("dialog", data)
    for data in _scene_data_of(doc):
        tables("script", data)
        beats = data.get("beats")
        if isinstance(beats, list):
            for place, beat in enumerate(beats, start=1):
                if isinstance(beat, dict):
                    take("script", f"beat {place}", beat.get("when"))
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("variants")
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    name = named(row, "name")
                    take(sec_name,
                         f"variant set {name!r}" if name else "a variant set",
                         row.get("when"))
    if _scene_data_of(doc):
        details = sections.get("details")
        if isinstance(details, dict) and isinstance(details.get("data"), dict):
            take("details", "the scene's trigger", details["data"].get("trigger"))
    return out


def condition_key_notes(store: Store) -> list[str]:
    """Plain-words notes on content keys that look like a mistyped
    declared condition, for `dd check` (issue #2121).

    A content key matching a declared condition id means that
    condition; any other key is the game's own and DepthDriver does
    not examine it (design/interaction-history.md) — a game may name
    things no registry declares, so an undeclared key is never a
    problem, and a declared key is never mentioned. The one silence
    that costs is the near miss: a key one letter from a declared
    condition is that condition mistyped, and as written the game
    reads it as its own key, so the content can never fire on the
    condition its author meant. Those keys are named here, as notes:
    the content's home, the key as written, and the declared
    condition it nearly names. Flags are not judged against: a
    content key cannot name a flag (a flag is tested inside a
    condition's tree, never by key), so the conditions are the only
    registry a key can miss against. A game declaring no conditions
    has no registry to miss against and hears nothing; a game whose
    progression file does not load has that problem already and
    gets none here.
    """
    try:
        progression = load_progression(store.game)
    except ValueError:
        return []
    declared = [entry["id"] for entry in progression["conditions"]]
    if not declared:
        return []
    declared_set = set(declared)
    out: list[str] = []
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        for section, what, key in _content_condition_keys(doc):
            if key in declared_set:
                continue
            miss = _near_miss(key, declared)
            if miss is None:
                continue
            cid, how = miss
            out.append(f"{doc['type']}/{doc['id']}: {section}: {what} names key "
                       f"{key!r}, which matches no declared condition — it {how} "
                       f"from the declared condition {cid!r} (progression.yaml); "
                       f"if that condition was meant, fix the key: as written the "
                       f"game reads it as its own key, and this content never "
                       f"fires on the condition")
    return out


def _panel_camera_fields() -> dict:
    """The story-scene panel camera vocabulary (issue #2539): the
    camera fields a panel row can carry and the values each holds,
    read from the one composition's word maps (style/panels.py), so
    the type's declared options, the composer's words and the scene
    check are one list read three ways."""
    from depthdriver.style.panels import PANEL_CAMERA_FIELDS

    return PANEL_CAMERA_FIELDS


def _panel_transitions() -> dict:
    """The story-scene panel transition vocabulary (issue #2544):
    the kinds a panel row's `transition` can name and whether each
    takes a length, read from the one list the legs read
    (style/panels.py), so the type's declared options, the film
    compile, the join leg and the scene check are one list read
    four ways."""
    from depthdriver.style.panels import PANEL_TRANSITIONS

    return PANEL_TRANSITIONS


def _action_notation_problems(text: str) -> list[str]:
    """The problems in a panel row's action notation (issue #2585):
    the notation is the structured form an action is written in
    (style/notation.py), and it is judged here the way the row's
    camera values are judged against their vocabulary — a broken
    step is caught by `dd check` rather than silently carried by
    the leg that animates the panel."""
    from depthdriver.style.notation import notation_problems

    return notation_problems(text)


def _scene_panel_problems(doc: dict) -> list[tuple[str, str]]:
    """The panel graph of one record, as (section, plain-words problem)
    pairs (issue #2120).

    The declared panels are the rows of any section data carrying a
    `panels` table of rows (the story-scene type's panels step): panel
    ids must be unique within the scene, and a row with no id declares
    nothing. The references are judged wherever they are written: a
    script beat's `panel` (blank means the beat lands on the panel
    before, so it names nothing) and a variant set's `panels` list
    (panel ids, one per entry — or, as authored in a list field, one
    per line of a plain string). A reference to a panel the scene
    does not declare is a problem whether or not any panel table
    exists at all. A panel row's camera direction is judged the same
    way (issue #2539): a shot_size, angle, camera_move or
    camera_speed standing outside the vocabulary the type declares
    is a problem, so a mistyped value is caught here rather than
    silently dropped by the composer. A panel row's action notation
    is judged the same way again (issue #2585): the row's `action`
    text is read as the notation (style/notation.py), and each of
    its problems is reported here. A panel row's authored length is
    judged the same way (issue #2540): a `seconds` standing as data
    that is no number, or no more than none, is a problem — the
    compile would read it as nothing and the run's length would
    stand in its place, silently. The write path is not changed:
    like duplicate decision ids, a broken panel graph is `dd check`'s
    to report, not the table machinery's to refuse at save time.

    The scene's declared environments and its panels' references to
    them are judged alongside (_scene_environment_problems, issue
    #2580), and its placements against the panels and their casts
    (_scene_placement_problems, issues #2582 and #2564).
    Its sound cues are judged alongside too (_scene_cue_problems,
    issue #2543): a cue name declared twice, and a beat naming a
    cue the scene does not declare.

    Its lettering and its generative fill declarations are judged
    alongside as well (_scene_lettering_problems, issue #2553;
    _scene_fill_problems, issue #2584), and its effects layers
    (_scene_effect_problems, issue #2897). Its declared elements
    are judged alongside too (_scene_element_problems, issue
    #3214): content bound to a placed subject, judged against the
    elements vocabulary the resolution reads.
    """
    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    declared: list[str] = []
    references: dict[str, tuple[str, str, str, bool]] = {}
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("panels")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            pid = row.get("id")
            label = (f"panel {pid.strip()!r}"
                     if isinstance(pid, str) and pid.strip() else "a panel")
            for field, values in _panel_camera_fields().items():
                value = row.get(field)
                if isinstance(value, str) and value.strip() \
                        and value.strip() not in values:
                    out.append((sec_name, f"{label} names {field} "
                                          f"{value.strip()!r}, which the camera "
                                          f"vocabulary does not hold — its values "
                                          f"are: {', '.join(values)}"))
            action = row.get("action")
            if isinstance(action, str) and action.strip():
                for problem in _action_notation_problems(action):
                    out.append((sec_name, f"{label}'s action notation: "
                                          f"{problem}"))
            length = row.get("seconds")
            if length is not None and not (isinstance(length, str)
                                           and not length.strip()):
                parsed = None
                if not isinstance(length, bool):
                    try:
                        parsed = float(str(length).strip())
                    except (TypeError, ValueError):
                        parsed = None
                if parsed is None or parsed <= 0:
                    out.append((sec_name, f"{label} names length "
                                          f"{length!r}, which is not a "
                                          f"number of seconds more than "
                                          f"none — the film leg reads a "
                                          f"panel's length in seconds; "
                                          f"name one, or leave the length "
                                          f"blank for the run's length"))
            transition = row.get("transition")
            transition = (transition.strip()
                          if isinstance(transition, str) else transition)
            tlength = row.get("transition_seconds")
            tlength_stands = tlength is not None and not (
                isinstance(tlength, str) and not tlength.strip())
            kinds = _panel_transitions()
            if transition is not None and transition != "":
                if transition not in kinds:
                    out.append((sec_name, f"{label} names transition "
                                          f"{transition!r}, which the "
                                          f"transition vocabulary does "
                                          f"not hold — its values are: "
                                          f"{', '.join(kinds)}"))
                elif kinds[transition]:
                    if not tlength_stands:
                        out.append((sec_name, f"{label} names transition "
                                              f"{transition!r} with no "
                                              f"length — a {transition} "
                                              f"reads its length in "
                                              f"seconds; name one in the "
                                              f"transition length, or "
                                              f"name a cut"))
                    else:
                        parsed = None
                        if not isinstance(tlength, bool):
                            try:
                                parsed = float(str(tlength).strip())
                            except (TypeError, ValueError):
                                parsed = None
                        if parsed is None or parsed <= 0:
                            out.append((sec_name,
                                        f"{label} names transition length "
                                        f"{tlength!r}, which is not a "
                                        f"number of seconds more than "
                                        f"none — the join leg reads a "
                                        f"transition's length in seconds; "
                                        f"name one"))
                elif tlength_stands:
                    out.append((sec_name, f"{label} names a transition "
                                          f"length, but transition "
                                          f"{transition!r} takes no "
                                          f"length — a {transition} is a "
                                          f"splice; leave the length "
                                          f"blank, or name a dissolve or "
                                          f"a fade"))
            elif tlength_stands:
                out.append((sec_name, f"{label} names a transition "
                                      f"length with no transition — the "
                                      f"length belongs to a dissolve or "
                                      f"a fade; name the transition it "
                                      f"lengthens, or leave the length "
                                      f"blank"))
            same_as = row.get("same_as")
            same_as = (same_as.strip()
                       if isinstance(same_as, str) else same_as)
            changes = row.get("changes")
            changes_stands = isinstance(changes, str) \
                and bool(changes.strip())
            if isinstance(pid, str) and pid.strip() \
                    and (same_as or changes_stands):
                # Judged after the loop, against the whole table:
                # a reference may name a panel declared below it.
                references[pid.strip()] = (sec_name, label,
                                           same_as or "",
                                           changes_stands)
            if not isinstance(pid, str) or not pid.strip():
                out.append((sec_name, "a panel has no id"))
                continue
            pid = pid.strip()
            if pid in declared:
                out.append((sec_name, f"panel {pid!r} is listed twice"))
            declared.append(pid)
    declared_set = set(declared)
    # The panel-to-panel references (issue #2566), judged against
    # the whole table: a reference's source must be declared, a
    # panel cannot stand as itself, a stated difference with no
    # source names nothing, and the chains cannot circle — a
    # reference resolves to a panel that stands as itself alone.
    chains: dict[str, str] = {}
    for pid, (sec_name, label, same_as, changes_stands) \
            in references.items():
        if not same_as:
            if changes_stands:
                out.append((sec_name, f"{label} states what changes "
                                      f"but names no panel it stands "
                                      f"as — a difference names "
                                      f"nothing without the panel it "
                                      f"differs from; name one in "
                                      f"Stands as, or state the panel "
                                      f"in full"))
            continue
        if same_as == pid:
            out.append((sec_name, f"{label} stands as itself — a "
                                  f"panel that stands as another "
                                  f"names that panel; leave Stands "
                                  f"as blank for a panel that "
                                  f"stands alone"))
        elif same_as not in declared_set:
            out.append((sec_name, f"{label} stands as {same_as!r}, "
                                  f"which this scene does not "
                                  f"declare — name a panel from the "
                                  f"panels table"))
        else:
            chains[pid] = same_as
    for pid, (sec_name, label, _same_as, _changes) \
            in references.items():
        seen: set[str] = set()
        cursor = pid
        while cursor in chains:
            if cursor in seen:
                out.append((sec_name, f"{label} stands in a "
                                      f"reference circle — its "
                                      f"chain of Stands as returns "
                                      f"to {cursor!r}, and a "
                                      f"reference resolves to a "
                                      f"panel that stands as itself "
                                      f"alone; break the circle"))
                break
            seen.add(cursor)
            cursor = chains[cursor]
    for data in _scene_data_of(doc):
        beats = data.get("beats")
        if not isinstance(beats, list):
            continue
        for place, beat in enumerate(beats, start=1):
            if not isinstance(beat, dict):
                continue
            panel = beat.get("panel")
            if not isinstance(panel, str) or not panel.strip():
                continue
            panel = panel.strip()
            if panel not in declared_set:
                out.append(("script", f"beat {place} names panel {panel!r}, "
                                      f"which this scene does not declare"))
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("variants")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = row.get("name")
            label = (f"variant set {name.strip()!r}"
                     if isinstance(name, str) and name.strip()
                     else "a variant set")
            panels = row.get("panels")
            if isinstance(panels, list):
                refs: list[object] = list(panels)
            elif isinstance(panels, str):
                refs = panels.splitlines()
            else:
                continue
            for ref in refs:
                if not isinstance(ref, str) or not ref.strip():
                    continue
                ref = ref.strip()
                if ref not in declared_set:
                    out.append((sec_name, f"{label} names panel {ref!r}, "
                                          f"which this scene does not declare"))
    out.extend(_scene_treatment_problems(doc, declared_set))
    out.extend(_scene_lock_problems(doc, declared_set))
    out.extend(_scene_environment_problems(doc))
    out.extend(_scene_placement_problems(doc, declared_set))
    out.extend(_scene_cue_problems(doc))
    out.extend(_scene_prop_problems(doc, declared_set))
    out.extend(_scene_part_problems(doc, declared_set))
    out.extend(_scene_animation_problems(doc, declared_set))
    out.extend(_scene_detail_problems(doc, declared_set))
    out.extend(_scene_lettering_problems(doc, declared_set))
    out.extend(_scene_effect_problems(doc, declared_set))
    out.extend(_scene_element_problems(doc, declared_set))
    out.extend(_scene_fill_problems(doc, declared_set))
    out.extend(_scene_form_problems(doc, declared_set))
    out.extend(_scene_entity_problems(doc, declared_set))
    out.extend(_scene_notation_problems(doc))
    return out


def _scene_casts(doc: dict) -> dict[str, set[str]]:
    """Each declared panel's cast, as the placement and form judges
    read it: panel id → the subject ids its cast names."""
    casts: dict[str, set[str]] = {}
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return casts
    for section in sections.values():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("panels")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            pid = row.get("id")
            if not isinstance(pid, str) or not pid.strip():
                continue
            cast = row.get("cast")
            if isinstance(cast, str):
                cast = cast.splitlines()
            casts[pid.strip()] = {str(c).strip() for c in cast or []
                                  if str(c).strip()}
    return casts


def _scene_form_problems(doc: dict,
                         declared: set[str]) -> list[tuple[str, str]]:
    """A panel's per-subject form namings, judged against the
    panels and their casts (issue #2568): the rows of any section
    data carrying a `forms` table (the story-scene type's panels
    step). A form row's panel must be declared, its subject must
    be in that panel's cast — a form names a form OF a subject the
    panel draws — its form must be named, and one subject carries
    one form on one panel. Whether the name resolves is the
    packet's to name, not the check's: resolution reads the
    subject's pool at composition time."""
    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    casts = _scene_casts(doc)
    seen: set[tuple[str, str]] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("forms")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            if not isinstance(panel, str) or not panel.strip():
                out.append((sec_name, "a form naming names no panel"))
                continue
            panel = panel.strip()
            label = f"the form naming on panel {panel!r}"
            if panel not in declared:
                out.append((sec_name, f"a form naming names panel "
                                      f"{panel!r}, which this scene "
                                      f"does not declare"))
                continue
            subject = row.get("subject")
            if not isinstance(subject, str) or not subject.strip():
                out.append((sec_name, f"{label} names no subject"))
                continue
            subject = subject.strip()
            if subject not in casts.get(panel, set()):
                out.append((sec_name, f"{label} names {subject!r}, "
                                      f"who is not in that panel's "
                                      f"cast — a form names the form "
                                      f"of a subject the panel draws"))
                continue
            form = row.get("form")
            if not isinstance(form, str) or not form.strip():
                out.append((sec_name, f"{label} names no form for "
                                      f"{subject!r} — the row stands "
                                      f"to name the form this panel "
                                      f"draws them in"))
                continue
            if (panel, subject) in seen:
                out.append((sec_name, f"panel {panel!r} names two "
                                      f"forms for {subject!r} — one "
                                      f"subject carries one form on "
                                      f"one panel"))
                continue
            seen.add((panel, subject))
    return out


def _scene_entity_problems(doc: dict,
                           declared: set[str]) -> list[tuple[str, str]]:
    """The scene's panel-local entities, judged against its panels
    (issue #2569): the rows of any section data carrying an
    `entities` table (the story-scene type's panels step). An
    entity's name must stand and be unique in the scene — the
    packets cite it by name — its description must stand (an
    entity is its description; without one it composes nothing),
    it must stand in at least one panel, and every panel it names
    must be declared."""
    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    seen: set[str] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("entities")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = row.get("name")
            if not isinstance(name, str) or not name.strip():
                out.append((sec_name, "an entity names no name"))
                continue
            name = name.strip()
            label = f"entity {name!r}"
            if name in seen:
                out.append((sec_name, f"the scene holds two "
                                      f"entities named {name!r} — an "
                                      f"entity's name stands once in "
                                      f"its scene"))
                continue
            seen.add(name)
            description = row.get("description")
            if not isinstance(description, str) \
                    or not description.strip():
                out.append((sec_name, f"{label} carries no "
                                      f"description — an entity is "
                                      f"its description, spoken in "
                                      f"every panel it stands in"))
            panels = row.get("panels")
            if isinstance(panels, str):
                panels = panels.splitlines()
            named = [str(p).strip() for p in panels or []
                     if str(p).strip()]
            if not named:
                out.append((sec_name, f"{label} stands in no panel "
                                      f"— an entity is declared for "
                                      f"the panels it stands in; "
                                      f"name them, or remove the "
                                      f"entity"))
            for ref in named:
                if ref not in declared:
                    out.append((sec_name, f"{label} names panel "
                                          f"{ref!r}, which this "
                                          f"scene does not declare"))
    return out


def _scene_notation_problems(doc: dict) -> list[tuple[str, str]]:
    """The scene-level notation law, judged over a scene's panels
    together (issue #2623): the kit's three cross-panel rules,
    which no per-panel check can state. The pass reads each
    declared panel's action notation in panel order, parsed as
    one body; a panel whose notation does not parse is skipped —
    its broken lines already stand reported by the per-panel
    check, and law judged over a misread body would name the
    wrong panels.

    (1) An action stated as an action in exactly one panel: the
    same step — the same actor, the same action words — standing
    in two panels of the scene plays the beat twice. (What no
    panel states is not judged: written in none, a beat never
    happens, and no read of the scene can name it — the law's
    stated limit.)
    (2) Hand state restated across panels: a step whose [with: …]
    names a hand holding a prop states that panel's holding; a
    later panel restating the same prop in a different hand, or
    a different holder's, with no [ends: …] on the step spelling
    the handoff, is a prop changing hands undeclared. The latest
    statement stands as the state the next panel is judged
    against — hand state is restated, never assumed carried.
    (3) A placed prop moves only through an action: a prop key
    declared in a later panel with different look text, and no
    action step in that panel naming the prop, is a continuity
    break — the prop stands somewhere new and nothing moved it.
    An identical restatement is the same declaration, and stands
    clean."""
    import re

    from depthdriver.style.notation import parse_notation

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    key_re = re.compile(r"@([A-Za-z0-9_-]+)")
    bodies: list[tuple[str, str, list[dict]]] = []
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("panels")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            pid = row.get("id")
            if not isinstance(pid, str) or not pid.strip():
                continue
            action = row.get("action")
            if not isinstance(action, str) or not action.strip():
                continue
            steps, problems = parse_notation(action)
            if problems:
                continue
            bodies.append((sec_name, pid.strip(), steps))
    stated: dict[tuple[str, str], str] = {}
    holding: dict[str, tuple[str, str, str]] = {}
    placed: dict[str, tuple[str, str]] = {}
    for sec_name, panel, steps in bodies:
        acted: set[str] = set()
        for step in steps:
            if step.get("kind") != "action":
                continue
            for field in ("words", "with", "ends"):
                acted.update(key_re.findall(str(step.get(field)
                                                or "")))
        for step in steps:
            kind = step.get("kind")
            if kind == "action":
                beat = (str(step.get("who") or ""),
                        str(step.get("words") or ""))
                first = stated.get(beat)
                if first is not None and first != panel:
                    out.append((sec_name,
                                f"the action {beat[0]}: {beat[1]} "
                                f"stands as an action in panels "
                                f"{first!r} and {panel!r} — a beat "
                                f"written as an action in two "
                                f"panels plays twice; state it in "
                                f"the one panel where it happens"))
                elif first is None:
                    stated[beat] = panel
                with_text = str(step.get("with") or "")
                hand = ("left hand" if "left hand" in with_text
                        else "right hand" if "right hand"
                        in with_text else None)
                if hand:
                    for key in key_re.findall(with_text):
                        now = (str(step.get("who") or ""), hand,
                               panel)
                        stood = holding.get(key)
                        if stood is not None \
                                and stood[:2] != now[:2] \
                                and not step.get("ends"):
                            out.append((sec_name,
                                        f"prop {key!r} is held by "
                                        f"{stood[0]} in the "
                                        f"{stood[1]} on panel "
                                        f"{stood[2]!r}, and by "
                                        f"{now[0]} in the {now[1]} "
                                        f"on panel {panel!r}, with "
                                        f"no handoff spelled — hand "
                                        f"state is restated across "
                                        f"panels, so a prop changes "
                                        f"hands only where the step "
                                        f"spells it, in its [ends: "
                                        f"…] or a step of its own"))
                        holding[key] = now
            elif kind == "prop":
                key = str(step.get("key") or "")
                look = str(step.get("look") or "")
                stood = placed.get(key)
                if stood is not None and stood[0] != look \
                        and key not in acted:
                    out.append((sec_name,
                                f"prop {key!r} stands as "
                                f"{stood[0]!r} on panel {stood[1]!r} "
                                f"and as {look!r} on panel "
                                f"{panel!r}, and no action step on "
                                f"panel {panel!r} names it — a "
                                f"placed prop moves only through "
                                f"an action"))
                placed[key] = (look, panel)
    return out


def _scene_detail_problems(doc: dict,
                           declared: set[str]) -> list[tuple[str, str]]:
    """The scene's standing detail objects, judged against its
    panels (issue #2581): the rows of any section data carrying a
    `details` table (the story-scene type's panels step). An
    object's name must stand and its words must stand — an object
    is its stated treatment, carried in the packets as data. A
    name stands once over the whole scene and once over any one
    panel: a scene-wide row and a panel-named row of the same name
    are the declaration and its override, and two rows standing
    over the same scope would leave the packet to choose between
    them. Every panel a row names must be declared."""
    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    scene_wide: set[str] = set()
    per_panel: dict[str, set[str]] = {}
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("details")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = row.get("name")
            if not isinstance(name, str) or not name.strip():
                out.append((sec_name, "a scene detail names no name"))
                continue
            name = name.strip()
            label = f"scene detail {name!r}"
            words = row.get("words")
            if not isinstance(words, str) or not words.strip():
                out.append((sec_name, f"{label} states no words — "
                                      f"a detail object is its "
                                      f"stated treatment, carried "
                                      f"in the packets as data"))
            panels = row.get("panels")
            if isinstance(panels, str):
                panels = panels.splitlines()
            named = [str(p).strip() for p in panels or []
                     if str(p).strip()]
            if not named:
                if name in scene_wide:
                    out.append((sec_name, f"{label} stands twice "
                                          f"over the whole scene — "
                                          f"a name stands once at "
                                          f"each scope"))
                scene_wide.add(name)
                continue
            for ref in named:
                if ref not in declared:
                    out.append((sec_name, f"{label} names panel "
                                          f"{ref!r}, which this "
                                          f"scene does not declare"))
                    continue
                held = per_panel.setdefault(ref, set())
                if name in held:
                    out.append((sec_name, f"{label} stands twice "
                                          f"over panel {ref!r} — a "
                                          f"name stands once at "
                                          f"each scope"))
                held.add(name)
    return out


def _scene_lettering_problems(doc: dict,
                              declared: set[str]) -> list[tuple[str, str]]:
    """A panel's lettering, judged against its panels (issue
    #2553): the rows of any section data carrying a `lettering`
    table (the story-scene type's panels step). A lettering row is
    typeset content standing on one panel: its panel must be
    declared, its key must stand and stand once on its panel, and
    its text must stand — the text is the panel's content, carried
    in the plan as data. Its typesetting direction is judged where
    the vocabulary is closed: the entry and exit forms against
    style/panels.py's lists (the type's options, the resolution
    and this check are one list read three ways), and its scale
    and hold as numbers more than none, the timing form the
    panel's own length is judged in."""
    from depthdriver.style.panels import LETTERING_ENTERS, LETTERING_EXITS

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    keys: dict[str, set[str]] = {}
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("lettering")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            panel = panel.strip() if isinstance(panel, str) else ""
            key = row.get("key")
            key = key.strip() if isinstance(key, str) else ""
            label = (f"lettering {key!r} on panel {panel!r}"
                     if key and panel else "a lettering row")
            if not panel:
                out.append((sec_name, f"{label} names no panel — "
                                      f"lettering stands on a panel; "
                                      f"name one from the panels table"))
            elif panel not in declared:
                out.append((sec_name, f"{label} names panel {panel!r}, "
                                      f"which this scene does not declare"))
            if not key:
                out.append((sec_name, f"{label} names no key — a "
                                      f"lettering piece is cited by its "
                                      f"key; name one"))
            elif panel:
                held = keys.setdefault(panel, set())
                if key in held:
                    out.append((sec_name, f"{label} stands twice on "
                                          f"panel {panel!r} — a key "
                                          f"stands once on its panel"))
                held.add(key)
            text = row.get("text")
            if not isinstance(text, str) or not text.strip():
                out.append((sec_name, f"{label} states no text — the "
                                      f"text is the lettering's content; "
                                      f"state it exactly as it is to be "
                                      f"typeset"))
            for field, values in (("enter", LETTERING_ENTERS),
                                  ("exit", LETTERING_EXITS)):
                value = row.get(field)
                if isinstance(value, str) and value.strip() \
                        and value.strip() not in values:
                    out.append((sec_name, f"{label} names {field} "
                                          f"{value.strip()!r}, which the "
                                          f"lettering vocabulary does not "
                                          f"hold — its values are: "
                                          f"{', '.join(values)}"))
            for field in ("scale", "hold"):
                value = row.get(field)
                if value is None or (isinstance(value, str)
                                     and not value.strip()):
                    continue
                parsed = None
                if not isinstance(value, bool):
                    try:
                        parsed = float(str(value).strip())
                    except (TypeError, ValueError):
                        parsed = None
                if parsed is None or parsed <= 0:
                    out.append((sec_name, f"{label} names {field} "
                                          f"{value!r}, which is not a "
                                          f"number more than none — name "
                                          f"one, or leave the {field} "
                                          f"blank"))
    return out


def _scene_effect_problems(doc: dict,
                           declared: set[str]) -> list[tuple[str, str]]:
    """A panel's effects, judged against its panels (issue
    #2897): the rows of any section data carrying an `effects`
    table (the story-scene type's panels step). An effect row is
    a layer standing on one panel: its panel must be declared,
    its key must stand and stand once on its panel, and its kind
    must stand — the kind names the effect the legs lay. Its
    closed vocabularies are judged against style/panels.py's
    lists (the type's options, the resolution and this check are
    one list read three ways): the kind, the source, the depth,
    the blend, and the timing shape (the animations table's shape
    vocabulary, shared). Its strength is judged as a share of
    nothing to full, its scale as a number more than none. Its
    source must be resolvable from the row: the art and plate
    sources name their subject, and the plate source names its
    form — the pool entry carrying the form is the plate. Its
    timing is judged the way an animation's is: a change states
    both of its ends, or neither — one end standing without the
    other, or a moving shape stating no ends, is a change the
    film leg cannot stage."""
    from depthdriver.style.panels import (ANIMATION_SHAPES, EFFECT_BLENDS,
                                          EFFECT_DEPTHS, EFFECT_KINDS,
                                          EFFECT_SOURCES)

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    keys: dict[str, set[str]] = {}
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("effects")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            panel = panel.strip() if isinstance(panel, str) else ""
            key = row.get("key")
            key = key.strip() if isinstance(key, str) else ""
            label = (f"effect {key!r} on panel {panel!r}"
                     if key and panel else "an effect row")
            if not panel:
                out.append((sec_name, f"{label} names no panel — "
                                      f"an effect stands on a panel; "
                                      f"name one from the panels table"))
            elif panel not in declared:
                out.append((sec_name, f"{label} names panel {panel!r}, "
                                      f"which this scene does not declare"))
            if not key:
                out.append((sec_name, f"{label} names no key — an "
                                      f"effect is cited by its key; "
                                      f"name one"))
            elif panel:
                held = keys.setdefault(panel, set())
                if key in held:
                    out.append((sec_name, f"{label} stands twice on "
                                          f"panel {panel!r} — a key "
                                          f"stands once on its panel"))
                held.add(key)
            kind = row.get("kind")
            kind = kind.strip() if isinstance(kind, str) else ""
            if not kind:
                out.append((sec_name, f"{label} names no kind — the "
                                      f"kind is the effect the legs "
                                      f"lay; name one"))
            elif kind not in EFFECT_KINDS:
                out.append((sec_name, f"{label} names kind {kind!r}, "
                                      f"which the effects vocabulary "
                                      f"does not hold — its values are: "
                                      f"{', '.join(EFFECT_KINDS)}"))
            for field, values in (("source", EFFECT_SOURCES),
                                  ("depth", EFFECT_DEPTHS),
                                  ("blend", EFFECT_BLENDS),
                                  ("shape", ANIMATION_SHAPES)):
                value = row.get(field)
                if isinstance(value, str) and value.strip() \
                        and value.strip() not in values:
                    out.append((sec_name, f"{label} names {field} "
                                          f"{value.strip()!r}, which the "
                                          f"effects vocabulary does not "
                                          f"hold — its values are: "
                                          f"{', '.join(values)}"))
            source = row.get("source")
            source = source.strip() if isinstance(source, str) else ""
            if source in ("art", "plate"):
                art = row.get("art")
                if not isinstance(art, str) or not art.strip():
                    out.append((sec_name, f"{label} takes the {source} "
                                          f"source but names no art "
                                          f"subject — the subject the "
                                          f"effect's picture stands on; "
                                          f"name one"))
                if source == "plate":
                    form = row.get("form")
                    if not isinstance(form, str) or not form.strip():
                        out.append((sec_name, f"{label} takes the plate "
                                              f"source but names no form "
                                              f"— the pool entry carrying "
                                              f"the form is the plate; "
                                              f"name one"))
            value = row.get("strength")
            if value is not None and not (isinstance(value, str)
                                          and not value.strip()):
                parsed = None
                if not isinstance(value, bool):
                    try:
                        parsed = float(str(value).strip())
                    except (TypeError, ValueError):
                        parsed = None
                if parsed is None or parsed < 0 or parsed > 1:
                    out.append((sec_name, f"{label} names strength "
                                          f"{value!r}, which is not a "
                                          f"share from 0 (nothing) to 1 "
                                          f"(full) — name one, or leave "
                                          f"the strength blank"))
            value = row.get("scale")
            if value is not None and not (isinstance(value, str)
                                          and not value.strip()):
                parsed = None
                if not isinstance(value, bool):
                    try:
                        parsed = float(str(value).strip())
                    except (TypeError, ValueError):
                        parsed = None
                if parsed is None or parsed <= 0:
                    out.append((sec_name, f"{label} names scale "
                                          f"{value!r}, which is not a "
                                          f"number more than none — name "
                                          f"one, or leave the scale blank"))
            shape = row.get("shape")
            shape = shape.strip() if isinstance(shape, str) else ""
            frm = row.get("from")
            frm = frm.strip() if isinstance(frm, str) else ""
            to = row.get("to")
            to = to.strip() if isinstance(to, str) else ""
            if (frm and not to) or (to and not frm):
                out.append((sec_name, f"{label} states one end of "
                                      f"its change without the "
                                      f"other — a change states both "
                                      f"ends, or neither"))
            elif shape in ("ramp", "steps", "loop") and not (frm and to):
                out.append((sec_name, f"{label} takes the shape "
                                      f"{shape!r} but states no ends "
                                      f"— a change in that shape "
                                      f"states the state it starts "
                                      f"in and the state it ends in"))
    return out


def _scene_element_problems(doc: dict,
                            declared: set[str]) -> list[tuple[str, str]]:
    """A panel's declared elements, judged against its panels
    (issue #3214): the rows of any section data carrying an
    `elements` table (the story-scene type's panels step). An
    element row is content bound to one placed subject of its
    panel: its panel must be declared, its key must stand and
    stand once on its panel, its subject must stand, and its kind
    and anchor must stand in the elements vocabulary — the anchor
    a landmark of its kind (style/panels.py's lists; the type's
    options, the resolution and this check are one list read
    three ways). Its extent is judged as a share more than none
    where one is stated."""
    from depthdriver.style.panels import ELEMENT_ANCHORS, ELEMENT_KINDS

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    keys: dict[str, set[str]] = {}
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("elements")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            panel = panel.strip() if isinstance(panel, str) else ""
            key = row.get("key")
            key = key.strip() if isinstance(key, str) else ""
            label = (f"element {key!r} on panel {panel!r}"
                     if key and panel else "an element row")
            if not panel:
                out.append((sec_name, f"{label} names no panel — "
                                      f"an element stands on a panel; "
                                      f"name one from the panels table"))
            elif panel not in declared:
                out.append((sec_name, f"{label} names panel {panel!r}, "
                                      f"which this scene does not declare"))
            if not key:
                out.append((sec_name, f"{label} names no key — an "
                                      f"element is cited by its key; "
                                      f"name one"))
            elif panel:
                held = keys.setdefault(panel, set())
                if key in held:
                    out.append((sec_name, f"{label} stands twice on "
                                          f"panel {panel!r} — a key "
                                          f"stands once on its panel"))
                held.add(key)
            subject = row.get("subject")
            subject = subject.strip() if isinstance(subject, str) else ""
            if not subject:
                out.append((sec_name, f"{label} names no subject — an "
                                      f"element binds a placed subject "
                                      f"of its panel; name one"))
            kind = row.get("kind")
            kind = kind.strip() if isinstance(kind, str) else ""
            anchor = row.get("anchor")
            anchor = anchor.strip() if isinstance(anchor, str) else ""
            if not kind:
                out.append((sec_name, f"{label} names no kind — the "
                                      f"kind is the element the "
                                      f"composite performs; name one"))
            elif kind not in ELEMENT_KINDS:
                out.append((sec_name, f"{label} names kind {kind!r}, "
                                      f"which the elements vocabulary "
                                      f"does not hold — its values are: "
                                      f"{', '.join(ELEMENT_KINDS)}"))
            elif anchor not in ELEMENT_ANCHORS[kind]:
                out.append((sec_name, f"{label} is a {kind}, which "
                                      f"binds "
                                      f"{', '.join(ELEMENT_ANCHORS[kind])} "
                                      f"— it names anchor {anchor!r}, "
                                      f"which is no landmark of its kind"))
            value = row.get("extent")
            if value is not None and not (isinstance(value, str)
                                          and not value.strip()):
                parsed = None
                if not isinstance(value, bool):
                    try:
                        parsed = float(str(value).strip())
                    except (TypeError, ValueError):
                        parsed = None
                if parsed is None or parsed <= 0:
                    out.append((sec_name, f"{label} names extent "
                                          f"{value!r}, which is not a "
                                          f"number more than none — name "
                                          f"one, or leave the extent "
                                          f"blank"))
    return out


def _scene_fill_problems(doc: dict,
                         declared: set[str]) -> list[tuple[str, str]]:
    """A panel's generative fill declaration, judged against its
    panels (issue #2584): the rows of any section data carrying a
    `fills` table (the story-scene type's panels step). A fill row
    is the storyboard's one sanction for invention: its panel must
    be declared, its latitude must stand — the latitude is the
    declaration, the words naming what the pass may invent — and a
    panel carries one declaration, since two latitudes over one
    panel's detail would leave the pass to choose between them."""
    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    seen: set[str] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("fills")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            panel = panel.strip() if isinstance(panel, str) else ""
            label = (f"the fill on panel {panel!r}" if panel
                     else "a fill row")
            if not panel:
                out.append((sec_name, f"{label} names no panel — a "
                                      f"fill declares one panel's "
                                      f"detail generative; name one "
                                      f"from the panels table"))
                continue
            if panel not in declared:
                out.append((sec_name, f"{label} names panel {panel!r}, "
                                      f"which this scene does not "
                                      f"declare"))
            if panel in seen:
                out.append((sec_name, f"{label} stands twice — a "
                                      f"panel's detail is declared "
                                      f"generative once, under one "
                                      f"latitude"))
            seen.add(panel)
            latitude = row.get("latitude")
            if not isinstance(latitude, str) or not latitude.strip():
                out.append((sec_name, f"{label} states no latitude — "
                                      f"the latitude is the declaration: "
                                      f"the words naming what the "
                                      f"generation pass may invent on "
                                      f"this panel's detail layer"))
    return out


def _scene_animation_problems(doc: dict,
                              declared: set[str]) -> list[tuple[str, str]]:
    """A panel's authored animation, judged against the scene's
    panels (issues #2579, #2567): the rows of any section data
    carrying an `animations` table (the story-scene type's panels
    step). A row's panel must be declared and its element named —
    the film plan cites an animation by its element — and one
    element is animated once on its panel, its change being one
    declaration. A layer or shape a row states stands in its
    vocabulary (style/panels.py's, read the way the parts'
    vocabulary is read). A change states both of its ends: a shape
    that moves (a ramp, a step sequence, a loop) with an end
    missing, or one end standing without the other under any
    shape, is a change the execution leg cannot stage; a hold
    states no ends and is judged on neither."""
    from depthdriver.style.panels import (ANIMATION_LAYERS,
                                          ANIMATION_SHAPES)

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    seen: set[tuple[str, str]] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("animations")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            if not isinstance(panel, str) or not panel.strip():
                out.append((sec_name, "an animation names no panel"))
                continue
            panel = panel.strip()
            label = f"the animation on panel {panel!r}"
            if panel not in declared:
                out.append((sec_name, f"an animation names panel "
                                      f"{panel!r}, which this scene "
                                      f"does not declare"))
                continue
            element = row.get("element")
            if not isinstance(element, str) or not element.strip():
                out.append((sec_name, f"{label} names no element — "
                                      f"an animation is cited by its "
                                      f"element in the film plan"))
                continue
            element = element.strip()
            if (panel, element) in seen:
                out.append((sec_name, f"panel {panel!r} animates "
                                      f"{element!r} twice — an "
                                      f"element's change on a panel "
                                      f"is one declaration"))
                continue
            seen.add((panel, element))
            layer = row.get("layer")
            if isinstance(layer, str) and layer.strip() \
                    and layer.strip() not in ANIMATION_LAYERS:
                out.append((sec_name, f"{label} names layer "
                                      f"{layer.strip()!r}, which the "
                                      f"animation vocabulary does not "
                                      f"hold — its values are: "
                                      f"{', '.join(ANIMATION_LAYERS)}"))
            shape = row.get("shape")
            shape = shape.strip() if isinstance(shape, str) else ""
            if shape and shape not in ANIMATION_SHAPES:
                out.append((sec_name, f"{label} names shape "
                                      f"{shape!r}, which the "
                                      f"animation vocabulary does not "
                                      f"hold — its values are: "
                                      f"{', '.join(ANIMATION_SHAPES)}"))
            frm = row.get("from")
            frm = frm.strip() if isinstance(frm, str) else ""
            to = row.get("to")
            to = to.strip() if isinstance(to, str) else ""
            if (frm and not to) or (to and not frm):
                out.append((sec_name, f"{label} states one end of "
                                      f"its change without the "
                                      f"other — a change states both "
                                      f"ends, or neither"))
            elif shape in ("ramp", "steps", "loop") \
                    and not (frm and to):
                out.append((sec_name, f"{label} takes the shape "
                                      f"{shape!r} but states no ends "
                                      f"— a change in that shape "
                                      f"states the state it starts "
                                      f"in and the state it ends in"))
    return out


def _scene_part_problems(doc: dict,
                         declared: set[str]) -> list[tuple[str, str]]:
    """A panel's sub-compositions, judged against the scene's
    panels (issues #2562, #2563): the rows of any section data
    carrying a `parts` table (the story-scene type's panels step).
    A part's panel must be declared, its name named and unique on
    its panel — the packets and the film plan cite a part by name —
    and its kind in the part vocabulary (style/panels.py's, read
    the way the camera vocabulary is read): an inset inside the
    frame, or a cut inside the shot."""
    from depthdriver.style.panels import PART_KINDS

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    seen: set[tuple[str, str]] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("parts")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            if not isinstance(panel, str) or not panel.strip():
                out.append((sec_name, "a panel part names no panel"))
                continue
            panel = panel.strip()
            label = f"the part on panel {panel!r}"
            if panel not in declared:
                out.append((sec_name, f"a panel part names panel "
                                      f"{panel!r}, which this scene "
                                      f"does not declare"))
                continue
            name = row.get("name")
            if not isinstance(name, str) or not name.strip():
                out.append((sec_name, f"{label} names no name — a "
                                      f"part is cited by its name in "
                                      f"the packets and the film plan"))
                continue
            name = name.strip()
            if (panel, name) in seen:
                out.append((sec_name, f"panel {panel!r} holds two "
                                      f"parts named {name!r} — a "
                                      f"part's name stands once on "
                                      f"its panel"))
                continue
            seen.add((panel, name))
            kind = row.get("kind")
            if isinstance(kind, str) and kind.strip() \
                    and kind.strip() not in PART_KINDS:
                out.append((sec_name, f"{label} names kind "
                                      f"{kind.strip()!r}, which the "
                                      f"part vocabulary does not "
                                      f"hold — its values are: "
                                      f"{', '.join(PART_KINDS)}"))
    return out


def _scene_cue_problems(doc: dict) -> list[tuple[str, str]]:
    """A scene's sound cues, as (section, plain-words problem) pairs
    (issue #2543).

    The declared cues are the rows of any section data carrying a
    `sounds` table of rows (the sounds brick's home on the story-
    scene type's panels step): a cue name declared twice is a
    problem, in the environments judge's unique-id form — two rows
    standing under one name leave a beat's name pointing at
    whichever the reader meets first. The references are the beats'
    `cues` lists (cue names, one per entry — or, as authored in a
    list field, one per line of a plain string): a beat naming a
    cue the scene does not declare is a problem, in the
    undeclared-decision form, whether or not any sounds table
    exists at all. A declared cue no beat names is *not* a problem:
    unlike a decision, which exists only to be offered, a cue is
    game-side data the export carries — a scene may declare the
    sounds its game plays over it without placing every one on a
    beat."""
    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    declared: list[str] = []
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("sounds")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = row.get("cue")
            if not isinstance(name, str) or not name.strip():
                continue
            name = name.strip()
            if name in declared:
                out.append((sec_name, f"cue {name!r} is listed twice"))
            declared.append(name)
    declared_set = set(declared)
    for data in _scene_data_of(doc):
        beats = data.get("beats")
        if not isinstance(beats, list):
            continue
        for place, beat in enumerate(beats, start=1):
            if not isinstance(beat, dict):
                continue
            cues = beat.get("cues")
            if isinstance(cues, list):
                refs: list[object] = list(cues)
            elif isinstance(cues, str):
                refs = cues.splitlines()
            else:
                continue
            for ref in refs:
                if not isinstance(ref, str) or not ref.strip():
                    continue
                ref = ref.strip()
                if ref not in declared_set:
                    out.append(("script", f"beat {place} names cue "
                                          f"{ref!r}, which this scene "
                                          f"does not declare"))
    return out


def _scene_prop_problems(doc: dict,
                         declared: set[str]) -> list[tuple[str, str]]:
    """The scene's prop states, judged against its panels (issue
    #2565): the rows of any section data carrying a `props` table
    (the story-scene type's panels step). A state row's panel must
    be declared and its prop named; one panel sets one prop once —
    a change is a later panel's row, the carry-forward's whole
    mechanism; and a count, where one stands, is a whole number,
    none or more — the counts are the shot's content, and a state
    the tooling cannot read exactly is a state it cannot carry."""
    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    seen: set[tuple[str, str]] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("props")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            if not isinstance(panel, str) or not panel.strip():
                out.append((sec_name, "a prop state names no panel"))
                continue
            panel = panel.strip()
            label = f"the prop state on panel {panel!r}"
            if panel not in declared:
                out.append((sec_name, f"a prop state names panel "
                                      f"{panel!r}, which this scene "
                                      f"does not declare"))
                continue
            prop = row.get("prop")
            if not isinstance(prop, str) or not prop.strip():
                out.append((sec_name, f"{label} names no prop"))
                continue
            prop = prop.strip()
            if (panel, prop) in seen:
                out.append((sec_name, f"panel {panel!r} sets the "
                                      f"state of {prop!r} twice — one "
                                      f"panel sets one prop once; a "
                                      f"change is a later panel's row"))
                continue
            seen.add((panel, prop))
            count = _table_number(
                row, "count", label, sec_name, out,
                range_words="a prop's count is a whole number, "
                            "none or more",
                in_range=lambda n: n >= 0)
            if count is not None and count != int(count):
                out.append((sec_name, f"{label} names count "
                                      f"{row.get('count')!r}, which "
                                      f"is not a whole number — a "
                                      f"count of a prop is whole: name "
                                      f"how many stand, or leave the "
                                      f"count blank"))
    return out


def _table_number(row: dict, key: str, label: str, sec_name: str,
                  out: list, *, range_words: str,
                  in_range) -> float | None:
    """One numeric table field judged in plain words: a value that
    is not a number, and a number outside the field's range, are
    each a problem; a blank names nothing and stands. Returns the
    number read, or None. Shared by the environment and placement
    judges below, in the form the treatments judge's strength read
    established."""
    value = row.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        out.append((sec_name, f"{label} names {key} {value!r}, which is "
                              f"not a number — {range_words}"))
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        out.append((sec_name, f"{label} names {key} {value!r}, which is "
                              f"not a number — {range_words}"))
        return None
    if not in_range(number):
        out.append((sec_name, f"{label} names {key} {value!r}, outside "
                              f"its range — {range_words}"))
        return None
    return number


def _scene_environment_problems(doc: dict) -> list[tuple[str, str]]:
    """The declared environments of one record, and the panels'
    references to them (issue #2580): the rows of any section data
    carrying an `environments` table (the story-scene type's panels
    step). Environment ids must be unique within the scene, a panel
    naming an environment the scene does not declare is a problem,
    and the perspective data (a horizon, a depth scale) is judged
    as numbers in their ranges — the derivation that will read them
    (issue #2577) reads data the check has stood behind. Like the
    panel graph, a broken environment is `dd check`'s to report,
    not the table machinery's to refuse at save time."""
    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    declared: set[str] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("environments")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            eid = row.get("id")
            label = (f"environment {eid.strip()!r}"
                     if isinstance(eid, str) and eid.strip() else "an environment")
            if not isinstance(eid, str) or not eid.strip():
                out.append((sec_name, "an environment has no id"))
                continue
            eid = eid.strip()
            if eid in declared:
                out.append((sec_name, f"environment {eid!r} is listed twice"))
            declared.add(eid)
            _table_number(row, "horizon", label, sec_name, out,
                          range_words="a horizon is a number from 0 to 1, "
                                      "the share of the frame's height the "
                                      "horizon stands down from the top",
                          in_range=lambda n: 0.0 <= n <= 1.0)
            _table_number(row, "depth_scale", label, sec_name, out,
                          range_words="a depth scale is a number from 0 to 1, "
                                      "the share of its foreground height a "
                                      "subject keeps at the background plane",
                          in_range=lambda n: 0.0 <= n <= 1.0)
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("panels")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            env = row.get("environment")
            if not isinstance(env, str) or not env.strip():
                continue
            pid = row.get("id")
            label = (f"panel {pid.strip()!r}"
                     if isinstance(pid, str) and pid.strip() else "a panel")
            if env.strip() not in declared:
                out.append((sec_name, f"{label} names environment "
                                      f"{env.strip()!r}, which this scene "
                                      "does not declare"))
    return out


def _scene_placement_problems(doc: dict,
                              declared: set[str]) -> list[tuple[str, str]]:
    """The authored placements of one record, judged against the
    scene's panels and their casts (issues #2582, #2564): the rows
    of any section data carrying a `placements` table (the
    story-scene type's panels step). A placement's panel must be
    declared; its subject must be in that panel's cast — a vacated
    placement excepted, since its point is that the subject has
    left the cast — its depth must stand in the placement
    vocabulary (style/panels.py's, read the way the camera
    vocabulary is read), and its numbers in their ranges: a
    position as a share of the frame, a height and an authored
    scale as numbers above 0. Like the panel graph, a broken
    placement is `dd check`'s to report, not the table machinery's
    to refuse at save time."""
    from depthdriver.style.panels import PANEL_DEPTH_WORDS

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    casts: dict[str, set[str]] = {}
    for section in sections.values():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("panels")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            pid = row.get("id")
            if not isinstance(pid, str) or not pid.strip():
                continue
            cast = row.get("cast")
            if isinstance(cast, str):
                cast = cast.splitlines()
            casts[pid.strip()] = {str(c).strip() for c in cast or []
                                  if str(c).strip()}
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("placements")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            panel = row.get("panel")
            if not isinstance(panel, str) or not panel.strip():
                out.append((sec_name, "a placement names no panel"))
                continue
            panel = panel.strip()
            label = f"the placement on panel {panel!r}"
            if panel not in declared:
                out.append((sec_name, f"a placement names panel {panel!r}, "
                                      "which this scene does not declare"))
                continue
            subject = row.get("subject")
            if not isinstance(subject, str) or not subject.strip():
                out.append((sec_name, f"{label} names no subject"))
            else:
                subject = subject.strip()
                if not row.get("vacated") \
                        and subject not in casts.get(panel, set()):
                    out.append((sec_name, f"{label} names {subject!r}, who is "
                                          "not in that panel's cast — a "
                                          "placement places a cast member (a "
                                          "vacated placement may name someone "
                                          "who has left the cast)"))
            depth = row.get("depth")
            if isinstance(depth, str) and depth.strip() \
                    and depth.strip() not in PANEL_DEPTH_WORDS:
                out.append((sec_name, f"{label} names depth {depth.strip()!r}, "
                                      "which the placement vocabulary does "
                                      "not hold — its depths are: "
                                      f"{', '.join(PANEL_DEPTH_WORDS)}"))
            for key, words in (
                    ("x", "a position is a number from 0 to 1, the share "
                          "of the frame's width from the left"),
                    ("y", "a position is a number from 0 to 1, the share "
                          "of the frame's height from the top")):
                _table_number(row, key, label, sec_name, out,
                              range_words=words,
                              in_range=lambda n: 0.0 <= n <= 1.0)
            _table_number(row, "height", label, sec_name, out,
                          range_words="a standing height is a number above "
                                      "0, the share of the frame's height "
                                      "the subject stands at scale 1",
                          in_range=lambda n: n > 0.0)
            _table_number(row, "scale", label, sec_name, out,
                          range_words="an authored scale is a number above "
                                      "0, the multiple of the subject's "
                                      "standing height the panel draws "
                                      "them at",
                          in_range=lambda n: n > 0.0)
    return out


def _scene_treatment_problems(doc: dict, declared: set[str]) -> list[tuple[str, str]]:
    """The authored treatments of one record, judged against the
    treatment vocabulary (issue #2550): the rows of any section data
    carrying a `treatments` table (the story-scene type's panels
    step). The vocabulary is style/treatments.py's, read the way the
    panel camera vocabulary is read (issue #2539) — the type's
    declared options, the composer's words and this check are one
    list read three ways. A row is judged whole: its kind, layer and
    span against the vocabulary; its strengths as numbers in range,
    a ramp's far end only on a span a ramp can cross, and a rotate's
    turn as a number of degrees standing in strength's place; its span's
    panels against the scene's declared panels; its `look` present
    exactly where the kind reads one, and a grade's tint a named one.
    Like the panel graph, a broken treatment is `dd check`'s to
    report, not the table machinery's to refuse at save time."""
    from depthdriver.style.treatments import (
        DEGREES_KINDS, GRADE_TINTS, LOOK_KINDS, TREATMENT_KINDS,
        TREATMENT_LAYERS, TREATMENT_SPANS)

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out

    def strength_of(row: dict, key: str, label: str, sec_name: str) -> float | None:
        value = row.get(key)
        if isinstance(value, bool) or value is None:
            return None
        try:
            number = float(str(value).strip())
        except (TypeError, ValueError):
            out.append((sec_name, f"{label} names {key} {value!r}, which is "
                                  f"not a number — a strength is a number from 0 to 1"))
            return None
        if not 0.0 <= number <= 1.0:
            out.append((sec_name, f"{label} names {key} {value!r}, outside the "
                                  f"strength range — a strength is a number from 0 to 1"))
            return None
        return number

    seen: set[str] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("treatments")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            tid = row.get("id")
            label = (f"treatment {tid.strip()!r}"
                     if isinstance(tid, str) and tid.strip() else "a treatment")
            if not isinstance(tid, str) or not tid.strip():
                out.append((sec_name, "a treatment has no id"))
            elif tid.strip() in seen:
                out.append((sec_name, f"treatment {tid.strip()!r} is listed twice"))
            else:
                seen.add(tid.strip())
            kind = str(row.get("kind") or "").strip()
            if kind not in TREATMENT_KINDS:
                out.append((sec_name, f"{label} names kind {kind!r}, which the "
                                      f"treatment vocabulary does not hold — its kinds "
                                      f"are: {', '.join(TREATMENT_KINDS)}"))
            layer = str(row.get("layer") or "frame").strip()
            if layer not in TREATMENT_LAYERS:
                out.append((sec_name, f"{label} names layer {layer!r}, which is not "
                                      f"one of: {', '.join(TREATMENT_LAYERS)}"))
            span = str(row.get("span") or "panel").strip()
            if span not in TREATMENT_SPANS:
                out.append((sec_name, f"{label} names span {span!r}, which is not "
                                      f"one of: {', '.join(TREATMENT_SPANS)}"))
            if kind in DEGREES_KINDS:
                degrees = row.get("degrees")
                if degrees is None:
                    out.append((sec_name, f"{label} is a {kind}, which reads its "
                                          f"turn from the row — name the turn in "
                                          f"the row's degrees column"))
                elif isinstance(degrees, bool):
                    out.append((sec_name, f"{label} names degrees {degrees!r}, "
                                          f"which is not a number — a turn is a "
                                          f"number of degrees from -360 to 360"))
                else:
                    try:
                        turn = float(str(degrees).strip())
                    except (TypeError, ValueError):
                        out.append((sec_name, f"{label} names degrees "
                                              f"{degrees!r}, which is not a "
                                              f"number — a turn is a number of "
                                              f"degrees from -360 to 360"))
                    else:
                        if not -360.0 <= turn <= 360.0:
                            out.append((sec_name, f"{label} names degrees "
                                                  f"{degrees!r}, outside the "
                                                  f"turn's range — a turn is a "
                                                  f"number of degrees from "
                                                  f"-360 to 360"))
                if row.get("strength") is not None:
                    out.append((sec_name, f"{label} names a strength "
                                          f"({row.get('strength')!r}), which a "
                                          f"{kind} does not read — its turn "
                                          f"stands in degrees"))
                if row.get("strength_to") is not None:
                    out.append((sec_name, f"{label} ramps (it names "
                                          f"strength_to), which a {kind} does "
                                          f"not read — a turn holds one angle "
                                          f"across its span"))
            else:
                if row.get("degrees") is not None:
                    out.append((sec_name, f"{label} names degrees "
                                          f"({row.get('degrees')!r}), which "
                                          f"only a rotate reads — a {kind} "
                                          f"carries a strength"))
                if row.get("strength") is None:
                    out.append((sec_name, f"{label} names no strength — a treatment "
                                          f"carries a strength from 0 to 1"))
                else:
                    strength_of(row, "strength", label, sec_name)
                if row.get("strength_to") is not None:
                    strength_of(row, "strength_to", label, sec_name)
                    if span == "panel":
                        out.append((sec_name, f"{label} ramps (it names strength_to) over "
                                              f"a single-panel span — a ramp needs a run "
                                              f"or scene span to cross"))
            named = row.get("panels")
            if isinstance(named, str):
                named = named.splitlines()
            refs = [str(p).strip() for p in named or [] if str(p).strip()] \
                if isinstance(named, list) else []
            if span in ("panel", "run") and not refs:
                out.append((sec_name, f"{label} names no panels for its {span} span — "
                                      f"a {span} span names the panels it covers"))
            if span == "panel" and len(refs) > 1:
                out.append((sec_name, f"{label} names {len(refs)} panels for a "
                                      f"single-panel span — name one panel, or make "
                                      f"the span a run"))
            for ref in refs:
                if ref not in declared:
                    out.append((sec_name, f"{label} names panel {ref!r}, which "
                                          f"this scene does not declare"))
            look = str(row.get("look") or "").strip()
            if kind in LOOK_KINDS and not look:
                out.append((sec_name, f"{label} is a {kind}, which reads its look "
                                      f"from the row — name the look in the row's "
                                      f"look column"))
            if kind in TREATMENT_KINDS and kind not in LOOK_KINDS and look:
                out.append((sec_name, f"{label} names a look ({look!r}), which a "
                                      f"{kind} does not read — only "
                                      f"{', '.join(LOOK_KINDS)} read a look"))
            if kind in ("color-grade", "monochrome", "sketch") and look and look not in GRADE_TINTS:
                out.append((sec_name, f"{label} names the tint {look!r}, which is "
                                      f"not one of: {', '.join(GRADE_TINTS)}"))
    return out


def _scene_lock_problems(doc: dict, declared: set[str]) -> list[tuple[str, str]]:
    """The scene's lock schedule, judged against its layers and
    panels (issue #2554): the rows of any section data carrying a
    `locks` table (the story-scene type's panels step). A row names
    a layer, a lock, and the panel its lock takes effect from — a
    row naming no panel is the layer's home lock. The layer must be
    one of style/locks.py's (the type's options, the resolution and
    this check are one list read three ways); the lock's name must
    stand — a schedule names standing locks, it does not describe
    them; a switch's panel must be declared; and the schedule must
    resolve unambiguously: one home lock per layer, and one switch
    per layer at any one panel, since two names standing at the
    same point would leave the resolution to choose between them."""
    from depthdriver.style.locks import LOCK_LAYERS

    out: list[tuple[str, str]] = []
    sections = doc.get("sections")
    if not isinstance(sections, dict):
        return out
    homes: set[str] = set()
    switches: set[tuple[str, str]] = set()
    for sec_name, section in sections.items():
        if not isinstance(section, dict):
            continue
        data = section.get("data")
        if not isinstance(data, dict):
            continue
        rows = data.get("locks")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            layer = str(row.get("layer") or "frame").strip()
            lock = str(row.get("lock") or "").strip()
            at = str(row.get("at") or "").strip()
            label = (f"the {layer} lock {lock!r}" if lock
                     else "a lock row")
            if layer not in LOCK_LAYERS:
                out.append((sec_name, f"{label} names layer {layer!r}, "
                                      f"which is not one of: "
                                      f"{', '.join(LOCK_LAYERS)}"))
                continue
            if not lock:
                out.append((sec_name, f"a lock row on the {layer} layer "
                                      f"names no lock — a schedule names "
                                      f"a standing lock; name one"))
                continue
            if not at:
                if layer in homes:
                    out.append((sec_name, f"{label} stands as a second "
                                          f"home lock for the {layer} "
                                          f"layer — a layer's home lock "
                                          f"stands once; a later lock is "
                                          f"a switch, naming its panel"))
                homes.add(layer)
                continue
            if at not in declared:
                out.append((sec_name, f"{label} switches at panel "
                                      f"{at!r}, which this scene does "
                                      f"not declare"))
            if (layer, at) in switches:
                out.append((sec_name, f"{label} switches the {layer} "
                                      f"layer at panel {at!r}, where "
                                      f"another switch already stands — "
                                      f"one switch per layer at a panel"))
            switches.add((layer, at))
    return out


def dialog_decisions(store: Store) -> dict[tuple[str, str], dict[str, list[str]]]:
    """The authored decisions of every subject, by (type, id):
    {decision id: [option id, ...]}, each in authored order.

    The reference index a progression condition's picked checks resolve
    against (docs/design/dialogue-choices.md): a picked check names a
    subject, a decision it declares, and one of that decision's options.
    The decisions are read wherever a record declares them — a dialog
    (the dialog section or facet) or a story scene's script section: the
    leaf does not grow a second dialect for scenes, so the index does
    not either. Only well-formed rows are indexed — the tables' own
    shape is dialog_problems' to judge. A subject whose record cannot
    be read contributes nothing; its problems are reported by the
    checks that read it.
    """
    out: dict[tuple[str, str], dict[str, list[str]]] = {}
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        decisions: dict[str, list[str]] = {}
        for data in _dialog_data_of(doc) + _scene_data_of(doc):
            rows = data.get("decisions")
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict) and isinstance(row.get("id"), str):
                        decisions.setdefault(row["id"], [])
            rows = data.get("options")
            if isinstance(rows, list):
                for row in rows:
                    if (isinstance(row, dict)
                            and isinstance(row.get("decision"), str)
                            and isinstance(row.get("id"), str)
                            and row["decision"] in decisions):
                        decisions[row["decision"]].append(row["id"])
        if decisions:
            out[(entry["type"], entry["id"])] = decisions
    return out


def _dialog_id_problem(value: object, what: str) -> str | None:
    """Plain-words reason a dialog id is unusable, or None when it is fine."""
    if not isinstance(value, str) or not value.strip():
        return f"{what} has no id"
    if not _DIALOG_ID.fullmatch(value):
        return (f"{what} id {value!r} is malformed — an id is one lower-case word "
                f"(letters, digits, - and _), because text keys derive from it")
    return None


def _dialog_table_problems(data: dict, ui_ids: set[str], noun: str = "dialog") -> list[str]:
    """The decision tables' problems in one container — a dialog (the
    default) or a story scene's script (`noun="scene"`). The list is the
    dialog list, unchanged; the one column that differs is a decision's
    `after`: a dialog decision anchors to a line, while a scene decision
    has no after — its position is the beat that names it, so a scene
    decision carrying one is refused in scene words."""
    out: list[str] = []
    lines = data.get("lines")
    line_ids = ({row["key"] for row in lines
                 if isinstance(row, dict) and isinstance(row.get("key"), str)}
                if isinstance(lines, list) else set())
    decisions = data.get("decisions")
    if decisions is not None and not (isinstance(decisions, list)
                                      and all(isinstance(r, dict) for r in decisions)):
        out.append("decisions must be a list of rows")
        decisions = []
    options = data.get("options")
    if options is not None and not (isinstance(options, list)
                                    and all(isinstance(r, dict) for r in options)):
        out.append("options must be a list of rows")
        options = []
    decision_ids: list[str] = []
    for row in decisions or []:
        bad = _dialog_id_problem(row.get("id"), "a decision")
        if bad:
            out.append(bad)
            continue
        did = row["id"]
        if did in decision_ids:
            out.append(f"decision {did!r} is listed twice")
        decision_ids.append(did)
        after = row.get("after")
        if after not in (None, ""):
            if noun == "scene":
                out.append(f"decision {did!r} has an after ({after!r}) — a scene "
                           f"decision's position is the beat that names it, so it "
                           f"takes no after")
            elif not isinstance(after, str):
                out.append(f"decision {did!r}: its after must name a line id")
            elif after.strip() and after not in line_ids:
                out.append(f"decision {did!r} is offered after line {after!r}, "
                           f"which this dialog does not declare")
    by_decision: dict[str, list[dict]] = {}
    for row in options or []:
        target = row.get("decision")
        if not isinstance(target, str) or not target.strip():
            out.append("an option does not say which decision it belongs to")
            continue
        if target not in decision_ids:
            out.append(f"option {row.get('id')!r} belongs to decision {target!r}, "
                       f"which this {noun} does not declare")
            continue
        by_decision.setdefault(target, []).append(row)
    for did in dict.fromkeys(decision_ids):
        rows = by_decision.get(did, [])
        if not rows:
            out.append(f"decision {did!r} offers no options — a decision needs at least two")
        elif len(rows) == 1:
            out.append(f"decision {did!r} offers only one option — a decision needs at least two")
        seen: set[str] = set()
        for row in rows:
            bad = _dialog_id_problem(row.get("id"), f"an option of decision {did!r}")
            if bad:
                out.append(bad)
                continue
            oid = row["id"]
            if oid in seen:
                out.append(f"option {oid!r} is listed twice under decision {did!r}")
            seen.add(oid)
            out += _option_extra_problems(row, did, oid, ui_ids)
    return out


def _beats_name_a_decision(data: dict) -> bool:
    """Whether any beat in the data names a decision — a scene carrying
    decision beats is judged on them even before its tables exist."""
    beats = data.get("beats")
    if not isinstance(beats, list):
        return False
    return any(isinstance(beat, dict) and isinstance(beat.get("decision"), str)
               and bool(beat["decision"].strip()) for beat in beats)


def _beat_carries_lines(beat: dict) -> bool:
    lines = beat.get("lines")
    if isinstance(lines, list):
        return any(isinstance(key, str) and bool(key.strip()) for key in lines)
    return isinstance(lines, str) and bool(lines.strip())


def _scene_beat_problems(data: dict) -> list[str]:
    """The scene rules over the beats table (docs/design/dialogue-choices.md,
    "Decisions in story scenes"), in plain words. A beat is identified by
    its place in the script — beats have no ids to name. The tables' own
    shape is _dialog_table_problems' to judge; here only well-formed
    decision ids count as declared."""
    out: list[str] = []
    rows = data.get("decisions")
    declared: list[str] = []
    if isinstance(rows, list):
        for row in rows:
            if (isinstance(row, dict)
                    and _dialog_id_problem(row.get("id"), "a decision") is None):
                declared.append(row["id"])
    declared = list(dict.fromkeys(declared))
    beats = data.get("beats")
    if not isinstance(beats, list):
        beats = []
    named: dict[str, list[int]] = {}
    for place, beat in enumerate(beats, start=1):
        if not isinstance(beat, dict):
            continue
        target = beat.get("decision")
        if not isinstance(target, str) or not target.strip():
            continue
        named.setdefault(target, []).append(place)
        if target not in declared:
            out.append(f"beat {place} names decision {target!r}, "
                       f"which this scene does not declare")
            continue
        if _beat_carries_lines(beat):
            out.append(f"beat {place} names decision {target!r} and also carries "
                       f"lines — a decision beat offers its options; it does not "
                       f"also speak")
    for did in declared:
        places = named.get(did, [])
        if not places:
            out.append(f"decision {did!r} is named by no beat — "
                       f"it would never be offered")
        elif len(places) > 1:
            where = ", ".join(str(p) for p in places[:-1]) + f" and {places[-1]}"
            out.append(f"decision {did!r} is named by beats {where} — a decision "
                       f"is one point in the script, so one beat names it")
    return out


def _option_extra_problems(row: dict, did: str, oid: str, ui_ids: set[str]) -> list[str]:
    """The authored shapes of an option's wording and extras. What the game
    does with them — what a check names, what a tag maps to — is not judged
    here, and neither is the wording's sense: only that it is words."""
    where = f"option {oid!r} of decision {did!r}"
    out: list[str] = []
    text = row.get("text")
    if text not in (None, "") and not isinstance(text, str):
        out.append(f"{where}: its text is not words — an option's text is the "
                   f"words the player reads, written as plain text")
    check = row.get("check")
    if check not in (None, "", {}):
        if not isinstance(check, dict):
            out.append(f"{where}: its skill check must name what is checked and a threshold")
        else:
            what = check.get("what")
            if not isinstance(what, str) or not what.strip():
                out.append(f"{where}: its skill check does not say what is checked")
            threshold = check.get("threshold")
            if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
                out.append(f"{where}: its skill check threshold must be a number")
    consequence = row.get("consequence")
    if consequence not in (None, ""):
        if not isinstance(consequence, str) or not _DIALOG_ID.fullmatch(consequence):
            out.append(f"{where}: consequence tag {consequence!r} is malformed — "
                       f"a tag is a short id (one lower-case word: letters, digits, - and _)")
    icon = row.get("icon")
    if icon not in (None, ""):
        if not isinstance(icon, str) or icon not in ui_ids:
            out.append(f"{where}: icon {icon!r} names no UI subject in this game")
    return out


# ---- subject references --------------------------------------------------------

def subject_reference_problems(store: Store) -> list[str]:
    """Plain-words problems with named subject references, for `dd check`.

    A field or table column of kind `subject` with an `of:` type list names
    another subject — the supplier pattern: a character's traits row names
    the customization or equipment that supplies a category, a projectile
    names its trail effect. Field validation only ever checked the value's
    shape (words), so a name pointing at nothing, or at a subject of the
    wrong type, passed silently and failed later, where the value is used.
    This sweep judges every such name as written: the subject exists, and
    its type is one of the column's `of:` types. A subject column without
    an `of:` list makes no promise about what it names, so it is not judged
    here; an empty value names nobody and is fine. A record's dialog data
    is not walked — `dialog_problems` judges it, option icons included —
    and neither are the `decisions` / `options` tables wherever a record
    carries them (a story scene's script included), for the same reason:
    their icons are dialog_problems' to report, once. Values whose shape
    is wrong are the write-time checks' to refuse; what cannot be judged
    here is skipped, as in the other sweeps.
    """
    by_id = {entry["id"]: entry.get("type") for entry in store.list_subjects()}
    out: list[str] = []
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        spec = store.game.types.get(doc.get("type") or "")
        if spec is None:
            continue
        prefix = f"{doc['type']}/{doc['id']}: "
        for step in spec.get("steps") or []:
            fields = [f for f in step.get("fields") or []
                      if f.get("key") not in ("decisions", "options")]
            if not fields or step["id"] == "dialog":
                continue
            data = ((doc.get("sections") or {}).get(step["id"]) or {}).get("data")
            if isinstance(data, dict):
                out += [prefix + p for p in _field_references(fields, data, step["id"], by_id)]
        for facet in spec.get("facets") or []:
            fields = [f for f in facet.get("fields") or []
                      if f.get("key") not in ("decisions", "options")]
            if not fields or facet["id"] == "dialog":
                continue
            data = (doc.get("facets") or {}).get(facet["id"])
            if isinstance(data, dict):
                out += [prefix + p for p in _field_references(fields, data, facet["id"], by_id)]
    return out


def referential_problems(store: Store) -> tuple[list[str], list[str]]:
    """Stored references whose target is gone, for `dd check` (issue #1954).

    The store's own references — the ones no field declares — rot in
    place: a record is deleted by hand, a kept file is cleared off disk,
    and every surface that trusted the reference meets a hole later.
    This sweep names each one as written, so the rot is found where it
    sits instead of where it is used:

    - a stored link whose target id is not in the store (the link fit
      leaves such links alone — existence is not a question of the
      game's declared relations, so no other sweep names them);
    - a `template_of` naming no subject in the store;
    - a picture approval whose `kept` file is not there (the kept path
      read against the game root, the way the dataset builder and the
      studio's stills read the registry).

    Pair records naming a missing subject are the pair fit's to name
    (it already does), and a link's missing `about` is the qualifier
    fit's — this sweep does not name either twice.

    Beside the problems, a note for each picture or video file sitting
    in a subject's own folder that no record names — named means the
    record's reference pool (its entries, its sample, its fills), its
    picture registry (each entry's file and kept copy), or one of its
    image fields names the path. The pool subfolder is the pool notes'
    to sweep and is left to them. A note, not a problem: the file may
    be a person's own art the record simply has not taken up yet.

    Records are read raw, as written, the way the other reference
    sweeps read them; a record that does not load is the load errors'
    to name and is skipped here.
    """
    from depthdriver.core import pictures as picreg

    by_id = {entry["id"]: entry for entry in store.list_subjects()}
    problems: list[str] = []
    notes: list[str] = []
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        prefix = f"{doc['type']}/{doc['id']}: "
        for link in doc.get("links") or []:
            if not isinstance(link, dict):
                continue
            target = link.get("id")
            if isinstance(target, str) and target and target not in by_id:
                problems.append(
                    f"{prefix}link {link.get('rel')!r} points at {target}, "
                    f"a subject that is not in the store — remove the link, "
                    f"or restore the subject")
        template = doc.get("template_of")
        if isinstance(template, str) and template and template not in by_id:
            problems.append(
                f"{prefix}was copied from {template}, a subject that is not "
                f"in the store — the copy stands, but its template is gone")
        for pic in picreg.registry(doc).values():
            if not isinstance(pic, dict):
                continue
            kept = pic.get("kept")
            # A kept path is read against the game root, the way the
            # dataset builder and the studio's stills read it.
            if isinstance(kept, str) and kept and not (store.game.root / kept).is_file():
                problems.append(
                    f"{prefix}an approval kept {kept}, a file that is not there")
        folder = store.lay.subjects / doc["type"] / doc["id"]
        if folder.is_dir():
            named = _named_art_paths(store, doc)
            pool_root = folder / POOL_DIR
            for path in sorted(folder.rglob("*")):
                if not path.is_file() or path.suffix.lower() not in REF_EXTS:
                    continue
                if path == pool_root or pool_root in path.parents:
                    continue
                if path.resolve() not in named:
                    notes.append(
                        f"{prefix}{path.relative_to(folder).as_posix()} sits in "
                        f"its folder but no record names it — add it or take it out")
    return problems, notes


def _named_art_paths(store: Store, doc: dict) -> set[Path]:
    """The files a record names for its own art, as resolved paths: its
    reference pool (entries, sample, fills) and its image fields' values
    — both read against the content folder, the way the pool and the
    image-field sweep read them — and its picture registry (each
    entry's file and kept copy), read against the game root, the way
    the dataset builder and the studio read the registry. The
    referential sweep's measure of "named" for the folder notes."""
    from depthdriver.core import pictures as picreg

    content_root = store.lay.subjects.parent
    named: set[Path] = set()

    def take(value: object, base: Path) -> None:
        if isinstance(value, str) and value:
            named.add((base / value).resolve())

    refs = doc.get("refs")
    if isinstance(refs, dict):
        for entry in refs.get("pool") or []:
            if isinstance(entry, dict):
                take(entry.get("path"), content_root)
        take(refs.get("sample"), content_root)
        for fill in refs.get("fills") or []:
            if isinstance(fill, dict):
                take(fill.get("path"), content_root)
    for pic in picreg.registry(doc).values():
        if isinstance(pic, dict):
            take(pic.get("file"), store.game.root)
            take(pic.get("kept"), store.game.root)
    spec = store.game.types.get(doc.get("type") or "")
    if spec is not None:
        for step in spec.get("steps") or []:
            fields = step.get("fields") or []
            data = ((doc.get("sections") or {}).get(step["id"]) or {}).get("data")
            if fields and isinstance(data, dict):
                for value in _field_image_names(fields, data):
                    take(value, content_root)
        for facet in spec.get("facets") or []:
            fields = facet.get("fields") or []
            data = (doc.get("facets") or {}).get(facet["id"])
            if fields and isinstance(data, dict):
                for value in _field_image_names(fields, data):
                    take(value, content_root)
    return named


def _field_image_names(fields: list[dict], data: dict) -> set[str]:
    """Image-field values in one container, walked the way
    `_value_images` walks shapes."""
    out: set[str] = set()
    specs = {f["key"]: f for f in fields if f.get("key")}
    for key, field in specs.items():
        if key in data:
            out |= _value_image_names(field, data[key])
    return out


def _value_image_names(field: dict, value: object) -> set[str]:
    kind = field.get("kind") or "text"
    if kind == "image":
        return {value} if isinstance(value, str) and value.strip() else set()
    if kind == "table" and isinstance(value, list):
        columns = {c["key"]: c for c in field.get("columns") or [] if c.get("key")}
        out: set[str] = set()
        for item in value:
            if not isinstance(item, dict):
                continue
            for key, col in columns.items():
                if key in item:
                    out |= _value_image_names(col, item[key])
        return out
    if kind == "group" and isinstance(value, dict):
        subs = {f["key"]: f for f in field.get("fields") or [] if f.get("key")}
        out = set()
        for key, sub in subs.items():
            if key in value:
                out |= _value_image_names(sub, value[key])
        return out
    return set()


def _field_references(fields: list[dict], data: dict, where: str,
                      by_id: dict[str, str | None]) -> list[str]:
    """Problems in one container's values, walked the way `check_value` walks shapes."""
    out: list[str] = []
    specs = {f["key"]: f for f in fields if f.get("key")}
    for key, field in specs.items():
        if key in data:
            out += _value_references(field, data[key], f"{where}.{key}", by_id)
    return out


def _value_references(field: dict, value: object, where: str,
                      by_id: dict[str, str | None]) -> list[str]:
    kind = field.get("kind") or "text"
    if kind == "subject":
        of = [t for t in field.get("of") or [] if isinstance(t, str)]
        if not of or not isinstance(value, str) or not value.strip():
            return []
        if value not in by_id:
            return [f"{where}: {value!r} names no subject in this game"]
        actual = by_id[value]
        if actual not in of:
            want = f"a {of[0]}" if len(of) == 1 else f"one of {' or '.join(of)}"
            return [f"{where}: {value!r} is a {actual}, not {want}"]
        return []
    if kind == "table" and isinstance(value, list):
        columns = {c["key"]: c for c in field.get("columns") or [] if c.get("key")}
        out: list[str] = []
        for i, item in enumerate(value):
            if not isinstance(item, dict):
                continue
            for key, col in columns.items():
                if key in item:
                    out += _value_references(col, item[key], f"{where} row {i + 1} {key}", by_id)
        return out
    if kind == "group" and isinstance(value, dict):
        subs = {f["key"]: f for f in field.get("fields") or [] if f.get("key")}
        out = []
        for key, sub in subs.items():
            if key in value:
                out += _value_references(sub, value[key], f"{where}.{key}", by_id)
        return out
    return []


# ---- image fields ------------------------------------------------------------

def image_field_problems(store: Store) -> list[str]:
    """Plain-words problems with image fields, for `dd check`.

    An image field names a picture in the game's content folder; a value
    naming a file that is not there is a problem — whatever reads the
    field would be handed a hole. The write path judges the value's shape
    (words that name a picture, never a path on one machine); existence is
    this sweep's work, the same division the reference pools keep. Facet
    fields and step section fields are judged, including image fields
    nested in groups and table columns. An empty value names no picture
    and is fine; a value whose shape is wrong is the write-time checks'
    to refuse, and is skipped here as in the other sweeps.
    """
    content_root = store.lay.subjects.parent
    out: list[str] = []
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        spec = store.game.types.get(doc.get("type") or "")
        if spec is None:
            continue
        prefix = f"{doc['type']}/{doc['id']}: "
        for step in spec.get("steps") or []:
            fields = step.get("fields") or []
            if not fields:
                continue
            data = ((doc.get("sections") or {}).get(step["id"]) or {}).get("data")
            if isinstance(data, dict):
                out += [prefix + p for p in _field_images(fields, data, step["id"], content_root)]
        for facet in spec.get("facets") or []:
            fields = facet.get("fields") or []
            if not fields:
                continue
            data = (doc.get("facets") or {}).get(facet["id"])
            if isinstance(data, dict):
                out += [prefix + p for p in _field_images(fields, data, facet["id"], content_root)]
    return out


def _field_images(fields: list[dict], data: dict, where: str,
                  content_root: Path) -> list[str]:
    """Missing-picture problems in one container's values, walked the way
    `check_value` walks shapes."""
    out: list[str] = []
    specs = {f["key"]: f for f in fields if f.get("key")}
    for key, field in specs.items():
        if key in data:
            out += _value_images(field, data[key], f"{where}.{key}", content_root)
    return out


def _value_images(field: dict, value: object, where: str,
                  content_root: Path) -> list[str]:
    kind = field.get("kind") or "text"
    if kind == "image":
        if not isinstance(value, str) or not value.strip():
            return []
        if _bad("image", value) is not None:
            return []  # the shape is the write path's to refuse
        if not (content_root / value).is_file():
            return [f"{where} names {value}, a picture that is not there"]
        return []
    if kind == "table" and isinstance(value, list):
        columns = {c["key"]: c for c in field.get("columns") or [] if c.get("key")}
        out: list[str] = []
        for i, item in enumerate(value):
            if not isinstance(item, dict):
                continue
            for key, col in columns.items():
                if key in item:
                    out += _value_images(col, item[key], f"{where} row {i + 1} {key}", content_root)
        return out
    if kind == "group" and isinstance(value, dict):
        subs = {f["key"]: f for f in field.get("fields") or [] if f.get("key")}
        out = []
        for key, sub in subs.items():
            if key in value:
                out += _value_images(sub, value[key], f"{where}.{key}", content_root)
        return out
    return []
