"""One `dd check`, shared by the CLI and the MCP server.

`run_check` is the whole composition `dd check` prints: the game's own
problems, the catalogs validated, the recipe ops, the relations file, the
subject records (mirrored links and the data export) and the marks file.
It returns the result as data (counts, problems, notes, ok) with
the entries in print order, so the CLI prints from it and the MCP `check`
tool returns it — neither holds its own copy of the composition.
"""
from __future__ import annotations

from depthdriver import NAME
from depthdriver.config.schema import validate
from depthdriver.core import buildlist, catalog, chain
from depthdriver.core.status import Status
from depthdriver.core.store import Layout, Store
from depthdriver.data import export_problems, find_mirrored_links, load_relations
from depthdriver.style import packs as packs_mod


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


def run_check(game, how: str = "") -> dict:
    """Validate the game and its catalogs; the same result `dd check` prints."""
    entries: list[dict] = []

    def problem(text: object) -> None:
        entries.append({"kind": "problem", "text": str(text)})

    def note(text: object) -> None:
        entries.append({"kind": "note", "text": str(text)})

    for p in game.problems:
        problem(p)
    for p in chain.check_chains(game):
        problem(p)
    for b in packs_mod.list_packs(game.root)["broken"]:
        problem(f"{b['path']}: {b['problem']}")
    for name, doc in (("actions", {"schema": "dd.actions/1", "actions": catalog.actions()}),
                      ("workflows", {"schema": "dd.workflows/1", "workflows": catalog.workflows()}),
                      ("spec", buildlist.spec())):
        for p in validate(doc, name, f"{NAME} {name} catalog"):
            problem(p)
    for p in buildlist.spec_problems():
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
        store = Store(game, Layout.real(game))
        for pair in find_mirrored_links(store):
            problem(f"{pair['drop']} holds a mirrored copy of the {pair['rel']} link "
                    f"from {pair['keep']} — run dd migrate")
        for p in export_problems(store):
            problem(p)
    except ValueError as exc:
        problem(exc)
    status_file = Layout.real(game).status
    try:
        marks = Status(game, status_file).load()
    except ValueError as exc:
        marks = {}
        problem(exc)
    for scope in ("workflows", "actions", "steps", "kinds", "instances"):
        for key in marks.get(scope, {}):
            try:
                Status(game, status_file).check_key(scope, key)
            except ValueError as exc:  # a renamed step or action leaves a stale mark behind
                note(f"status.json {scope} {key}: {exc}")
    for key, row in marks.get("actions", {}).items():
        if len(key.split("/")) == 3 and key.split("/")[2] == "pixel" and row.get("state"):
            note(f"status.json actions {key}: this mark moved to kinds/pixelate — run dd migrate")
    problems = [e["text"] for e in entries if e["kind"] == "problem"]
    notes = [e["text"] for e in entries if e["kind"] == "note"]
    return {"game": game.name, "root": str(game.root), "found_by": how,
            "counts": {"types": len(game.type_ids()), "recipes": len(game.recipes),
                       "roles": len(game.checks.get("roles") or {})},
            "problems": problems, "notes": notes, "entries": entries,
            "ok": not problems}
