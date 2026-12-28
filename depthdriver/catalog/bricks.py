"""Brick records: the reusable step building blocks (schema dd.bricks/1).

The registry lists brick files — in the game under `depthdriver/bricks/<id>/`
(found first) and in-repo under `bricks/<id>/` — and one file loads through
`load_brick`, which validates the file against the brick schema
(`schemas/brick.schema.json`). The old working spelling was `subflow` (schema
dd.subflow/1, record key `blocks:`), renamed to `bricks` (schema dd.bricks/1,
record key `bricks:`) in the bricks-rename change. A file written under the
old spelling loads and behaves as the new name. `resolve_brick` loads one
brick in full for a type's `include:` line; the expansion itself lives with
type loading (`depthdriver/config/load.py`), where the params resolve and
`brick_problems` judges the brick's declarations (its `requires`, `inputs`
and `gates`, bricks.md §1.2) for the including type.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from depthdriver import shared, yamlio
from depthdriver.config.schema import validate

SCHEMA = "dd.bricks/1"
OLD_SCHEMA = "dd.subflow/1"
KEY = "bricks"
OLD_KEY = "blocks"


def _rename_key(doc: dict, old: str, new: str) -> dict:
    out = dict(doc)
    if old in out and new not in out:
        out[new] = out.pop(old)
    elif old in out:
        out.pop(old)  # the new spelling wins
    return out


def normalize_brick(doc: object) -> dict:
    """Return a loaded brick file in the new spelling.

    Accepts `schema` dd.bricks/1 and, as an alias, dd.subflow/1; accepts the
    per-brick record key `bricks:` and, as an alias, `blocks:`. Anything else
    is refused in plain words.
    """
    if not isinstance(doc, dict):
        raise ValueError("a brick file must be a mapping with schema dd.bricks/1")
    if doc.get("schema") not in (SCHEMA, OLD_SCHEMA):
        raise ValueError(f"unknown brick schema {doc.get('schema')!r} (want dd.bricks/1)")
    out = _rename_key(doc, OLD_KEY, KEY)
    out["schema"] = SCHEMA
    return out


def load_brick(path: str | Path) -> dict:
    """Load a brick file from disk and return it in the new spelling.

    A file that is not valid YAML is a ValueError in plain words, the same
    refusal a wrong schema already is, so a list and an include record the
    problem instead of crashing the load. A file that fails the brick
    schema (`schemas/brick.schema.json` — an unknown key, a misshapen
    `requires`, a gate without its words) is refused the same way, with
    the schema's problems named: the contract bricks.md §1.2 states is
    the shape this validates.
    """
    path = Path(path)
    try:
        doc = yamlio.load(path)
    except yaml.YAMLError as exc:
        raise ValueError(f"{path.name} is not valid YAML ({exc})") from None
    doc = normalize_brick(doc)
    errs = validate(doc, "brick", path.name)
    if errs:
        raise ValueError("; ".join(errs))
    return doc


def known_node_packs() -> set[str] | None:
    """The node pack names DepthDriver knows: the shared registry's pins
    plus every pack a workflow's catalog entry declares. None when the
    registry cannot be read — a registry that cannot be read is the
    registry check's problem to report, not a brick's."""
    from depthdriver.nodes import core as nodes_core

    try:
        names = set(nodes_core.load_registry())
    except nodes_core.NodesError:
        return None
    names |= set(nodes_core.declared_packs())
    return names


def _declared_relations(game) -> set[str] | None:
    """The game's declared relation names, or None when it declares none
    (links are then untyped and any name may match, the same division
    `dd check` makes for recipe tag pools). A relations file that will
    not load is reported by the check's own load, so it reads as None
    here rather than failing every brick that names a link."""
    try:
        from depthdriver.data import known_relations

        return known_relations(game)
    except ValueError:
        return None


def brick_problems(game, brick: dict, where: str, type_step_ids=(),
                   earlier_outputs: dict | None = None) -> list[str]:
    """Problems in one included brick's declarations (bricks.md §1.2).

    `requires` names are judged against what they name: an action the
    actions catalog does not have, an op this game cannot use, a workflow
    kind the catalog does not have, a node pack DepthDriver does not know
    — each is a problem naming the brick and the name. An `inputs.from`
    must name a step of the including type (`step:`), an output of an
    earlier included brick (`brick:`), or a declared relation (`link:`);
    a `gates` entry must name one of the brick's own steps and one of its
    declared inputs. `type_step_ids` is the including type's own step ids;
    `earlier_outputs` maps an earlier include's `as` name to the output
    names its brick declares. The including type's load collects these
    into the game's problems, so `dd check` and `dd doctor` read them.
    """
    from depthdriver import ops as dd_ops
    from depthdriver import shipcatalog as catalog

    out: list[str] = []
    bid = str(brick.get("id") or "?")
    req = brick.get("requires") or {}
    if isinstance(req, dict):
        actions = catalog.actions()
        for a in req.get("actions") or []:
            if a not in actions:
                out.append(f"{where}: brick {bid!r} requires action {a!r}, "
                           "which is not in the actions catalog")
        kinds = {w["kind"] for w in catalog.workflows()}
        for k in req.get("workflow_kinds") or []:
            if k not in kinds:
                out.append(f"{where}: brick {bid!r} requires workflow kind {k!r}, "
                           "which the workflow catalog does not have")
        packs = known_node_packs()
        if packs is not None:
            for n in req.get("nodes") or []:
                if n not in packs:
                    out.append(f"{where}: brick {bid!r} requires node pack {n!r}, which no "
                               "workflow's catalog entry declares and the node pack registry does not pin")
        usable = dd_ops.available_ops(game)
        for o in req.get("ops") or []:
            if o not in usable:
                out.append(f"{where}: brick {bid!r} requires op {o!r}, which this game cannot "
                           "use (no built-in op or enabled plug-in provides it)")
    inputs = [i for i in brick.get("inputs") or [] if isinstance(i, dict)]
    names: set = set()
    for entry in inputs:
        name = entry.get("name")
        if name in names:
            out.append(f"{where}: brick {bid!r} declares input {name!r} twice")
        names.add(name)
        frm = entry.get("from")
        if not frm:
            continue
        if frm.startswith("step:"):
            target = frm[len("step:"):]
            if target not in type_step_ids:
                out.append(f"{where}: brick {bid!r} input {name!r} reads from step:{target}, "
                           f"but this type has no step {target!r}")
        elif frm.startswith("brick:"):
            ref = frm[len("brick:"):]
            as_name, _, output = ref.partition(".")
            have = (earlier_outputs or {}).get(as_name)
            if have is None:
                out.append(f"{where}: brick {bid!r} input {name!r} reads from brick:{ref}, "
                           f"but no earlier include in this type is named {as_name!r}")
            elif output not in have:
                out.append(f"{where}: brick {bid!r} input {name!r} reads from brick:{ref}, "
                           f"but that brick declares no output {output!r}")
        elif frm.startswith("link:"):
            rel = frm[len("link:"):]
            relations = _declared_relations(game)
            if relations is not None and rel not in relations:
                out.append(f"{where}: brick {bid!r} input {name!r} reads from link:{rel}, "
                           f"but the game declares no relation {rel!r}")
        else:
            out.append(f"{where}: brick {bid!r} input {name!r} has from {frm!r} — it must name "
                       "step:<a step of this type>, brick:<an earlier include>.<its output>, "
                       "or link:<a relation>")
    step_ids = {s.get("id") for s in brick.get("steps") or [] if isinstance(s, dict)}
    for gate in brick.get("gates") or []:
        if not isinstance(gate, dict):
            continue
        step, needs = gate.get("step"), gate.get("needs_input")
        if step not in step_ids:
            out.append(f"{where}: brick {bid!r} gates step {step!r}, "
                       "which is not one of the brick's steps")
        if needs not in names:
            out.append(f"{where}: brick {bid!r} gate on step {step!r} needs input {needs!r}, "
                       "which the brick does not declare")
    return out


def _installed_packs() -> dict | None:
    """The packs installed under the host's ComfyUI `custom_nodes/`, or
    None when the host file names no ComfyUI root — the installed state
    was not read, which `dd nodes status` reports as a note, never as
    an empty list."""
    from depthdriver.nodes import core as nodes_core
    from depthdriver.nodes.cli import _custom_nodes

    custom = _custom_nodes()
    if custom is None:
        return None
    return nodes_core.installed_packs(custom)


def setup_rows(game) -> list[dict]:
    """One row per brick the game's types include whose `requires` are
    not met here (bricks.md §1.2 and §1.6): the ops this game cannot
    use, the node packs not installed, the workflow kinds with no saved
    workflow. This is the one read behind `dd doctor`'s brick lines and
    the Build list's "Bricks not set up" section, so the two agree.

    Node packs are judged only when the installed state was read (the
    host file names a ComfyUI root): not read is a note in the nodes
    report's book, never a claim here. Unknown names are `dd check`'s
    problems (brick_problems); a name that is unknown is also unmet,
    so it shows here too until the name is fixed.
    """
    from depthdriver import ops as dd_ops
    from depthdriver import shipcatalog as catalog

    uses = getattr(game, "brick_uses", None) or {}
    if not uses:
        return []
    usable = dd_ops.available_ops(game)
    installed = _installed_packs()
    saved_kinds = {w["kind"] for w in catalog.workflows()
                   if catalog.workflow_file_state(w) != "missing"}
    rows: list[dict] = []
    for bid in sorted(uses):
        use = uses[bid]
        brick = use["brick"]
        req = brick.get("requires") or {}
        missing: list[dict] = []
        if isinstance(req, dict):
            for o in req.get("ops") or []:
                if o not in usable:
                    missing.append({"kind": "op", "name": o,
                                    "words": f"op {o!r} is not available to this game"})
            if installed is not None:
                for n in req.get("nodes") or []:
                    if n not in installed:
                        missing.append({"kind": "node pack", "name": n,
                                        "words": f"node pack {n!r} is not installed"})
            for k in req.get("workflow_kinds") or []:
                if k not in saved_kinds:
                    missing.append({"kind": "workflow kind", "name": k,
                                    "words": f"no saved workflow of kind {k!r}"})
        if missing:
            rows.append({"id": bid, "label": brick.get("label") or bid,
                         "types": list(use["types"]), "missing": missing})
    return rows


def _scan(root: Path, source: str, prefix: str, seen: set, bricks: list, broken: list) -> None:
    """One tier of bricks: every `<dir>/<id>/brick.yaml` under `root`."""
    if not root.is_dir():
        return
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        path = folder / "brick.yaml"
        if not path.is_file():
            continue
        rel = f"{prefix}/{folder.name}/brick.yaml"
        try:
            doc = load_brick(path)
        except (OSError, ValueError) as exc:
            broken.append({"path": rel, "problem": str(exc)})
            continue
        named = doc.get("id")
        # resolve_brick finds a brick by its folder, then refuses a document
        # id that names something else. Listing that id would offer a brick
        # no include line can load (issue #1280). Leave it out of the list,
        # and out of `seen`, so a real brick of that id can still fill in.
        if named not in (None, "") and str(named) != folder.name:
            broken.append({
                "path": rel,
                "problem": f"the brick inside is called {named!r}, not {folder.name!r}",
            })
            continue
        bid = str(named or folder.name)
        if bid in seen:
            continue  # an earlier tier already named this brick; the game is found first
        seen.add(bid)
        bricks.append({
            "id": bid,
            "version": doc.get("version"),
            "label": doc.get("label", ""),
            "about": doc.get("about", ""),
            "source": source,
            "path": rel,
            "steps": [s["id"] for s in doc.get("steps") or []
                      if isinstance(s, dict) and s.get("id")],
        })


def list_bricks(game_root: str | Path) -> dict:
    """Every brick DepthDriver can list, as summaries an agent can read.

    The game's own bricks (`depthdriver/bricks/<id>/brick.yaml`) come first;
    in-repo bricks (`bricks/<id>/brick.yaml`) fill in the ids the game does
    not name. A brick file that will not load is listed under `broken` with
    the reason in plain words, and never breaks the list.
    """
    game_root = Path(game_root)
    bricks: list[dict] = []
    broken: list[dict] = []
    seen: set[str] = set()
    _scan(game_root / "depthdriver" / "bricks", "game", "depthdriver/bricks", seen, bricks, broken)
    _scan(shared("bricks"), "builtin", "bricks", seen, bricks, broken)
    return {"bricks": bricks, "broken": broken}


def _version_key(version: object) -> tuple[int, ...]:
    """A brick version as a comparable key: "1.10.0" over "1.9.0"; junk sorts as 0."""
    out = []
    for part in str(version or "0").split("."):
        digits = "".join(c for c in part if c.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def resolve_brick(game_root: str | Path, ref: object) -> dict:
    """One brick file for an include line, as the full normalized document.

    `ref` is `paperdoll` or `paperdoll@1` (a major-version pin, the newest
    matching version wins). The game's own bricks are found first, then the
    in-repo ones. The document gains `_dir` and `_path` for the folder it came
    from. Refusals are plain words: no brick by that name, no version matching
    the pin, or a file that will not load.
    """
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError("an include line names a brick, for example paperdoll@1")
    name, _, pin = ref.strip().partition("@")
    name, pin = name.strip(), pin.strip() or None
    if not name:
        raise ValueError(f"{ref!r} is not a brick name I can use (for example paperdoll@1)")
    game_root = Path(game_root)
    found: list[dict] = []
    errors: list[str] = []
    for root, source in ((game_root / "depthdriver" / "bricks", "game"), (shared("bricks"), "builtin")):
        path = root / name / "brick.yaml"
        if not path.is_file():
            continue
        try:
            doc = load_brick(path)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            continue
        if str(doc.get("id") or name) != name:
            errors.append(f"{path}: the brick inside is called {doc.get('id')!r}, not {name!r}")
            continue
        doc["_dir"] = str(path.parent)
        doc["_path"] = str(path)
        doc["_source"] = source
        found.append(doc)
    if not found:
        if errors:
            raise ValueError(errors[0])
        raise ValueError(f"no brick called {name!r} — see the bricks DepthDriver can list")
    matching = [d for d in found if pin is None or str(d.get("version") or "").split(".")[0] == pin]
    if not matching:
        have = ", ".join(f"{d.get('version')} ({d['_source']})" for d in found)
        raise ValueError(f"no version of brick {name!r} matches @{pin} (found {have})")
    matching.sort(key=lambda d: (d["_source"] != "game", tuple(-n for n in _version_key(d.get("version")))))
    return matching[0]

