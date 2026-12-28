"""Generated API-format variants of the saved workflows, and the builder guard behind them.

Idea (SpriteKiln audit, docs/design/inspirations.md — "Workflows generated from code"): generate the
API-format variant of each workflow instead of hand-maintaining a second copy that can drift.
SpriteKiln is GPL v3.0, so this is the idea only, implemented entirely here.

The source of truth stays the saved UI-format file (docs/WORKFLOWS.md). The variant is the graph the
runner already builds at submit time — `workflows.to_api` with no run values and unfilled picture
slots kept, so every input stays in the graph — stripped of titles (`workflows.strip_meta`) and
written deterministically (sorted keys, fixed indent, one trailing newline: same source, same bytes)
to ``workflows/api/<workflow id>.json``. Nothing at runtime reads the variants: the runner still
converts at submit time. The variants are a checked cache, and the check below is the guard.

The guard (`workflow_variant_problems`, wired into `dd check`): for every catalog workflow with a
saved file, every ``DD:`` input the catalog declares must reach a node in the generated API graph:

* some node in the saved workflow takes it (a title, or `properties.dd_inputs`),
* that node is still in the API graph (not dropped in conversion),
* the setting the input fills is present on that node in the API graph, and
* the node is wired in: another node reads its output, or it is an output node itself
  (a node with no outputs in the saved file — a save/preview-style node ends the graph).

A variant file that is missing or differs from a fresh generation is also a problem, with the
regeneration command named. Regenerate with: ``python -m depthdriver.comfy.variants``

The loader guard (`workflow_loader_problems`, also wired into `dd check`) reads the same
generated graphs: a model file a workflow loads through a loader class must carry a catalog
download entry whose recorded folder is the folder that class reads — `dd setup` saves a
download to its recorded folder, and the loader looks nowhere else (issue #1745).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from depthdriver import shared
from depthdriver.comfy import workflows as W

API_DIR_NAME = "api"
REGENERATE = "python -m depthdriver.comfy.variants"


def workflows_dir() -> Path:
    return shared("workflows")


def api_dir(base: Path | None = None) -> Path:
    return (base or workflows_dir()) / API_DIR_NAME


def variant_path(workflow_id: str, base: Path | None = None) -> Path:
    return api_dir(base) / f"{workflow_id}.json"


def build_variant(ui: dict) -> dict:
    """The API-format variant of one saved UI workflow: the submit-time conversion, unfilled."""
    return W.strip_meta(W.to_api(ui, {}, keep_unfilled_pictures=True))


def variant_text(ui: dict) -> str:
    """The variant as written on disk. Deterministic: same source workflow, same bytes."""
    return json.dumps(build_variant(ui), indent=1, sort_keys=True) + "\n"


def _consumed(api: dict) -> set[str]:
    """Node ids some other node in the API graph reads from."""
    out = set()
    for nid, node in api.items():
        for value in (node.get("inputs") or {}).values():
            src = W._link(value)
            if src is not None and src != nid:
                out.add(src)
    return out


def input_problems(workflow_id: str, ui: dict, api: dict, declared: list[str]) -> list[str]:
    """Plain-words problems for the declared DD: inputs that do not reach a node in `api`.

    `declared` is the catalog entry's inputs ("DD:<name>", as in workflows/catalog.yaml). An input
    reaches a node when at least one node that takes it passes every check; the problem reported
    for an input that reaches none is the first claimant's reason (or that no node takes it)."""
    consumed = _consumed(api)
    ui_nodes = {str(n["id"]): n for n in ui.get("nodes") or []}
    out: list[str] = []
    for entry in declared:
        name = entry[3:] if entry.startswith("DD:") else entry
        label = f"DD:{name}"
        claimants: list[tuple[dict, list[str]]] = []
        for node in ui.get("nodes") or []:
            if node.get("type") in W.SKIP_TYPES or node.get("mode") in (2, 4):
                continue
            targets = W._targets(node)
            if name in targets:
                claimants.append((node, targets[name]))
        if not claimants:
            out.append(f"workflow {workflow_id}: {label} does not reach a node in the generated "
                       f"API workflow — no node in the saved workflow takes it")
            continue
        reasons: list[str] = []
        reached = False
        for node, targets in claimants:
            nid = str(node["id"])
            title = W._title(node) or str(node.get("type"))
            if nid not in api:
                reasons.append(f"workflow {workflow_id}: {label} does not reach a node in the generated "
                               f"API workflow — the node that takes it ({title}) was dropped in conversion")
                continue
            try:
                resolved = W._resolve(node, name, targets, W.widget_names(node))
            except W.WorkflowError as exc:
                reasons.append(f"workflow {workflow_id}: {label} does not reach a node in the generated "
                               f"API workflow — {exc}")
                continue
            missing = [r for r in resolved if r not in (api[nid].get("inputs") or {})]
            if missing:
                reasons.append(f"workflow {workflow_id}: {label} does not reach a node in the generated "
                               f"API workflow — node {title} has no {', '.join(missing)} setting in the graph")
                continue
            if nid not in consumed and (ui_nodes.get(nid) or {}).get("outputs"):
                reasons.append(f"workflow {workflow_id}: {label} reaches node {title} in the generated "
                               f"API workflow, but that node is dangling — nothing reads what it makes")
                continue
            reached = True
            break
        if not reached and reasons:
            out.append(reasons[0])
    return out


def workflow_variant_problems(rows: list[dict] | None = None, base: Path | None = None) -> list[str]:
    """Every problem in the shipped catalog's generated variants: dangling or dropped DD: inputs,
    and variant files that are missing or stale. Workflows with no saved file are skipped (there
    is nothing to generate from yet, as in the other catalog/file checks)."""
    from depthdriver import shipcatalog as catalog

    base = base or workflows_dir()
    out: list[str] = []
    expected: set[str] = set()
    for w in rows if rows is not None else catalog.workflows():
        if not w.get("file"):
            continue
        expected.add(f"{w['id']}.json")
        path = base / w["file"]
        try:
            ui = W.load(path)
        except (W.WorkflowError, ValueError, OSError) as exc:
            out.append(f"workflow {w['id']}: {exc}")
            continue
        try:
            api = build_variant(ui)
            text = variant_text(ui)
        except W.WorkflowError as exc:
            out.append(f"workflow {w['id']}: the API variant cannot be generated — {exc}")
            continue
        out += input_problems(w["id"], ui, api, list(w.get("inputs") or []))
        variant = variant_path(w["id"], base)
        if not variant.is_file():
            out.append(f"workflow {w['id']}: its generated API variant is missing "
                       f"(workflows/api/{w['id']}.json) — run {REGENERATE}")
        elif variant.read_text(encoding="utf-8") != text:
            out.append(f"workflow {w['id']}: its generated API variant is stale — run {REGENERATE}")
    folder = api_dir(base)
    if folder.is_dir():
        for extra in sorted(folder.glob("*.json")):
            if extra.name not in expected:
                out.append(f"workflows/api/{extra.name}: no catalog workflow generates this variant — "
                           f"run {REGENERATE}")
    return out


# The ComfyUI models subfolder each loader class reads its file from
# (folder_paths' categories), for the loader guard below. A class not
# listed here is not judged: the guard only speaks for the classes it
# knows. The last two are pack classes whose folders this repo's own
# catalog records as evidence (the Hunyuan 3D checkpoint loader and the
# background-removal loader).
LOADER_FOLDERS = {
    "CheckpointLoader": "checkpoints",
    "CheckpointLoaderSimple": "checkpoints",
    "ImageOnlyCheckpointLoader": "checkpoints",
    "UNETLoader": "diffusion_models",
    "CLIPLoader": "text_encoders",
    "DualCLIPLoader": "text_encoders",
    "TripleCLIPLoader": "text_encoders",
    "VAELoader": "vae",
    "ControlNetLoader": "controlnet",
    "LoraLoader": "loras",
    "LoraLoaderModelOnly": "loras",
    "IPAdapterModelLoader": "ipadapter",
    "CLIPVisionLoader": "clip_vision",
    "UpscaleModelLoader": "upscale_models",
    "StyleModelLoader": "style_models",
    "PhotoMakerLoader": "photomaker",
    "GLIGENLoader": "gligen",
    "ModelPatchLoader": "model_patches",
    "Hi3DCheckpointLoader": "checkpoints",
    "LoadBackgroundRemovalModel": "background_removal",
}


def workflow_loader_problems(rows: list[dict] | None = None, base: Path | None = None) -> list[str]:
    """Every problem of one kind in the shipped catalog: a model file a
    workflow loads through a loader class whose ComfyUI folder disagrees
    with the folder the catalog's download entry records for the file
    (issue #1745). The read is the generated API graph's (named inputs),
    the same graph the variant guard builds. A file with no download
    entry, or an entry with no folder, has nothing recorded to disagree
    with; an unreadable workflow file is the other guards' problem."""
    from depthdriver import shipcatalog as catalog

    base = base or workflows_dir()
    out: list[str] = []
    for w in rows if rows is not None else catalog.workflows():
        if not w.get("file"):
            continue
        spec = w.get("models") or {}
        files = {Path(f).name for f in spec.get("files") or []}
        downloads = spec.get("download") or {}
        if not files or not downloads:
            continue
        try:
            ui = W.load(base / w["file"])
            api = build_variant(ui)
        except (W.WorkflowError, ValueError, OSError):
            continue
        seen: set[tuple[str, str]] = set()
        for node in api.values():
            cls = node.get("class_type")
            expected = LOADER_FOLDERS.get(cls)
            if expected is None:
                continue
            for value in (node.get("inputs") or {}).values():
                if not isinstance(value, str):
                    continue
                name = Path(value).name
                if name not in files or (cls, name) in seen:
                    continue
                seen.add((cls, name))
                recorded = (downloads.get(name) or {}).get("folder")
                if recorded and recorded != expected:
                    out.append(f"workflow {w['id']}: {cls} reads {name} from ComfyUI's "
                               f"{expected} folder, but the catalog's download entry sends "
                               f"it to {recorded} — dd setup would save it where the workflow "
                               f"never looks; record folder: {expected} for {name}")
    return out


def write_variants(rows: list[dict] | None = None, base: Path | None = None) -> list[Path]:
    """(Re)generate every variant under workflows/api/, removing ones no workflow generates."""
    from depthdriver import shipcatalog as catalog

    base = base or workflows_dir()
    folder = api_dir(base)
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    expected: set[str] = set()
    problems: list[str] = []
    for w in rows if rows is not None else catalog.workflows():
        if not w.get("file"):
            continue
        path = variant_path(w["id"], base)
        # Keep the name expected even when this pass cannot reload the
        # source, so a previously good variant is not deleted as an extra.
        expected.add(path.name)
        try:
            ui = W.load(base / w["file"])
            path.write_text(variant_text(ui), encoding="utf-8")
        except (W.WorkflowError, ValueError, OSError) as exc:
            problems.append(f"workflow {w['id']}: {exc}")
            continue
        written.append(path)
    for extra in sorted(folder.glob("*.json")):
        if extra.name not in expected:
            extra.unlink()
    if problems:
        raise ValueError("\n".join(problems))
    return written


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--check"]:
        problems = workflow_variant_problems()
        for p in problems:
            print(f"  problem: {p}")
        print("OK" if not problems else f"{len(problems)} problem(s)")
        return 0 if not problems else 1
    if args:
        print(f"usage: {REGENERATE} [--check]", file=sys.stderr)
        return 2
    try:
        written = write_variants()
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    for path in written:
        print(f"wrote {path.relative_to(workflows_dir().parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
