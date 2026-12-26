"""The still/edit pair guard: two hand-saved copies of one model's graph cannot
diverge in silence (issue #934).

A still workflow and its edit twin — the catalog's ``<id>`` of a picture kind and
``<id>-edit`` of kind ``edit`` — repeat one model's graph, and generation runs from
the saved UI files themselves. The variant guard (variants.py) cannot see a twin
edited without the other: each twin's generated API variant is faithfully built from
itself, so a retuned sampler or a swapped checkpoint in one twin generates wrongly
with no red signal. This guard compares the twins' backbone, in the same API form
the variant guard builds (``variants.build_variant``): the model files the loader
nodes carry, and the sampling recipe — the settings on the sampler, scheduler and
guider nodes that carry them.

What makes the edit an edit is not backbone and is not compared: the latent's source
(the picture being changed, through a VAE encode, instead of an empty latent), the
reference-picture wiring, and the sampler's denoise — on the edit twin that slot is
the run's DD:strength, so its saved value is a default, not a recipe. Seeds are not
recipe either; they are filled per run. Node ids are not compared: the twins need
not number their nodes alike (the flux3-klein edit graph is a restructured save).
Each twin's SaveImage must save under its own name (``dd/<its workflow id>``):
a graph copied from its twin that kept the twin's prefix is the same silent
divergence at the last node.

Deliberate backbone differences live in PAIR_EXEMPTIONS with their reasons, held
honest both ways like the verb-registration guard's table (issue #922): an entry
naming a file the pair now loads alike, or no pair in the catalog, or carrying no
reason, is itself a problem.

A pair whose twins stop sharing one checkpoint — the edit twin adopting the
model that performs its mechanism while the still keeps its own — diverges in
recipe as deliberately as in files: each recipe is its own model's. Those pairs
live in RECIPE_EXEMPTIONS, keyed by the still's id with the reason, held honest
the same ways: an entry naming a pair whose recipes now agree, or no pair in
the catalog, or carrying no reason, is itself a problem.

The guard (`workflow_pair_problems`) is wired into `dd check` beside the variant
guard. Static comparison only: nothing runs a workflow.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from depthdriver.comfy import workflows as W
from depthdriver.comfy.variants import build_variant, workflows_dir

EDIT_SUFFIX = "-edit"
MODEL_FILE_SUFFIXES = (".safetensors", ".ckpt", ".pt", ".pth", ".gguf")

# The sampling recipe: the settings that make a run the run it is, read off the
# nodes that carry them. Links, seeds and denoise are not recipe (see docstring).
RECIPE_SETTINGS: dict[str, tuple[str, ...]] = {
    "KSampler": ("steps", "cfg", "sampler_name", "scheduler"),
    "KSamplerSelect": ("sampler_name",),
    "BasicScheduler": ("scheduler", "steps"),
    "Flux2Scheduler": ("steps",),
    "CFGGuider": ("cfg",),
}

# (still workflow id, model file) -> why that file stands in one twin only. Every
# measured one-sided file must appear here, and every entry must name one:
# workflow_pair_problems fails on either direction of mismatch.
PAIR_EXEMPTIONS: dict[tuple[str, str], str] = {
    ("zimage-turbo", "Z-Image-Turbo-Fun-Controlnet-Union.safetensors"):
        "the still steers composition through the Fun ControlNet patch; the edit "
        "twin's picture travels the Omni encoders' picture tokens instead (issue "
        "#870): the patch's conditioning printed grid texture into flat regions, "
        "carried none of the picture's content, and the server refuses its chain "
        "once the encoders carry picture tokens — the two cannot stand together",
    ("krea2-turbo", "krea2_style_reference.safetensors"):
        "the edit twin ships the model's style-reference LoRA as its default (its "
        "catalog row says so): a style-lock LoRA the game names replaces it at run "
        "time, and the still loads no LoRA — its references steer through the text "
        "encode",
    ("zimage-turbo", "z_image_turbo_int8_convrot.safetensors"):
        "the still loads the Turbo checkpoint; the edit twin loads "
        "Qwen-Image-Edit-2511 since issue #2763 — the pair stopped sharing one "
        "checkpoint when the Author ruled the edit row's architecture replaced "
        "whole",
    ("zimage-turbo", "qwen_3_4b_fp8_mixed.safetensors"):
        "the still's Z-Image text encoder; the edit twin's adopted Qwen form "
        "takes the Qwen2.5-VL encoder instead (issue #2763)",
    ("zimage-turbo", "ae.safetensors"):
        "the still's Z-Image VAE; the edit twin's adopted Qwen form takes the "
        "Qwen Image VAE instead (issue #2763)",
    ("zimage-turbo", "qwen_image_edit_2511_int8_convrot.safetensors"):
        "the edit twin's adopted checkpoint (issue #2763): Qwen-Image-Edit-2511 "
        "in Comfy-Org's int8 single-file form, adopted on the Author's ruling "
        "after the Turbo checkpoint proved to read the Omni picture tokens as "
        "a picture to reproduce — the named change never landed on it, and no "
        "released Z-Image-architecture candidate carries a measured record of "
        "performing the edit",
    ("zimage-turbo", "qwen_2.5_vl_7b_fp8_scaled.safetensors"):
        "the edit twin's text encoder in the adopted Qwen form (issue #2763); "
        "the still keeps the Z-Image encoder",
    ("zimage-turbo", "qwen_image_vae.safetensors"):
        "the edit twin's VAE in the adopted Qwen form (issue #2763); the still "
        "keeps the Z-Image VAE",
}

# (still workflow id) -> why that pair's twins deliberately carry different
# sampling recipes. Every measured recipe divergence must be named here, and
# every entry must name a pair whose recipes still differ:
# workflow_pair_problems fails on either direction of mismatch, as with
# PAIR_EXEMPTIONS above.
RECIPE_EXEMPTIONS: dict[str, str] = {
    "zimage-turbo":
        "the twins load different architectures since the edit row's adoption "
        "(issue #2763): the distilled Turbo takes 8 steps at cfg 1.0 with "
        "res_multistep, the Qwen-Image-Edit-2511 int8 form takes its own "
        "shipped recipe — 40 steps at cfg 3.0 with euler — each recipe is its "
        "model's own, and parity between them would break one twin or the "
        "other",
}


def _model_files(api: dict) -> Counter:
    """The model files a graph loads, counted, by loader-node file name."""
    out: Counter = Counter()
    for node in api.values():
        for value in (node.get("inputs") or {}).values():
            if isinstance(value, str) and value.endswith(MODEL_FILE_SUFFIXES):
                out[value] += 1
    return out


def _recipe(api: dict) -> Counter:
    """The graph's sampling recipe, counted: (node class, its recipe settings)."""
    out: Counter = Counter()
    for node in api.values():
        settings = RECIPE_SETTINGS.get(node.get("class_type") or "")
        if settings is None:
            continue
        inputs = node.get("inputs") or {}
        entry = tuple((name, inputs.get(name)) for name in settings
                      if isinstance(inputs.get(name), (str, int, float, bool)))
        out[(node["class_type"], entry)] += 1
    return out


def _recipe_text(entry: tuple) -> str:
    cls, settings = entry
    return f"{cls} ({', '.join(f'{k}={v!r}' for k, v in settings)})"


def pair_problems(still_id: str, still: dict, edit_id: str, edit: dict,
                  exemptions: dict[tuple[str, str], str] | None = None,
                  recipe_exemptions: dict[str, str] | None = None) -> list[str]:
    """Plain-words problems for one still/edit pair of API graphs: model files or
    sampling recipe the twins do not share (beyond the recorded exemptions), and
    a SaveImage saving under a name that is not its own workflow's."""
    exemptions = PAIR_EXEMPTIONS if exemptions is None else exemptions
    recipe_exemptions = RECIPE_EXEMPTIONS if recipe_exemptions is None else recipe_exemptions
    pair = f"workflow pair {still_id} / {edit_id}"
    out: list[str] = []
    still_files, edit_files = _model_files(still), _model_files(edit)
    for name in sorted(set(still_files) | set(edit_files)):
        if still_files[name] == edit_files[name]:
            continue
        if (still_id, name) in exemptions:
            continue
        out.append(f"{pair}: the still graph loads model file {name} "
                   f"{still_files[name]} time(s), the edit graph "
                   f"{edit_files[name]} time(s) — a diverged twin generates with "
                   f"different weights and no signal; re-sync the pair, or record "
                   f"the difference in PAIR_EXEMPTIONS (depthdriver/comfy/pairs.py) "
                   f"with its reason")
    still_recipe, edit_recipe = _recipe(still), _recipe(edit)
    if still_id not in recipe_exemptions:
        for entry in sorted(set(still_recipe) | set(edit_recipe), key=_recipe_text):
            if still_recipe[entry] == edit_recipe[entry]:
                continue
            out.append(f"{pair}: the sampling recipe differs — {_recipe_text(entry)} "
                       f"appears {still_recipe[entry]} time(s) in the still graph and "
                       f"{edit_recipe[entry]} time(s) in the edit graph; re-sync the "
                       f"pair, or record the divergence in RECIPE_EXEMPTIONS "
                       f"(depthdriver/comfy/pairs.py) with its reason")
    for workflow_id, api in ((still_id, still), (edit_id, edit)):
        for node in api.values():
            if node.get("class_type") != "SaveImage":
                continue
            prefix = (node.get("inputs") or {}).get("filename_prefix")
            if prefix != f"dd/{workflow_id}":
                out.append(f"workflow {workflow_id}: its SaveImage saves under "
                           f"{prefix!r}, not 'dd/{workflow_id}' — a graph copied "
                           f"from its twin kept the twin's name")
    return out


def workflow_pairs(rows: list[dict]) -> tuple[list[tuple[dict, dict]], list[str]]:
    """The catalog's still/edit pairs, derived: every row of kind ``edit`` pairs
    with the row its id names once the -edit suffix is stripped. An edit row that
    names no partner (or an edit partner) is a problem, not a pair."""
    by_id = {w["id"]: w for w in rows}
    pairs: list[tuple[dict, dict]] = []
    out: list[str] = []
    for w in rows:
        if w.get("kind") != "edit":
            continue
        base_id = w["id"][:-len(EDIT_SUFFIX)] if w["id"].endswith(EDIT_SUFFIX) else None
        still = by_id.get(base_id) if base_id else None
        if still is None or still.get("kind") == "edit":
            out.append(f"workflow {w['id']}: an edit workflow with no still twin "
                       f"in the catalog — the pair guard cannot compare it, so its "
                       f"graph can diverge unmeasured")
            continue
        pairs.append((still, w))
    return pairs, out


def workflow_pair_problems(rows: list[dict] | None = None, base: Path | None = None,
                           exemptions: dict[tuple[str, str], str] | None = None,
                           recipe_exemptions: dict[str, str] | None = None
                           ) -> list[str]:
    """Every problem in the catalog's still/edit workflow pairs: unpaired edits,
    twins whose model files or sampling recipe have diverged, and exemptions that
    no longer name a real one-sided file or a real recipe divergence. Pairs with
    a file not yet saved are skipped, as in the variant guard."""
    from depthdriver.core import catalog

    exemptions = PAIR_EXEMPTIONS if exemptions is None else exemptions
    recipe_exemptions = RECIPE_EXEMPTIONS if recipe_exemptions is None else recipe_exemptions
    base = base or workflows_dir()
    rows = rows if rows is not None else catalog.workflows()
    pairs, out = workflow_pairs(rows)
    measured: dict[str, tuple[Counter, Counter]] = {}
    measured_recipes: dict[str, tuple[Counter, Counter]] = {}
    for still_row, edit_row in pairs:
        if not still_row.get("file") or not edit_row.get("file"):
            continue
        try:
            still = build_variant(W.load(base / still_row["file"]))
            edit = build_variant(W.load(base / edit_row["file"]))
        except (W.WorkflowError, ValueError, OSError) as exc:
            out.append(f"workflow pair {still_row['id']} / {edit_row['id']}: {exc}")
            continue
        measured[still_row["id"]] = (_model_files(still), _model_files(edit))
        measured_recipes[still_row["id"]] = (_recipe(still), _recipe(edit))
        out += pair_problems(still_row["id"], still, edit_row["id"], edit,
                             exemptions, recipe_exemptions)
    for (still_id, name), reason in sorted(exemptions.items()):
        if still_id not in measured:
            out.append(f"pair exemption for workflow {still_id} and model file {name} "
                       f"names no measured still/edit pair in the catalog — remove "
                       f"the exemption, or restore the pair")
        else:
            still_files, edit_files = measured[still_id]
            if still_files[name] == edit_files[name]:
                out.append(f"pair exemption for workflow {still_id} and model file "
                           f"{name} is stale: the twins now load it alike — remove "
                           f"the exemption so the agreement is the diff's silence")
        if not reason.strip():
            out.append(f"pair exemption for workflow {still_id} and model file {name} "
                       f"carries no reason — an exemption without its reason is a "
                       f"silent allowlist")
    for still_id, reason in sorted(recipe_exemptions.items()):
        if still_id not in measured_recipes:
            out.append(f"recipe exemption for workflow {still_id} "
                       f"names no measured still/edit pair in the catalog — remove "
                       f"the exemption, or restore the pair")
        else:
            still_recipe, edit_recipe = measured_recipes[still_id]
            if still_recipe == edit_recipe:
                out.append(f"recipe exemption for workflow {still_id} is stale: "
                           f"the twins' recipes now agree — remove the exemption "
                           f"so the agreement is the diff's silence")
        if not reason.strip():
            out.append(f"recipe exemption for workflow {still_id} "
                       f"carries no reason — an exemption without its reason is a "
                       f"silent allowlist")
    return out
