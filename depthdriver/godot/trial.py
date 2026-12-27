"""The trial path: DepthDriver inside a game that is not built on it.

`dd godot testbed` places the testbed in a Godot project; the trial
goes one step further for a person who has not adopted DepthDriver
at all. `dd godot trial --into <project>` builds ONE folder in the
project (dd_trial/ by default) holding everything the trial needs:

- the testbed, placed by its own setup step (deliver.py);
- the trial kit — a pre-wired scene that stages the trial subjects
  and assembles the paperdoll, plus a headless check scene;
- a small, real DepthDriver game (game/) with a handful of generic
  subjects whose practice pictures are drawn by the step
  (trial_art.py), already approved and exported;
- the export of that game, and its art laid out the way the
  testbed reads it (art/<type>/<id>/front.png, layer-<slot>.png).

Nothing lands outside that folder: the host project gets no
DepthDriver store, no types, no config of its own, and removing
the trial is deleting the folder. The trial game is a genuine DD
game in miniature, so the loop a person tries is the real one:
open the studio on game/, change something, re-run this command
(the export and art refresh; a finished game itself is never
rebuilt), run the scene again.

Re-running is careful the way the testbed step is: placed files
are hash-tracked (two manifests — the testbed's and the kit's),
hand edits are refused rather than overwritten, and a finished
trial game is left exactly as its owner left it. A build writes
its completion record (game/.dd-trial-game.json) only as its last
step, so a build that died partway — config copied, cast half
created — is told apart from a finished game: the next run names
the unfinished game in its notes, removes it, and builds again.
That removal is the one case where a game folder is replaced.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from depthdriver import CONFIG_NAME, PKG_DIR
from depthdriver.godot import deliver as _deliver

TRIAL_SOURCE = PKG_DIR / "godot" / "trial"
DEFAULT_DEST = "dd_trial"
GAME_NAME = "DepthDriver Trial"
TRIAL_TYPES = ["character", "customization", "enemy"]
KIT_MANIFEST = ".dd-trial.json"
KIT_SCHEMA = "dd.trial-kit/1"
GAME_MARKER = ".dd-trial-game.json"
GAME_MARKER_SCHEMA = "dd.trial-game/1"
TRIAL_JSON = "trial.json"
TRIAL_SCHEMA = "dd.trial/1"

# The trial cast: generic subjects in the sample's shapes (a hero,
# two worn pieces, a slime), so the stage and the paperdoll both
# have something to show the moment the folder lands. "step" is the
# step each subject's picture belongs to in its type's flow;
# "steps_done" are the steps the builder genuinely completes.
CAST = [
    {"id": "trial-hero", "type": "character", "name": "Trial Hero", "step": "portrait",
     "steps_done": ["details", "portrait"],
     "summary": "The trial's hero: a plain figure to stand on the stage and wear the pieces."},
    {"id": "trial-red-hair", "type": "customization", "name": "Trial Red Hair", "step": "details",
     "steps_done": ["details"], "slot": "hair",
     "summary": "A hair piece for the hero's paperdoll, drawn full-canvas as layer art."},
    {"id": "trial-cape", "type": "customization", "name": "Trial Cape", "step": "details",
     "steps_done": ["details"], "slot": "cape",
     "summary": "A cape piece for the hero's paperdoll, drawn full-canvas as layer art."},
    {"id": "trial-slime", "type": "enemy", "name": "Trial Slime", "step": "model",
     "steps_done": ["details"],
     "summary": "The trial's enemy: a plain slime to stand on the stage.",
     "stats": {"hp": 3}},
]
HERO_ID = "trial-hero"
PAPERDOLL = [{"slot": "cape", "layer": -1, "x": 0, "y": 2, "scale": 1, "rotation": 0},
             {"slot": "hair", "layer": 2, "x": 0, "y": -4, "scale": 1, "rotation": 0}]


def _choices() -> dict[str, str]:
    return {c["slot"]: c["id"] for c in CAST if c.get("slot")}


def _init_game(game_dir: Path) -> None:
    """Copy the starter template into game_dir the way `dd init` does,
    limited to the trial's types, with the game's name set."""
    from depthdriver.setup.paths import TEMPLATE_DIR

    types = list(TRIAL_TYPES)
    for src in sorted(TEMPLATE_DIR.rglob("*")):
        if src.is_dir():
            continue
        rel = src.relative_to(TEMPLATE_DIR)
        if rel.parts[:2] == ("depthdriver", "types") and src.stem not in types:
            continue
        if rel.parts[:2] == ("depthdriver", "recipes") and rel.parts[2] not in types:
            continue
        out = game_dir / rel
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        text = src.read_text(encoding="utf-8")
        if rel.as_posix() == CONFIG_NAME:
            text = text.replace("{name}", GAME_NAME)
            text = re.sub(r"^order = .*$", "order = " + json.dumps(types),
                          text, count=1, flags=re.M)
            # Drop the style sections of types this init did not pick,
            # whatever their shape (the same rule as `dd init`).
            text = re.sub(r"\[style\.types\.([a-z0-9_-]+)\]\n(?:(?:[a-z_]+ = .*|#.*)\n)+\n",
                          lambda m: m.group(0) if m.group(1) in types else "", text)
        out.write_text(text, encoding="utf-8")
    _trim_relations(game_dir, types)


def _trim_relations(game_dir: Path, types: list[str]) -> None:
    """Drop copied relations that name types the trial did not pick.

    A subset init copies the template's relations.yaml whole (the
    standing wart `dd init` has too), and a relation naming an absent
    type is a check problem — the trial promises a game that checks
    clean, so its relations are filtered to the picked types. With
    the trial's types none of the template's relations survive; the
    file is rewritten with the reason on it, in the template's own
    flow style.
    """
    from depthdriver import yamlio

    path = game_dir / "depthdriver" / "relations.yaml"
    if not path.is_file():
        return
    doc = yamlio.load(path)
    relations = doc.get("relations") if isinstance(doc, dict) else None
    if not isinstance(relations, list):
        return
    picked = set(types)
    kept = [r for r in relations if isinstance(r, dict)
            and set(r.get("from") or []) <= picked and set(r.get("to") or []) <= picked]
    if len(kept) == len(relations):
        return
    lines = ["# Typed links for this game. A link is stored once, on the `from` record; "
             "the inverse is computed when reading.",
             "# The trial's relations were trimmed to its types when the trial was built: "
             "the starter template's",
             "# relations name types the trial did not pick, and a relation naming an absent "
             "type is a check problem.",
             "# Add relations here as the game grows; `dd check` validates this file.",
             "schema: dd.relations/1"]
    if not kept:
        lines.append("relations: []")
    else:
        lines.append("relations:")
        for r in kept:
            lines.append("- {id: %s, from: [%s], to: [%s], inverse: %s}"
                         % (r["id"], ", ".join(r.get("from") or []),
                            ", ".join(r.get("to") or []), r.get("inverse", "")))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_game(game_dir: Path) -> list[str]:
    """Create the trial game and its cast; returns the subject ids."""
    from depthdriver.config.load import load_game
    from depthdriver.core.store import Layout, Store
    from depthdriver.grammar import now
    from depthdriver.data import write_data_export
    from depthdriver.godot import trial_art

    _init_game(game_dir)
    game = load_game(game_dir)
    if game.problems:
        raise ValueError("the trial game does not load: " + "; ".join(game.problems))
    store = Store(game, Layout.real(game))
    stamp = now()
    try:
        for spec in CAST:
            doc = store.create(spec["type"], spec["name"], spec["id"])
            doc["sections"]["details"]["data"] = {"summary": spec["summary"]}
            if spec["id"] == HERO_ID:
                doc["sections"]["equipment"]["data"] = {"paperdoll": [dict(r) for r in PAPERDOLL]}
            if spec.get("stats"):
                doc["sections"]["stats"]["data"] = dict(spec["stats"])
            folder = store.lay.subjects / spec["type"] / spec["id"]
            folder.mkdir(parents=True, exist_ok=True)
            png = folder / "front.png"
            png.write_bytes(trial_art.PICTURES[spec["id"]])
            rel = png.resolve().relative_to(game.root.resolve()).as_posix()
            doc["studio"] = {
                "schema": "dd.studio/1",
                "history": [{"job": "godot-trial", "cmd": "trial", "at": stamp, "status": "done"}],
                "steps": {s: {"done_at": stamp} for s in spec["steps_done"]},
                "overrides": {},
            }
            from depthdriver.core import pictures as picreg

            picreg.add_picture(doc, {"file": rel, "cmd": "trial", "job": "godot-trial",
                                     "at": stamp, "simulated": False, "step": spec["step"],
                                     "kind": "still", "state": "approved", "kept": rel,
                                     "args": {"trial": True}})
            store.save(doc, propagate=False)
        store.export_many([spec["id"] for spec in CAST])
        write_data_export(store)
    finally:
        store.close()
    ids = [c["id"] for c in CAST]
    # The completion record goes in last, once the whole cast exists
    # and is exported: its absence is how a later run knows a build
    # died partway (the config alone proves nothing — _init_game
    # copies it before a single subject is created).
    (game_dir / GAME_MARKER).write_text(
        json.dumps({"schema": GAME_MARKER_SCHEMA, "subjects": ids}, indent=1, sort_keys=True) + "\n",
        encoding="utf-8")
    return ids


def _game_state(game_dir: Path) -> tuple[str, str]:
    """Classify the trial game folder: ("built", ""), ("absent", "")
    or ("partial", why). "Built" needs the completion record a
    finished build leaves; a game folder holding the config but no
    record is either a build that died partway or one finished by an
    older DepthDriver that wrote no record. The cast separates them:
    a whole cast is adopted (the record is written; the game itself
    is untouched), anything less is a partial build.
    """
    if (game_dir / GAME_MARKER).is_file():
        return "built", ""
    if not (game_dir / CONFIG_NAME).is_file():
        return "absent", ""
    from depthdriver.config.load import load_game
    from depthdriver.core.store import Layout, Store

    game = load_game(game_dir)
    if game.problems:
        return "partial", "it does not load: " + "; ".join(game.problems)
    store = Store(game, Layout.real(game))
    try:
        present = {row["id"] for row in store.list_subjects()}
    finally:
        store.close()
    missing = [c["id"] for c in CAST if c["id"] not in present]
    if missing:
        return "partial", "subjects were never created: " + ", ".join(missing)
    ids = [c["id"] for c in CAST]
    (game_dir / GAME_MARKER).write_text(
        json.dumps({"schema": GAME_MARKER_SCHEMA, "subjects": ids}, indent=1, sort_keys=True) + "\n",
        encoding="utf-8")
    return "built", ""


def _approved_picture(game, doc: dict) -> Path | None:
    """The file of a subject's newest approved picture, or None."""
    from depthdriver.core import pictures as picreg

    best: tuple[str, Path] | None = None
    for entry in picreg.registry(doc).values():
        if not isinstance(entry, dict):
            continue
        standing = picreg.picture_file(entry)
        if entry.get("state") == "approved" and standing:
            cand = (str(entry.get("at") or ""), game.root / str(standing))
            if best is None or cand[0] >= best[0]:
                best = cand
    return best[1] if best else None


def _refresh(game_dir: Path, dest: Path) -> dict:
    """Re-export the trial game's subjects and re-lay their art under
    dest/art/. The game itself is never touched beyond its export —
    this is the loop after a studio session. A subject that will not
    export (a redo flag, say) is noted and keeps its last export."""
    from depthdriver.config.load import load_game
    from depthdriver.core.store import Layout, Store
    from depthdriver.data import write_data_export

    game = load_game(game_dir)
    if game.problems:
        raise ValueError("the trial game does not load: " + "; ".join(game.problems))
    store = Store(game, Layout.real(game))
    out: dict = {"subjects": [], "art": [], "notes": []}
    try:
        # The batch export refuses whole if any subject refuses, so the
        # redo-flagged subjects — the ones this loop exists to skip with
        # a note — are partitioned out first, with the same note the
        # per-subject refusal used to produce.
        ready = []
        for row in store.list_subjects():
            sid = row["id"]
            hard = list(store.load(sid)["dirty"]["hard"])
            if hard:
                out["notes"].append(
                    f"{sid}: not re-exported (needs a redo before export: {', '.join(hard)}); "
                    "its last export stands")
                continue
            ready.append(sid)
        if ready:
            store.export_many(ready)
        out["subjects"] = ready
        try:
            write_data_export(store)
        except ValueError as exc:
            out["notes"].append(f"the data export was not rewritten ({exc})")
        art_root = dest / "art"
        types: dict[str, str] = {}
        for sid in out["subjects"]:
            doc = store.load(sid)
            types[sid] = doc["type"]
            src = _approved_picture(game, doc)
            if src is None or not src.is_file():
                out["notes"].append(f"{sid}: no approved picture to lay out as art yet")
                continue
            target = art_root / doc["type"] / sid / "front.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy_picture(src, target)
            out["art"].append(target.relative_to(dest).as_posix())
        trial_doc = _read_trial_json(dest)
        for slot, piece_id in (trial_doc.get("choices") or {}).items():
            front = art_root / (types.get(piece_id) or "") / piece_id / "front.png"
            if not front.is_file():
                continue
            layer = front.with_name(f"layer-{slot}.png")
            layer.write_bytes(front.read_bytes())
            out["art"].append(layer.relative_to(dest).as_posix())
    finally:
        store.close()
    return out


def _copy_picture(src: Path, target: Path) -> None:
    try:
        from PIL import Image

        with Image.open(src) as im:
            im.convert("RGBA").save(target)
    except Exception:
        target.write_bytes(src.read_bytes())


def _read_trial_json(dest: Path) -> dict:
    path = dest / TRIAL_JSON
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _write_trial_json(dest: Path, subject_ids: list[str]) -> None:
    # "subjects" is the cast the trial was built with: the headless
    # check compares the export against it, so a partial cast cannot
    # pass as a whole one (issue #1499). It is the kit's CAST, not
    # whatever the game holds today — subjects the owner adds later
    # are theirs, and the check only insists the built cast is all
    # still there. (The design call the issue asked to record:
    # trial.json carries the cast rather than the check reading the
    # game's completion record — that record's job is build-state
    # detection, and trial.json is already the kit's contract with
    # the placed scenes.)
    doc = {"schema": TRIAL_SCHEMA, "hero": HERO_ID,
           "subjects": [c["id"] for c in CAST],
           "choices": {s: p for s, p in _choices().items() if p in subject_ids}}
    (dest / TRIAL_JSON).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8")


def build_trial(into: Path, dest_name: str = DEFAULT_DEST, *, link: bool = False,
                force: bool = False) -> dict:
    """Build (or refresh) the trial in <into>/<dest_name> and report.

    The report groups: testbed and kit (the two deliver reports),
    game_built (True only when this run created the trial game),
    subjects (the ids exported by the refresh), art (the art files
    laid out, trial-relative), notes, refused (both steps' refusals
    together) and ok (False when anything was refused).
    """
    into = Path(into)
    if not into.is_dir():
        raise ValueError(f"no such folder: {into} — give the Godot project's folder")
    dest = into / dest_name
    testbed = _deliver.deliver(into, dest_name, link=link, force=force)
    kit = _deliver.deliver(into, dest_name, link=link, force=force, source=TRIAL_SOURCE,
                           manifest_name=KIT_MANIFEST, manifest_schema=KIT_SCHEMA,
                           name="the trial kit")
    game_dir = dest / "game"
    built = False
    build_notes: list[str] = []
    state, why = _game_state(game_dir)
    if state == "partial":
        build_notes.append(
            f"the trial game in {dest_name}/game was never finished building ({why}); "
            "the unfinished game was removed and rebuilt from scratch")
        shutil.rmtree(game_dir)
        state = "absent"
    if state == "absent":
        _build_game(game_dir)
        built = True
        _write_trial_json(dest, [c["id"] for c in CAST])
    refreshed = _refresh(game_dir, dest)
    if not (dest / TRIAL_JSON).is_file():
        _write_trial_json(dest, refreshed["subjects"])
    refused = testbed["refused"] + kit["refused"]
    return {"dest": str(dest), "testbed": testbed, "kit": kit, "game_built": built,
            "subjects": refreshed["subjects"], "art": refreshed["art"],
            "notes": build_notes + testbed["notes"] + kit["notes"] + refreshed["notes"],
            "refused": refused, "ok": not refused}
