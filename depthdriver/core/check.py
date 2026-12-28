"""One `dd check`, shared by the CLI and the MCP server.

`run_check` is the whole composition `dd check` prints: the game's own
problems, the catalogs validated, the recipe ops, the relations file, the
streams file, the subject records (each validated against the
published subject schema, their chain edits swept, authored
dialog decisions, their named subject references, their referential
integrity, mirrored links, stored links swept against the relation
declarations and the data export), the files store's index swept
against its record files, and the marks file.
It returns the result as data (counts, problems, notes, ok) with
the entries in print order, so the CLI prints from it and the MCP `check`
tool returns it — neither holds its own copy of the composition.
"""
from __future__ import annotations

from depthdriver import NAME
from depthdriver.config import uses as uses_mod
from depthdriver.config.schema import validate
from depthdriver import shipcatalog as catalog
from depthdriver.core import chain
from depthdriver.core.migrations import pending_upgrades
from depthdriver.typedrift import type_drift
from depthdriver.notproven import CHECK_NOT_PROVEN, not_proven
from depthdriver.status import Status
from depthdriver.core.store import Layout, Store
from depthdriver.core.subjectschema import subject_schema_problems
from depthdriver.data import (condition_key_notes, dialog_problems, export_problems,
                              find_mirrored_links,
                              image_field_problems, known_relations, load_relations,
                              load_streams, marker_home_problems, ref_pool_notes,
                              ref_pool_problems,
                              ref_primary_notes, referential_problems,
                              stored_link_fit, stored_pair_fit,
                              stored_qualifier_fit,
                              subject_reference_problems)
from depthdriver.data.progression import load_progression, progression_problems
from depthdriver.catalog import bricks as bricks_mod
from depthdriver.catalog import scenarios as scenarios_mod
from depthdriver.style import derivations as derivations_mod
from depthdriver.style import packs as packs_mod


def catalog_problems() -> list[str]:
    """Problems in the shipped action and workflow catalogs, as the files
    declare them. The schema const is the file's own line (issue #1418)."""
    out: list[str] = []
    for name in ("actions", "workflows"):
        out += validate(catalog.read_catalog(name), name, f"{NAME} {name} catalog")
    return out


def workflow_node_problems() -> list[str]:
    """Every non-core node class in a saved workflow must be declared in
    that workflow's catalog `nodes:` (issue #1747). Core is the trimmed
    snapshot's word (catalog.core_object_info): a class in neither the
    snapshot nor the workflow's declared packs is a class a fresh machine
    discovers only when ComfyUI refuses the prompt. A workflow file that
    cannot be read is the other guards' problem, not this one's."""
    from depthdriver import shared
    from depthdriver.comfy import workflows as W

    core = catalog.core_object_info()
    out: list[str] = []
    for w in catalog.workflows():
        if not w.get("file"):
            continue
        path = shared("workflows") / w["file"]
        if not path.is_file():
            continue
        try:
            ui = W.load(path)
        except (W.WorkflowError, ValueError, OSError):
            continue
        declared = catalog.declared_node_classes(w)
        for cls in sorted({str(n.get("type")) for n in ui.get("nodes") or [] if n.get("type")}):
            if cls not in core and cls not in declared:
                out.append(f"workflow {w['id']}: node class {cls} is not a ComfyUI core class, "
                           f"and no pack in the workflow's catalog nodes: declares it — "
                           f"declare the pack that provides it")
    return out


def check_ops(game) -> tuple[list[str], list[str]]:
    """Problems and notes in recipe `ops`, `prepare` lists and filter presets."""
    from depthdriver import ops as dd_ops
    notes: list[str] = []
    found = dd_ops.available_ops(game, None, notes)
    out = dd_ops.check_game(game, found)
    for aid, spec in catalog.actions().items():
        out += [f"actions catalog: action {aid} uses unknown op {o!r}"
                for o in spec.get("ops") or [] if o not in dd_ops.builtin_ops()]
    return out, notes


def subject_chain_problems(store: Store) -> list[str]:
    """Every subject's own chain edits, swept (Store validation only runs on save):
    edits that no longer fit the type, and cable problems in the subject's own
    chain, each named with its subject. Records are read as written, so a subject
    whose edits are broken is named here even though it cannot be loaded."""
    out: list[str] = []
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        if doc.get("type") not in store.game.types or not isinstance(doc.get("chain"), dict):
            continue
        edits = doc["chain"].get("edits")
        if edits is None:
            continue
        for p in chain.validate_subject_chain(store.game, doc["type"], edits):
            out.append(f"{doc['type']}/{doc['id']}: {p}")
    return out


def recipe_tag_problems(game) -> list[str]:
    """Tag-pool names in recipe prompts that name a relation the game does not declare.

    Only checked when the game declares its relations: with no `relations.yaml` the links
    are untyped and any name may match a stored link. A declared game naming an unknown
    relation in a recipe has a spelling mistake, and composing that prompt would refuse."""
    from depthdriver.style.compose import tag_refs

    try:
        known = known_relations(game)
    except ValueError:
        return []  # the relations file itself is reported by run_check's own load
    if known is None:
        return []
    out: list[str] = []
    for key, recipe in sorted(game.recipes.items()):
        for field in ("prompt", "negative"):
            for rel in tag_refs(recipe.get(field)):
                if rel is not None and rel not in known:
                    out.append(f"recipe {key}: {field} names tags from a relation called {rel!r}, "
                               f"but the game has no relation with that name")
    return out


def packet_duplication_problems(game) -> list[str]:
    """Duplicated material in the packets the game's recipes compose (issue #2777).

    Each recipe is composed bare — the packet a run carrying no subject
    words would send — and its text read on the entry grammar composition
    judges by (`duplicated_entries`): an entry standing more than once in
    one string, or a block of entries repeating as a block, is named in
    plain words. A recipe that will not compose bare is another check's
    problem, not this one's."""
    from depthdriver.style.compose import compose, duplicated_entries

    def times(count: int) -> str:
        return "twice" if count == 2 else f"{count} times"

    out: list[str] = []
    for key in sorted(game.recipes):
        type_id, _, step = key.partition("/")
        if not step:
            continue
        try:
            packet = compose(game, type_id, step)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        for field in ("prompt", "negative"):
            found = duplicated_entries(packet.get(field))
            for term in found.get("terms", []):
                out.append(f"recipe {key}: the composed {field} carries "
                           f"'{term['entry']}' {times(term['count'])}")
            for block in found.get("blocks", []):
                out.append(f"recipe {key}: the composed {field} carries the block "
                           f"'{', '.join(block['entries'])}' {times(block['count'])}")
    return out


def run_check(game, how: str = "") -> dict:
    """Validate the game and its catalogs; the same result `dd check` prints."""
    entries: list[dict] = []

    def problem(text: object) -> None:
        entries.append({"kind": "problem", "text": str(text)})

    def note(text: object) -> None:
        entries.append({"kind": "note", "text": str(text)})

    for p in game.problems:
        problem(p)
    # Warnings are notes, not problems: a palette-snapping pack on a game
    # with no palette has its snap step skipped, and the user is warned in
    # plain words here and where the pack is chosen (issue #1933).
    warnings = list(getattr(game, "warnings", []) or [])
    for w in packs_mod.missing_palette_warnings(getattr(game, "pack", None), game):
        if w not in warnings:
            warnings.append(w)
    # The pack-overlap flag rides the same way (issue #1905): a pack step
    # whose kind a type already has — both steps stand, and the user is told.
    for w in packs_mod.overlap_warnings(getattr(game, "pack", None), game):
        if w not in warnings:
            warnings.append(w)
    for w in warnings:
        note(w)
    for p in chain.check_chains(game):
        problem(p)
    for b in packs_mod.list_packs(game.root)["broken"]:
        problem(f"{b['path']}: {b['problem']}")
    for b in derivations_mod.list_derivations(game.root)["broken"]:
        problem(f"{b['path']}: {b['problem']}")
    for b in bricks_mod.list_bricks(game.root)["broken"]:
        # A game brick that will not load is named here once: an include of
        # it already carries the same words in game.problems above.
        if b["path"].startswith("depthdriver/bricks/") and not any(b["problem"] in e["text"] for e in entries):
            problem(f"{b['path']}: {b['problem']}")
    for p in scenarios_mod.check_problems(game):
        problem(p)
    for p in catalog_problems():
        problem(p)
    # The [uses] mapping guard (issue #1779): every workflow kind the
    # catalog carries stands gated in the mapping file, so a new kind
    # cannot ship ungated past setup and doctor.
    for p in uses_mod.mapping_problems():
        problem(p)
    # The shared node-pack registry against the catalog's declarations
    # (what a machine has installed is `dd nodes status`'s business).
    from depthdriver.nodes.registry import registry_problems

    for p in registry_problems():
        problem(p)
    from depthdriver.comfy.pairs import workflow_pair_problems
    from depthdriver.comfy.variants import workflow_loader_problems, workflow_variant_problems

    for p in workflow_variant_problems():
        problem(p)
    for p in workflow_loader_problems():
        problem(p)
    for p in workflow_pair_problems():
        problem(p)
    for p in workflow_node_problems():
        problem(p)
    ops_problems, ops_notes = check_ops(game)
    for n in ops_notes:
        note(n)
    for p in ops_problems:
        problem(p)
    try:
        load_relations(game)
    except ValueError as exc:
        problem(exc)
    try:
        load_progression(game)
    except ValueError as exc:
        problem(exc)
    try:
        load_streams(game)
    except ValueError as exc:
        problem(exc)
    for p in recipe_tag_problems(game):
        problem(p)
    # Duplicated material in a composed packet is a naming, not a
    # breakage (issue #2777): the packet stands and sends as composed,
    # the way a cross-register term stands — so the duplication check's
    # namings ride as notes beside the warnings, where a problem would
    # refuse games whose recipes restate the lock's words, the shipped
    # template's own among them (its count stands as the check's first
    # finding, on the landing record).
    for p in packet_duplication_problems(game):
        note(p)
    try:
        store = Store(game, Layout.real(game))

        # Each store sweep under its own guard (issue #1897): a sweep
        # that refuses contributes its refusal once — never a second
        # printing of a problem already standing — and the sweeps after
        # it still run, where one shared guard let a single refusal skip
        # the rest and, for a problem an earlier pass had named, print
        # it twice.
        def refusal(exc: ValueError) -> None:
            text = str(exc)
            if not any(e["kind"] == "problem" and e["text"] == text for e in entries):
                problem(text)

        def sweep(fn, *args) -> list:
            try:
                return fn(*args)
            except ValueError as exc:
                refusal(exc)
                return []

        def sweep_pair(fn, *args) -> tuple[list, list]:
            try:
                return fn(*args)
            except ValueError as exc:
                refusal(exc)
                return [], []

        # One pass over the records for all fifteen sweeps (issue #1960):
        # the snapshot reads each record once and every sweep reads
        # from it, where each sweep used to read the whole store again.
        with store.snapshot():
            # The files store's index against its record files (issue
            # #1957): every sweep below reads through the index, so its
            # disagreements are named first, before they can colour
            # another sweep's read. The sweep reads the backend's files
            # directly, not the snapshot — the index is what it judges.
            for p in sweep(store.index_problems):
                problem(p)
            for p in sweep(progression_problems, store):
                problem(p)
            for p in sweep(dialog_problems, store):
                problem(p)
            for p in sweep(marker_home_problems, store):
                problem(p)
            # Content condition keys (#2121): a key naming no declared
            # condition is the game's own and legal, and a declared key
            # is exact — but a key one letter from a declared condition
            # is that condition mistyped, and silence would leave the
            # content unable to ever fire on it. A note, not a problem.
            for n in sweep(condition_key_notes, store):
                note(n)
            for p in sweep(subject_reference_problems, store):
                problem(p)
            # Referential integrity (#1954): the store's own references —
            # a stored link's target, a copy's template, an approval's kept
            # file — named when the thing they point at is gone; a file in a
            # subject's folder no record names is a note.
            ref_problems, ref_notes = sweep_pair(referential_problems, store)
            for p in ref_problems:
                problem(p)
            for n in ref_notes:
                note(n)
            # Reference pools (#737): an entry naming a file that is not there
            # is a problem; a picture in a pool folder no entry names is a note.
            for p in sweep(ref_pool_problems, store):
                problem(p)
            for n in sweep(ref_pool_notes, store):
                note(n)
            # Primary references (#1245): a subject with refs but none seated
            # in the identity family is pool-only — a note here, at filing
            # time, instead of a surprise at generation time.
            for n in sweep(ref_primary_notes, store):
                note(n)
            # Image fields: the write path judges the value's shape (words
            # that name a picture); a named picture that is not there is this
            # sweep's problem, the same division as the pools above.
            for p in sweep(image_field_problems, store):
                problem(p)
            for p in sweep(subject_chain_problems, store):
                problem(p)
            for p in sweep(subject_schema_problems, store):
                problem(p)
            # The relations file itself is reported by the load above;
            # the guard's dedupe keeps its refusal there from printing
            # a second time here (issue #1897).
            mirrored = sweep(find_mirrored_links, store)
            for pair in mirrored:
                problem(f"{pair['drop']} holds a mirrored copy of the {pair['rel']} link "
                        f"from {pair['keep']} — run dd migrate")
            fit_problems, fit_notes = sweep_pair(stored_link_fit, store)
            for p in fit_problems:
                problem(p)
            for n in fit_notes:
                note(n)
            # Pair records (#838): the sweep's pair-record pass — shape,
            # vocabulary, and the contradiction rule (a record beside a link
            # asserting the pair names both; neither is trumped).
            pair_problems, pair_notes = sweep_pair(stored_pair_fit, store)
            for p in pair_problems:
                problem(p)
            for n in pair_notes:
                note(n)
            # Link qualifiers (#839): the sweep's qualifier pass — a stored
            # link's `about` naming a missing subject or one of the link's
            # own ends is a problem; aboutness is well-formed or it isn't.
            qualifier_problems, qualifier_notes = sweep_pair(stored_qualifier_fit, store)
            for p in qualifier_problems:
                problem(p)
            for n in qualifier_notes:
                note(n)
            for p in sweep(export_problems, store):
                problem(p)
            # Per-subject exports (#1955): a sent subject edited since its
            # send is out of date on the surfaces that present the send —
            # the document the game reads and the export index row.
            for p in sweep(store.stale_export_problems):
                problem(p)
        # Schema upgrades (#1948): check offers, never applies. A pending
        # upgrade is a note naming the run that applies it; a document the
        # registry refuses (newer than this build knows, or no upgrade
        # path) is a problem in the refusal's own words.
        pending, refusals, _mig_warnings = pending_upgrades(game, store)
        for p in pending:
            note(f"schema upgrade waiting: {p.doc.label} is at dd.{p.doc.kind}/{p.doc.version}; "
                 f"dd migrate upgrades it to dd.{p.doc.kind}/{p.target} "
                 f"(dd migrate --dry-run lists the steps) — dd check never applies upgrades")
        for r in refusals:
            problem(r)
        # Type-copy drift (#2893): a game's copies are its own, so a
        # copy fallen behind the shipped starter template is a note,
        # never a problem — but it is named, because a check that
        # judges a game against its own copies alone leaves the
        # staleness silent. Check offers, never rewrites.
        for row in type_drift(game)["rows"]:
            if row["drift"]:
                note(f"type drift: types/{row['type']}.yaml has fallen behind the shipped "
                     f"starter template — {len(row['drift'])} declaration(s) it does not "
                     f"carry, the first: {row['drift'][0]} (dd types-drift names them all) "
                     f"— dd check never rewrites a type copy")
    except ValueError as exc:
        problem(exc)
    status = Status(game, Store(game, Layout.real(game)))
    try:
        marks = status.load()
    except ValueError as exc:
        marks = {}
        problem(exc)
    for scope in ("workflows", "actions", "steps", "kinds", "instances"):
        for key in marks.get(scope, {}):
            try:
                status.check_key(scope, key)
            except ValueError as exc:  # a renamed step or action leaves a stale mark behind
                note(f"marks {scope} {key}: {exc}")
    for key, row in marks.get("actions", {}).items():
        if len(key.split("/")) == 3 and key.split("/")[2] == "pixel" and row.get("state"):
            note(f"marks actions {key}: this mark moved to kinds/pixelate — run dd migrate")
    problems = [e["text"] for e in entries if e["kind"] == "problem"]
    notes = [e["text"] for e in entries if e["kind"] == "note"]
    return {"game": game.name, "root": str(game.root), "found_by": how,
            "counts": {"types": len(game.type_ids()), "recipes": len(game.recipes),
                       "roles": len(game.checks.get("roles") or {})},
            "problems": problems, "notes": notes, "entries": entries,
            "notProven": not_proven(CHECK_NOT_PROVEN),
            "ok": not problems}
