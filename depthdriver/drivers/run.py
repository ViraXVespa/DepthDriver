"""Run one saved workflow for a subject step. The CLI (`dd run`) and, from M3, the studio call this.

Which workflow, down the pick ladder (issue #1820): an explicit id, else the recipe's `model`
when the recipe marks it a deliberate override (`model_override: true`), else the game's
``[models]`` pick for the kind, else the style pack's declared setup for the kind, else the
recipe's unmarked `model`, else the hardware profile's pick, else the first catalog entry of
that kind. The Author's ruling the ladder stands on: the pack wins over a per-step model pick,
unless the step is marked as a deliberate override. A workflow with no saved file
cannot run (it is on the Build list as Missing). Protected subjects (``[[protect]]``) refuse the action.

``dry=True`` returns the filled API prompt without contacting ComfyUI, so the fill can be checked anywhere.

``settings`` maps the adjust panel's numeric settings to workflow widgets: seed, steps, strength,
denoise, width and height become the DD:<key> values (``DD:seed`` etc.), so a setting only reaches a
workflow that takes that DD input — the rest is dropped, never faked. A settings seed replaces
the random seed (an explicit ``seed`` wins over a settings seed); settings width/height replace
the matching side of ``size`` (an icon's 128x128, say), keeping the other side from ``size``.
With no ``size`` of its own, a run takes the size the step's recipe declares (``size: 1280x720``
in the recipe — how a type whose pictures are not the game's square declares its own frame,
story-scene panels being the first); settings width/height still replace the matching side of
that size, and an explicit ``size`` wins over the recipe outright.
For a Qwen workflow a square run size sets the encode resolution instead of the game's
``source_px``. Unknown setting keys are refused in plain words.

The plan records what it actually used in ``used``: the numeric settings that reached the
workflow (seed, steps, strength, denoise, width, height — only the ones the workflow takes), plus a
run's length in seconds when the workflow takes DD:seconds, plus the
run's LoRA stack (each applied LoRA's name and strength, across the workflow's
DD:lora, DD:lora2, ... slots), so a run can be
repeated from the record, and the seed is never lost when it was rolled.

The plan also proves the fill: every value it prepared is read back out of the filled
workflow (``sent``), and the plan refuses — before anything is queued — when the graph
does not hold a prepared value, holds it changed, or lost the node that takes it. A
prompt-kind run whose workflow takes no DD:prompt refuses the same way: the composed
words would never reach the model, and the run would silently generate from the
workflow's saved text instead — the failure that once let guide-redraw run for weeks
on recipe boilerplate while its record claimed the job's prompt was sent. ``sent`` is
read from the filled graph before the node-family rules (Qwen references, Hi3D passes)
reshape it; those rules are the workflow families' own documented mechanisms.

A size the caller asked for is also checked against the model's native pool (the catalog's
``native_px``): far below it, the plan carries a plain-words warning in ``warnings``. The
warning only informs — the run still goes ahead at the requested size.

When the caller asks for no size at all, the run goes at the model's native pool instead
(capped at 1024, the smoke cases' rule in ``smoke/cases.py``) — never at whatever size the
workflow file happened to be saved with. Saved files carry a placeholder latent (the Klein
files save 256x256), and a model run far below its pool can come back blank: the generate
action asked for no size, so a biome material came back a flat near-white field at 256x256
on Klein while Klein's own workflow case, sized by the same native rule, painted fine
(issue #616). A workflow with no recorded pool is resolution-flexible and keeps its
saved size.

An edit run is the exception: it redraws the picture it was given, so with no size
asked for, its size is that picture's own (floored to the latent's 8-pixel grain,
the grain a decode comes back at whatever is asked) — the pool would resample the
result away from what was edited (issue #694: a 256x256 card came back at 512x512,
and under the pool rule would come back at 1024). A size asked for still wins over
the picture, and the picture's size draws no pool warning: it was not asked for,
it was given. An unreadable picture (a dry plan naming files that are not there)
falls through to the pool rule.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

from depthdriver import shared
from depthdriver.comfy import workflows as W
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.style import packs as packs_mod
from depthdriver.style.compose import PICTURE_KINDS, compose, spoken_keys, subject_words

PROMPT_KINDS = ("still", "edit", "multi-ref-still", "inpaint", "tile", "wang-tile", "frames", "video", "audio", "review", "segment")
SETTING_KEYS = catalog.setting_keys()


class RunError(ValueError):
    pass


class LeftOutError(RunError):
    """The run's kind is one the active hardware profile leaves out on
    purpose (profiles.left_out): no setup of that kind fits the card, so
    the run refuses with the profile's own reason instead of queueing
    the catalog's first workflow of the kind — the setup the profile
    was written to exclude (issue #1775). Carries the kind, the profile
    and the why line, so a reader that reports refusals in its own
    shape (the smoke sweep records such a case blocked, not failed)
    can name them without parsing these words."""

    def __init__(self, kind: str, profile: dict, why: str):
        self.kind = kind
        self.profile = profile
        self.why = why
        pid = str(profile.get("id") or "active")
        super().__init__(f"no workflow for {kind!r}: your {pid} hardware profile "
                         f"leaves {kind} out: {why}")


@dataclass
class Plan:
    workflow: dict
    api: dict
    composed: dict
    uploads: list[Path] = field(default_factory=list)
    dest: Path | None = None
    used: dict = field(default_factory=dict)  # the settings that actually reached the workflow
    sent: dict = field(default_factory=dict)  # the prepared values read back out of the filled workflow
    warnings: list[str] = field(default_factory=list)  # plain-words notices for the caller; never blocks
    streams_excluded: list[str] = field(default_factory=list)  # streams this run left out of the
    # subject it read (issue #744): the ablation's name, carried beside the prompt in every
    # record the plan feeds. Empty means the run read the subject whole.
    refs_used: list[dict] = field(default_factory=list)  # every reference picture the run was
    # fed, in feed order — {path, name, chose, family, slot}, `chose` naming who chose it
    # (pick / default / style; rules and associations are later slices of #726 and will
    # speak between pick and default). A wrong picture can be traced to the refs it was
    # shown from this (issue #766).
    refs_dropped: list[dict] = field(default_factory=list)  # refs that were selected but
    # not fed — the workflow's picture slots ran out. Same shape as refs_used; the plan's
    # warnings name them too, so a dropped ref is never a silent one.
    saved: list[Path] = field(default_factory=list)  # the artifact files the run's
    # execution backend saved, in save order (issue #1808) — `dest` stays the first
    # of them, as it always was; the register-back reads the whole list.
    provenance: dict = field(default_factory=dict)  # the backend's own account of
    # the run — the tool that made the artifacts, the cost when the route carries
    # one — beside the plan's own record of what was asked.
    panel: str | None = None  # the panel row a panels step's run is for, when the
    # run names one (issue #2512): the row its words were composed from and its
    # cast pictures lent for, carried so the step request and the register-back
    # can name the same row (issue #2513).
    look: dict = field(default_factory=dict)  # the project's look record for
    # the run's type (issue #1816): {track, camera, pack, palette, refs}, read
    # through the same style resolution the composition used, carried so the
    # step request names the look the run was made under.


def size_warning(w: dict, values: dict) -> str | None:
    """A plain-words warning when the size the caller asked for is far below the model's
    native pool, else None.

    The catalog records the pool as ``native_px``, the side of the square the model was made
    to fill (that many pixels in total, in any aspect); a workflow with no recorded pool is
    resolution-flexible and never warns. Far below means under half the native pixels: SDXL
    asked for 512x512 is at a quarter of its pool and mangles faces, while 768x768 is over
    half and holds up, so half is where the line sits. The check only fires when the
    requested width and height both reached the workflow — a size the workflow does not take
    is dropped, not run at, so there is nothing to warn about."""
    native = w.get("native_px")
    width, height = values.get("width"), values.get("height")
    if not native or width is None or height is None:
        return None
    width, height, native = int(width), int(height), int(native)
    if width * height * 2 >= native * native:
        return None
    return (f"{w['label']} is made for {native}x{native} pictures. {width}x{height} is far below that, "
            f"so faces and fine detail may come out muddled. The run goes ahead at {width}x{height} anyway.")


def _ref_record(entry: dict, game) -> dict:
    """One fed (or dropped) reference as the run record names it: the path a
    reader can find it by — a pool entry's record path stands as assembled;
    a style ref's composed absolute path is named relative to the game's
    content folder when it lives under it — the file's name, and who chose
    it (`chose`), with the family and slot for a pool entry, and `via` for
    a rule's (the level whose Situation chose it: "subject" or "type") or
    an association's (the workflow or brick that declared it:
    "workflow:<id>", "brick:<id>", "brick:<id>/<step>"). A frame derived
    from a pooled video (#1213) also carries `derived_from` (the video
    entry's record path) and `at` (its moment in the video), so the
    record shows it as what it is — a frame of the named video, not an
    independent picture. A pool entry's tags (#2561) ride along when it
    carries any, so the record shows the dimension a tag pick chose by."""
    path = str(entry["path"])
    if entry.get("chose") == "style" and Path(path).is_absolute():
        try:
            path = Path(path).resolve().relative_to(Path(game.content).resolve()).as_posix()
        except (ValueError, OSError):
            pass
    out = {"path": path, "name": entry["name"], "chose": entry["chose"],
           "family": entry.get("family"), "slot": entry.get("slot")}
    if entry.get("tags"):
        out["tags"] = entry["tags"]
    if entry.get("via"):
        out["via"] = entry["via"]
    if entry.get("derived_from"):
        out["derived_from"] = entry["derived_from"]
        out["at"] = entry.get("at")
    return out


def _picture_size(path: Path) -> tuple[int, int] | None:
    """The size of the picture an edit run was given, floored to the latent's
    8-pixel grain (a decode comes back at that grain whatever is asked), or
    None when the file cannot be read — a dry plan may name pictures that are
    not on disk, and those keep the caller's other defaults (issue #694)."""
    try:
        from PIL import Image

        with Image.open(path) as im:
            w, h = im.size
    except OSError:
        return None
    return (max(8, w // 8 * 8), max(8, h // 8 * 8))


def recipe_size(recipe: dict | None) -> tuple[int, int] | None:
    """The size a step's recipe declares its pictures are made at — ``size: 1280x720``
    or a [width, height] pair — else None. A malformed declaration is refused in
    plain words: the recipe is the game's own data, and a silent fallback to some
    other size would hide the typo behind plausible-looking pictures."""
    raw = (recipe or {}).get("size")
    if raw is None:
        return None
    w = h = 0
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            w, h = int(raw[0]), int(raw[1])
        except (TypeError, ValueError):
            w = h = 0
    elif isinstance(raw, str):
        parts = raw.lower().split("x")
        if len(parts) == 2:
            try:
                w, h = int(parts[0]), int(parts[1])
            except (TypeError, ValueError):
                w = h = 0
    if w <= 0 or h <= 0:
        raise RunError(f"recipe size {raw!r} is not a size: write it as 1280x720")
    return (w, h)


# What a step makes, when the word a caller asks with names the artifact
# rather than a workflow kind — and the workflow kind that makes it in
# one run. The animation step's own word is "clip" (its action makes
# clips), and asking the run for a "clip" packet used to fail with
# "no workflow None for clip": the pick found nothing, and the refusal
# named the nothing (issue #1022).
_MAKES_TO_WORKFLOW_KIND = {"clip": "video", "sound": "audio", "picture": "still"}


def _no_workflow_words(kind: str) -> str:
    """Why no workflow could be picked for `kind`, in plain words."""
    if kind in _MAKES_TO_WORKFLOW_KIND:
        workflow_kind = _MAKES_TO_WORKFLOW_KIND[kind]
        return (f"no workflow for {kind!r}: {kind!r} is what a step makes, not a workflow kind — "
                f"{kind}s are made by {workflow_kind!r} workflows, so ask for kind {workflow_kind!r}")
    if kind not in profiles.KINDS:
        return (f"no workflow for {kind!r}: {kind!r} is not a workflow kind "
                f"(the workflow kinds are {', '.join(profiles.KINDS)})")
    return (f"no workflow for {kind!r}: the game, the active profile and the catalog "
            f"all name no {kind} workflow to run")


def video_picture_slots(game, *, recipe_model: str | None = None, host: dict | None = None) -> int:
    """How many pictures the game's video workflow takes — the route
    fact a first/last-frame feed is decided by (style/film.py's
    frames_for): the local route feeds a segment's last frame only
    when the workflow it would run holds a second picture slot."""
    w = choose(game, "video", recipe_model=recipe_model, host=host)
    return len(W.picture_slots(W.load(shared("workflows") / w["file"])))


def choose(game, kind: str, *, workflow: str | None = None, recipe_model: str | None = None,
           recipe_override: bool = False, host: dict | None = None) -> dict:
    wid = workflow
    named = workflow is not None
    if wid is None and recipe_override and recipe_model and catalog.workflow(str(recipe_model)):
        # The step's deliberate override (issue #1820): a recipe model the
        # recipe marks as deliberate stands over the ladder whole.
        wid, named = str(recipe_model), True
    profile = None
    if wid is None:
        if host is None:
            # A caller that names no host runs on this machine's profile (#3042).
            from depthdriver.config.host import load_host
            host = load_host()
        profile = profiles.active(host)
        setup = packs_mod.setup_for(game.pack, kind)
        tiers = [("game", game.models.get(kind)),
                 ("pack", (setup or {}).get("workflow")),
                 ("step", recipe_model)]
        wid, by = profiles.pick_tiered(kind, tiers, profile, game.models)
        named = by == "step"
    w = catalog.workflow(str(wid)) if wid else None
    if w is None:
        if wid:
            raise RunError(f"no workflow {wid!r} for {kind}")
        why = profiles.left_out(kind, game.models, profile) if profile is not None else None
        if why is not None:
            raise LeftOutError(kind, profile, why)
        raise RunError(_no_workflow_words(kind))
    if not named and w["kind"] != kind and not (kind == "still" and w["kind"] == "multi-ref-still"):
        raise RunError(f"{w['id']} is a {w['kind']} workflow, not {kind}")
    if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
        raise RunError(f"{w['label']} is not set up yet: its ComfyUI workflow is not saved (it is on the Build list)")
    return w


# The node types that make a saved graph a plain SD img2img repaint: a
# checkpoint loaded whole, the picture encoded and sampled by a plain
# KSampler under a plain text encode. The other edit mechanisms each
# carry a tell the SD graphs lack — reference latents (Klein, Krea), a
# Qwen or Z-Image omni encode, the custom sampler — so the set
# discriminates all the saved edit workflows (checked against every one).
_SD_REPAINT_TYPES = {"CheckpointLoaderSimple", "KSampler", "VAEEncode", "CLIPTextEncode", "LoadImage"}
_SD_REPAINT_TELLS = {"ReferenceLatent", "TextEncodeQwenImage21", "TextEncodeZImageOmni",
                     "SamplerCustomAdvanced", "UNETLoader"}


def is_sd_repaint(w: dict) -> bool:
    """Whether a catalog workflow is a plain SD img2img repaint — the
    mechanism that cannot make a described colour change on flat content
    (imaging/recolour.py). Answered from the saved graph itself, so a
    workflow saved tomorrow is classified by what it is, not by its name.
    An unreadable or unsaved graph is not one."""
    if not w.get("file"):
        return False
    path = shared("workflows") / w["file"]
    if not path.is_file():
        return False
    try:
        ui = W.load(path)
    except (OSError, ValueError):
        return False
    types = {node.get("type") for node in ui.get("nodes") or []}
    return _SD_REPAINT_TYPES <= types and not (_SD_REPAINT_TELLS & types)


def _subject_record(store, type_id: str, subject: str | None, exclude) -> dict | None:
    """The subject's record, read once through the same projected
    `get` the tag pool uses, so an exclusion in force governs the
    read identically. Two consumers: the voiceless-picture floor's
    lore description (`_voiceless_floor`), and the subject's own
    LoRA tier (`_subject_tier`) — the record's `lora` entry, which
    heads the composed LoRA list, so a run for a subject with a
    registered LoRA sends that LoRA. No store or no subject, or a
    subject the store does not hold, reads as no record: both
    consumers compose without it, exactly as they do today."""
    if store is None or not subject:
        return None
    from depthdriver.data import get as get_record

    try:
        return get_record(store, type_id, subject, exclude=exclude or None)
    except ValueError:
        return None


def _voiceless_floor(fields: dict | None, *, record: dict | None, game, type_id: str,
                     step: str, kind: str, field_keys: list[str] | None) -> dict | None:
    """The voiceless-picture floor (issue #2391): a picture step whose
    own words stand empty leaves the subject out of its own picture.
    The area overview step declares no field for the place itself —
    its light and music are garnish — and the place's description
    stands in the subject's lore facet, which no caller hands
    compose: every caller builds the run's fields from the step's own
    section alone. So when the words compose would speak as the
    subject's own are empty and the subject's record carries a lore
    description, the description rides as the subject's own words
    for this run, under a key no step declares (compose speaks a
    caller's undeclared words after the step's declared prose,
    before the adjust text). The record read goes through the same
    projected `get` the tag pool uses, so an exclusion in force
    governs it identically. A step with words of its own composes
    exactly as before; a subject the store does not hold, or one
    with no description written, keeps today's silence."""
    if kind not in PICTURE_KINDS:
        return fields
    keys = field_keys if field_keys is not None else spoken_keys(game, type_id, step, fields)
    lore = (record or {}).get("facets", {}).get("lore")
    description = lore.get("description") if isinstance(lore, dict) else None
    description = description if isinstance(description, str) and description.strip() else ""
    if subject_words(fields, keys):
        return _carried_identity(fields, record, game, type_id, step, kind, field_keys, description)
    if description:
        return {**(fields or {}), "lore.description": description}
    return _carried_identity(fields, record, game, type_id, step, kind, field_keys, "")


_DESCRIBING = ("look", "shape", "notes")


def _carried_identity(fields, record, game, type_id, step, kind, field_keys, description) -> dict | None:
    """A still step that declares no describing field of its own (an overview,
    a portrait, an interior) carries the subject's description from an earlier
    step (#3071): the latest look, shape or notes, else the lore description,
    else the details step's summary and mood."""
    if record is None or field_keys is not None or kind not in ("still", "multi-ref-still"):
        return fields
    if (game.recipe(type_id, step) or {}).get("role") not in ("isolated", "place"):
        return fields
    order = game.steps(type_id)
    if step not in order:
        return fields
    spec = game.step_spec(type_id, step)
    if "panels" in (spec.get("needs") or []) or any(f.get("key") in _DESCRIBING for f in spec.get("fields") or []):
        return fields
    sections = record.get("sections") or {}

    def said(sid: str, key: str) -> str:
        value = ((sections.get(sid) or {}).get("data") or {}).get(key)
        return value.strip() if isinstance(value, str) else ""

    carried = next((said(sid, key) for sid in reversed(order[:order.index(step)])
                    for key in _DESCRIBING if said(sid, key)), "")
    carried = carried or description or " ".join(
        w for w in (said("details", "summary"), said("details", "mood")) if w)
    out = dict(fields or {})
    if carried and carried not in subject_words(fields, spoken_keys(game, type_id, step, fields)):
        out["subject.description"] = carried
    faces = out.get("expressions")
    if isinstance(faces, list) and faces:
        out["subject.expression"] = f"{faces[0]} expression"
    return out if out != (fields or {}) else fields


def _lora_slots(have: set[str], count: int) -> list[str]:
    """The workflow's LoRA slots in fill order, among the DD input names
    it takes (`have`): `lora`, then `lora2`, `lora3`, ... — the
    numbered-slot form the picture slots use, read for as many LoRAs as
    the run carries."""
    out = []
    for i in range(1, count + 1):
        name = "lora" if i == 1 else f"lora{i}"
        if name in have:
            out.append(name)
    return out


def _pack_tier(composed: dict, game, kind: str) -> dict:
    """The composed run with the style pack's declared setup for the kind
    applied (issue #1820): the pack's LoRA stack for the kind stands ahead
    of the lock's list (first-wins on a repeated name, the standing rule),
    and the declaration rides the record as `pack_setup`, so the fill and
    the run's record read the one word. The subject tier is applied after
    this and heads the whole list, as it heads the lock's alone today. A
    pack with no setup for the kind leaves the composed run exactly as it
    stands. The setup is the local route's machinery — it shapes the
    local fill and the plan's record; the agent route's ask (prompt,
    negative, references, size) is composed without it, and the route's
    required capabilities gain nothing from it."""
    setup = packs_mod.setup_for(game.pack, kind)
    if setup is None:
        return composed
    from depthdriver.config.load import normalize_loras

    merged = normalize_loras(list(setup["loras"]) + list(composed.get("loras") or []))
    return dict(composed, loras=merged, pack_setup=setup)


def _subject_tier(composed: dict, record: dict | None) -> dict:
    """The composed run with the subject tier applied (issue #1013,
    piece C): the subject record's own `lora` entry heads the
    composed LoRA list — only the first composed LoRA reaches a
    workflow that takes DD:lora, so a subject LoRA appended at the
    tail would be silently dropped. A record carrying no entry
    leaves the composed run exactly as it stands."""
    from depthdriver.data.lora import head_subject_lora, subject_entry

    entry = subject_entry(record)
    if entry is None:
        return composed
    return dict(composed, loras=head_subject_lora(composed.get("loras") or [], entry))


def plan(game, kind: str, *, type_id: str, step: str, subject: str | None = None, fields: dict | None = None,
         field_keys: list[str] | None = None,
         images: list[Path] | None = None, mesh: Path | None = None, mask: Path | None = None,
         seed: int | None = None, workflow: str | None = None,
         adjust: str = "", prompt: str | None = None, negative: str | None = None, set_widgets: dict | None = None,
         passes: tuple[str, ...] | None = None, seconds: float | None = None, size: tuple[int, int] | None = None,
         settings: dict | None = None, host: dict | None = None, names: dict[Path, str] | None = None,
         store=None, solo: bool = False, exclude_streams: list[str] | None = None,
         pick: list[str] | None = None, drop: list[str] | None = None,
         panel: str | None = None, picture_room: int | None = None,
         fit_prompts: bool | None = None) -> Plan:
    """Everything up to the queue. `names` maps local files to ComfyUI input names (after upload); missing
    entries use the file name, which is what a dry run shows.

    `picture_room` is how many pictures this run's route takes, when the
    route is not the chosen workflow itself: an agent backend executes
    with its own tools, so the workflow's picture slots are not its
    limit — the caller's feed is (run() sets it for an agent-route video
    run, whose first/last frames the capability check then judges).
    Unset, the workflow's own slots rule, as they always have.

    `field_keys` names which of `fields` compose speaks as the subject's own words (default: the
    step's declared prose fields — kind long or text; a step's data fields, a directions choice
    among them, are never spoken); a caller whose `prompt` already carries those words passes []
    so they are not appended a second time. One floor stands under that: a picture run for a
    subject the store holds, whose spoken words would be empty, speaks the subject's lore
    description instead (issue #2391) — a step that declares no field for the subject itself
    (the area overview step is one) never leaves its subject voiceless in its own picture.

    `settings` is the adjust panel's numeric settings (seed, steps, strength, denoise, width, height). Each one
    becomes the matching DD:<key> value, so it only reaches a workflow that takes that input; a
    workflow that does not take it is left alone. An explicit `seed` wins over a settings seed, and
    settings width/height replace the matching side of `size`, keeping the other side.

    `exclude_streams` names datastreams (the game's `streams.yaml`) this run leaves out of the
    subject it reads — an ablation. It is a per-run parameter only, never a store mode: the tag
    pool this plan pulls is built from the projected record, the caller's `fields` are the
    caller's own projection to make (the studio projects the record it picks them from), and
    the plan carries the names in `streams_excluded` beside the prompt, with a plain-words
    warning, so a run made from a partial subject can never pass as a whole one silently. An
    exclusion the run cannot honour — an unknown stream, a game that declares no streams, or
    no store/subject to read — refuses, rather than quietly running whole.

    `pick` and `drop` are the per-request reference pick (issue #766, design Job 7): `pick`
    names pool entries of the subject (by record path or file name) the user chose for this
    run alone — they lead the run's references; `drop` names refs (pool entries, or style
    refs by path or file name) to leave out of this run. The pick is spent with the run;
    the pool underneath is untouched. With a store and subject, the run's references are
    assembled from the pool — the pick, then the workflow/brick associations (issue #769:
    the `refs:` declarations the workflow, the brick the step came through, and the step
    itself carry), then the Situations (selection rules, issue #767)
    the subject and its type carry for this run's step, workflow kind and workflow, then
    the game default (the subject's identity entries), then the style lock's refs as the
    floor — unless a suppression stands over the whole assembly (a recipe's `lock: false`,
    or `solo`), exactly as it stands over the style refs today. The plan records what it
    fed and who chose it in `refs_used`, and what was selected but not fed in
    `refs_dropped`. A pick or drop the run cannot honour — no store/subject to pick from,
    a name nothing carries, a workflow that takes no reference pictures — refuses in
    plain words rather than silently running unpicked.

    `panel` names the panel row a panels step's run is for (issue #2512): the step
    makes one picture per row, so the plan composes that row's words (style/panels.py —
    the one composition the studio's panels family also speaks) as the run's prompt
    when the caller gave none, and feeds the row's cast subjects' lent approved
    pictures ahead of the run's other references, each with its role record
    (`chose: cast`, the cast entry as its subject). A panel the step's table does not
    hold refuses in plain words, and so does a generate-kind plan on a panels step
    that names no panel — the studio's picture job refuses the same ask the same
    way, so no route can plan the step as a whole by silence."""
    if subject and game.protected(subject, kind):
        raise RunError(f"{subject} is protected from {kind}")
    settings = dict(settings or {})
    unknown = [k for k in settings if k not in SETTING_KEYS]
    if unknown:
        raise RunError(f"unknown setting {', '.join(sorted(unknown))}: use {', '.join(SETTING_KEYS)}")
    try:
        clean = {k: (float(settings[k]) if (catalog.dd_inputs().get(k) or {}).get("float") else int(settings[k])) for k in settings}
    except (TypeError, ValueError):
        raise RunError("every setting must be a number") from None
    recipe = game.recipe(type_id, step) or {}
    w = choose(game, kind, workflow=workflow, recipe_model=recipe.get("model"),
               recipe_override=bool(recipe.get("model_override")), host=host)
    # The panels step's per-panel planning (issue #2512): a run that names a
    # panel composes that row's words as its prompt (the caller's own prompt
    # still wins, the studio's precedence), and a generate-kind run on a
    # panels step that names no panel refuses — the step makes one picture
    # per row, and a step-level plan would compose words no row wrote.
    panel_row_found = None
    panel_notes: list[str] = []
    if panel is not None:
        from depthdriver.style import panels as panel_comp

        panel_row_found = panel_comp.panel_row(fields, panel)
        if panel_row_found is None:
            ids = ", ".join(str(r.get("id")) for r in panel_comp.panel_rows(fields)
                            if r.get("id")) or "none yet"
            raise RunError(f"There is no panel called {panel} on this step. "
                           f"Its panels are: {ids}.")
        if prompt is None:
            try:
                prompt = panel_comp.panel_words(game, store, panel, panel_row_found,
                                                fields=fields)
            except panel_comp.PanelError as exc:
                raise RunError(str(exc)) from None
        if panel_row_found.get("player") == "slot":
            # The seam names panel rows, not layers (issue #2512's scope):
            # a slot panel composes at the behind layer — the studio's
            # generate default — and the plan says so on its face rather
            # than letting the default ride in silence.
            panel_notes.append(
                f"panel {panel} is a slot panel: this run makes the behind "
                "layer, the studio's generate default — the other layers "
                "are picked on the studio surface.")
    elif kind in ("still", "multi-ref-still") and fields:
        try:
            step_needs = game.step_spec(type_id, step).get("needs") or []
        except (KeyError, TypeError):
            step_needs = []
        if "panels" in step_needs:
            from depthdriver.style import panels as panel_comp

            table = panel_comp.panel_rows(fields)
            if table:
                ids = ", ".join(str(r.get("id")) for r in table if r.get("id"))
                raise RunError(f"Pick a panel first — this step makes one picture per "
                               f"panel row. Its panels are: {ids}.")
    ui = W.load(shared("workflows") / w["file"])
    # Tag-pool names in the recipe expand from the subject's pool; the caller that knows
    # where the records live (real or practice) passes its store. No store, no subject, or
    # a subject the store does not hold means no pool, and the names expand to nothing.
    # An exclusion in force changes the bargain: the pool is pulled through the projection,
    # and a pull that refuses (an unknown stream, a game with no streams declared) refuses
    # the run — an ablation that cannot be honoured must never silently run whole.
    exclude = [str(name).strip() for name in exclude_streams or [] if str(name).strip()]
    if exclude and (store is None or not subject):
        raise RunError(f"this run leaves out the {', '.join(exclude)} stream(s), but it was given "
                       "no subject record to leave them out of — pass the store and subject the "
                       "run is for, or drop the exclusion")
    pool, known_rels = None, None
    if store is not None and subject:
        from depthdriver.data import known_relations, tag_pool

        try:
            pool = tag_pool(store, type_id, subject, exclude=exclude or None)["tags"]
            known_rels = known_relations(game)
        except ValueError as exc:
            if exclude:
                raise RunError(str(exc)) from None
            pool, known_rels = None, None
    # The subject's record, read once (see `_subject_record`): the
    # voiceless-picture floor reads its lore description, and the
    # subject tier heads the composed LoRA list with its `lora`
    # entry. Both stand as their own functions — the fingerprint's
    # exercised legs (issue #2601) — because both are gated on record
    # content a run may never present.
    record = _subject_record(store, type_id, subject, exclude)
    if store is not None and subject:
        fields = _voiceless_floor(fields, record=record, game=game, type_id=type_id,
                                  step=step, kind=w["kind"], field_keys=field_keys)
    if fit_prompts is None:
        fit_prompts = ((getattr(game, "generation", {}) or {}).get("backend") or "comfyui") == "comfyui"
    family = w.get("family") if fit_prompts and w["kind"] in ("still", "edit") and not solo else None
    try:
        composed = compose(game, type_id, step, kind=w["kind"], fields=fields, field_keys=field_keys,
                           adjust=adjust, prompt=prompt, negative=negative, tags_pool=pool,
                           known_rels=known_rels, family=family)
    except ValueError as exc:
        raise RunError(str(exc)) from None
    composed = _pack_tier(composed, game, w["kind"])
    composed = _subject_tier(composed, record)
    if w["kind"] == "review":  # the ask is the checklist text alone: no style lock, no references
        composed = dict(composed, prompt=prompt or "", negative="", refs=[])
    if w["kind"] == "segment":  # the ask is the part's name alone: a referring expression the
        # segmentation model reads literally, so no style lock or recipe words may ride along
        composed = dict(composed, prompt=prompt or "", negative="", refs=[])
    if solo:  # the caller composed the whole ask itself: a task instruction about the given
        # picture (the cutout driver's completion), which the recipe's identity words would
        # contradict — a part is not "one human character, full body". The prompt stands alone.
        # A negative the caller named still travels — it is part of the caller's own ask (the
        # smoke repaint edits carry theirs) — but the lock's and the recipe's negatives do not.
        composed = dict(composed, prompt=prompt or "",
                        negative=negative if negative is not None else "", refs=[])
    if w["kind"] == "audio" and (prompt or adjust):
        # The ask is the sound's description alone, the way the review ask travels alone:
        # the style lock and the subject's look are picture words ("flat magenta
        # background, three-quarter view"), and a sound model given them makes a worse
        # sound. A caller's own negative still travels; the lock's picture avoid-list
        # does not. A bare plan with no description keeps the composed prompt.
        composed = dict(composed, prompt=prompt or adjust,
                        negative=negative if negative is not None else "", refs=[])
    elif w["kind"] == "audio" and record is not None:
        # A bare audio plan on a scene step composes from the scene's declared
        # cues (issue #2840): the step's composed words are its picture words,
        # and the cue data the scene declares (issue #2543) reached no packet —
        # authored, retrievable, and inert. The cue sheet (style/film.py) is
        # what a renderer receives instead: the bed's declaration for the bed,
        # and each placed cue's name, class and description at its beat's
        # timestamp. The sheet rides the plan as data beside the words. A step
        # that declares no cues keeps the composed prompt, as before.
        from depthdriver.style import film as film_mod

        sheet = film_mod.scene_cue_sheet(record, step)
        if sheet["cues"] or sheet["bed"]:
            if seconds is None and sheet.get("seconds") is not None:
                # The packet declares its length (issue #3202): the
                # sheet's timeline span is the length this run renders
                # at, taken here where the packet is composed — a
                # caller who stated their own seconds keeps them, the
                # standing precedence. Before this the declared length
                # reached no request: the run rendered at the
                # workflow's saved default while the packet's own
                # timeline said otherwise, and nothing named the
                # difference.
                seconds = float(sheet["seconds"])
            def _cue_words(cue: dict, bed: bool = False) -> str:
                stated = cue.get("stated") or {}
                secs = stated.get("seconds") or {}
                span = (f"{cue['class']} class, {secs.get('min')}–{secs.get('max')} s "
                        f"at {stated.get('loudness_lufs')} LUFS"
                        if cue.get("class") and stated else cue.get("class", ""))
                head = ("Bed, continuous under the whole piece" if bed else
                        f"At {cue['at']} s" if cue.get("at") is not None else
                        f"On panel {cue['panel']}, beat {cue['beat']}")
                words = f"{head} — {cue['cue']}"
                if span:
                    words += f" ({span})"
                if cue.get("describe"):
                    words += f": {cue['describe']}"
                return words

            lines = [_cue_words(c, bed=True) for c in sheet["bed"]]
            lines += [_cue_words(c) for c in sheet["cues"]]
            composed = dict(composed, prompt="\n".join(lines),
                            negative=negative if negative is not None else "",
                            refs=[], cues=sheet)
    pictures = [Path(p) for p in images or []]
    slots = W.picture_slots(ui)
    cast_records: list[dict] = []
    if panel is not None and panel_row_found is not None and store is not None \
            and kind in ("still", "multi-ref-still") and w["kind"] in PICTURE_KINDS:
        # A panel's cast lend their approved pictures as references, so a
        # fixed cast member stays themselves across the scene (issue #229) —
        # and the environment the panel stands in lends its art subject's
        # approved picture ahead of them (issue #2580), so the location
        # stays itself the same way. The studio's panel composition, spoken
        # by the composer itself since issue #2512, so an agent-route plan
        # carries the same lent pictures the studio's picture jobs feed.
        # They go in ahead of the
        # style lock's own references, as far as the workflow the run will
        # use has picture slots for them; the lock's references keep the
        # slots that are theirs. What cannot be fed is said in the plan's
        # warnings, never silently dropped: a cast member with no approved
        # picture yet lends nothing (their words in the prompt still carry
        # them), a workflow with no picture slots takes no references at
        # all, and a panel naming more cast than the workflow has room for
        # feeds the first in cast order and carries the rest by words.
        from depthdriver.style import panels as panel_comp

        try:
            lend, silent = panel_comp.cast_lend(store, game.root, panel_row_found)
            env_lend = panel_comp.environment_lend(store, game.root, fields,
                                                   panel_row_found)
        except panel_comp.PanelError as exc:
            raise RunError(str(exc)) from None
        for cid in silent:
            panel_notes.append(f"panel {panel}: {cid} has no approved picture yet, so no "
                               "reference picture goes in for them — their words in the "
                               "prompt carry them.")
        # The panel's lent pictures, in the order they go in: the
        # environment's plate first (issue #2580 — it is the frame the
        # cast stands in), then the cast's own, each carrying its role
        # record. An environment whose art subject holds no approved
        # picture yet lends nothing and is carried by its words, said
        # here the way a silent cast member is.
        wants: list[tuple[str, str, dict, Path]] = []
        if env_lend is not None:
            env_name, env_art, env_path = env_lend
            if env_path is None:
                panel_notes.append(f"panel {panel}: the {env_name} environment's art "
                                   f"subject {env_art} has no approved picture yet, so "
                                   "the environment is carried by its words alone.")
            else:
                wants.append(("environment", env_art,
                              {"environment": env_name}, env_path))
        wants += [("cast", cid, {}, path) for cid, path in lend]
        if wants:
            lock_refs = [r for r in composed["refs"] if Path(r).is_file()]
            room = max(0, len(slots) - len(lock_refs))
            fed, unfed = wants[:room], wants[room:]
            if not fed:
                if len(slots) == 0:
                    panel_notes.append(f"panel {panel}: {w['label']} takes no reference "
                                       "pictures, so the cast is carried by their words "
                                       "in the prompt alone.")
                else:
                    panel_notes.append(f"panel {panel}: the style lock's reference pictures "
                                       f"fill the {len(slots)} picture slot(s) {w['label']} "
                                       "has, so the cast is carried by their words in the "
                                       "prompt alone.")
            else:
                for chose, subj, extra, _path in fed:
                    if chose == "environment":
                        panel_notes.append(f"panel {panel}: the "
                                           f"{extra['environment']} environment's "
                                           f"approved picture (from {subj}) goes "
                                           "in as a reference picture.")
                    else:
                        panel_notes.append(f"panel {panel}: {subj}'s approved picture goes "
                                           "in as a reference picture.")
                if unfed:
                    unfed_names = ", ".join(subj for _c, subj, _e, _p in unfed)
                    panel_notes.append(f"panel {panel}: {w['label']} has room for {room} "
                                       f"reference picture(s) here, so {unfed_names} are "
                                       "carried by their words alone.")
                root = Path(game.root)
                cast_records = [
                    {"path": path.relative_to(root).as_posix()
                     if path.is_relative_to(root) else str(path),
                     "name": path.name, "chose": chose, "family": None,
                     "slot": None, "subject": subj, **extra}
                    for chose, subj, extra, path in fed]
                pictures = [path for _c, _s, _e, path in fed] + pictures
    limit = len(slots) if picture_room is None else picture_room
    if len(pictures) > limit:
        raise RunError(f"{w['label']} takes {limit} picture(s), got {len(pictures)}")
    refs_used: list[dict] = []
    refs_dropped: list[dict] = []
    ref_notes: list[str] = []
    if pick and (store is None or not subject):
        raise RunError("this run picks reference pictures from a subject's pool, but it was "
                       "given no subject record to pick from — pass the store and subject "
                       "the run is for, or drop the pick")
    if w["kind"] in PICTURE_KINDS:
        style_paths = [Path(r) for r in composed["refs"] if Path(r).is_file()]
        # The suppressions stand over the whole reference assembly, not just
        # the style layer: a recipe's `lock: false` and the solo override
        # zero the composed refs above, and the subject's own refs stand
        # down with them — a style `replace` or a caller's whole ask must
        # never quietly keep, or quietly lose, the pool's contribution.
        suppressed = solo or recipe.get("lock") is False
        if store is not None and subject and not suppressed:
            from depthdriver import video_ingest
            from depthdriver.data.refs import assemble_refs, associations_for_run

            try:
                assembly = assemble_refs(store, type_id, subject, style_paths,
                                         pick=pick, drop=drop,
                                         room=limit - len(pictures),
                                         refuse_overflow=not pictures,
                                         situation={"step": step, "kind": w["kind"],
                                                    "workflow": w["id"]},
                                         associations=associations_for_run(
                                             game, type_id, step, w),
                                         extract_frames=video_ingest.extract_frames,
                                         format_time=video_ingest.format_time)
            except ValueError as exc:
                raise RunError(str(exc)) from None
            pictures += [entry["file"] for entry in assembly["fed"]]
            refs_used = cast_records + [_ref_record(entry, game)
                                        for entry in assembly["fed"]]
            refs_dropped = [_ref_record(entry, game) for entry in assembly["dropped"]]
            ref_notes += assembly["warnings"]
            if assembly["dropped"]:
                names_out = ", ".join(entry["name"] for entry in assembly["dropped"])
                ref_notes.append(f"Not fed: {names_out} — {w['label']} has {limit} "
                                 f"picture slot(s) and the pictures ahead of them filled "
                                 f"them. The run record names what was dropped.")
        else:
            if pick:
                raise RunError("this run stands without reference pictures, so the picked "
                               "references cannot be fed — the pick names pool entries, and "
                               "this run's ask or recipe leaves references out entirely")
            kept = style_paths
            if drop:
                drop_names = [str(n).strip() for n in drop if str(n).strip()]
                kept = []
                for path in style_paths:
                    if str(path) in drop_names or path.name in drop_names:
                        refs_dropped.append(_ref_record(
                            {"path": str(path), "name": path.name, "chose": "style",
                             "family": None, "slot": None, "file": path}, game))
                    else:
                        kept.append(path)
                matched = {str(p) for p in style_paths} | {p.name for p in style_paths}
                unknown = [n for n in drop_names if n not in matched]
                if unknown:
                    raise RunError(f"no ref {unknown[0]!r} is going into this run, so there "
                                   f"is nothing to leave out")
                if refs_dropped:
                    names_out = ", ".join(e["name"] for e in refs_dropped)
                    ref_notes.append(f"Not fed: {names_out} — left out of this run on request.")
            pictures += kept
            refs_used = cast_records + [_ref_record(
                {"path": str(p), "name": p.name, "chose": "style",
                 "family": None, "slot": None, "file": p}, game)
                for p in kept]
    elif pick:
        raise RunError(f"{w['label']} takes no reference pictures, so the picked "
                       f"references cannot be fed")
    if len(pictures) > limit:
        raise RunError(f"{w['label']} takes {limit} picture(s), got {len(pictures)}")
    names = names or {}
    if seed is None:
        seed = clean.get("seed")
    seed = random.randint(1, 2**31 - 1) if seed is None else int(seed)
    width = height = None
    if size is None:
        size = recipe_size(recipe)
    if size is not None:
        width, height = int(size[0]), int(size[1])
    if "width" in clean:
        width = clean["width"]
    if "height" in clean:
        height = clean["height"]
    picture_sized = False
    if width is None and height is None and w["kind"] == "edit" and pictures:
        # An edit's size is its picture's (see the module note, issue #694):
        # the picture to change is the run's first picture, and a size it
        # never had — the model's pool, a fallback square — resamples the
        # result away from what was edited. Only a complete absence of an
        # asked size defaults this way, the same rule as the pool below.
        pic_size = _picture_size(pictures[0])
        if pic_size is not None:
            width, height = pic_size
            picture_sized = True
    if width is None and height is None and w.get("native_px"):
        # No size asked for: the model's native pool decides (see the module
        # note) — the workflow file's saved latent size is a placeholder,
        # not an ask. Only a complete absence defaults; a one-sided ask
        # keeps the side it named and leaves the other to the workflow.
        side = min(int(w["native_px"]), 1024)
        width = height = side
    values: dict[str, object] = {"seed": seed, "save": f"dd/{subject or type_id}-{step}"}
    # A segment workflow with no DD:prompt (background removal, #3067) takes no words.
    wordless = w["kind"] == "segment" and "DD:prompt" not in W.inputs(ui)
    if wordless:
        composed = dict(composed, prompt="", negative="")
    if w["kind"] in PROMPT_KINDS and not wordless:
        if not composed["prompt"] and w["kind"] != "review":
            raise RunError(f"{type_id}/{step} has no prompt: add a recipe or write one")
        values["prompt"], values["negative"] = composed["prompt"], composed["negative"]
    for slot, pic in zip(slots, pictures):
        values[slot] = names.get(pic, pic.name)
    if mesh is not None:
        values["mesh"] = names.get(Path(mesh), Path(mesh).name)
    if mask is not None:
        values["mask"] = names.get(Path(mask), Path(mask).name)
    if seconds is not None:
        values["seconds"] = float(seconds)
    if width is not None:
        values["width"] = width
    if height is not None:
        values["height"] = height
    # The pack's conditioning presets for the kind (issue #1820): fill
    # values the run's own settings stand over — a key the run already
    # carries (its seed, its prompt) keeps the run's value, and the
    # caller's settings below replace the pack's outright. A preset the
    # workflow does not take is named in the plan's warnings, never
    # silently dropped (the naming stands with the notes below).
    pack_setup = composed.get("pack_setup") or {}
    for key, value in (pack_setup.get("settings") or {}).items():
        values.setdefault(key, value)
    if "steps" in clean:
        values["steps"] = clean["steps"]
    if "strength" in clean:
        values["strength"] = clean["strength"]
    if "denoise" in clean:
        values["denoise"] = clean["denoise"]
    have = {n[3:] for n in W.inputs(ui)}
    loras = composed.get("loras") or []
    # The LoRA stack (issue #1820): the run's LoRA list fills the
    # workflow's LoRA slots in order — DD:lora, then DD:lora2, DD:lora3,
    # ... — each with its strength, the numbered-slot form the picture
    # slots use. The pack setup's LoRAs beyond the slots are named in
    # the plan's warnings below, never silently dropped; a workflow
    # that takes no LoRA keeps its own saved default, if it has one.
    lora_slots = _lora_slots(have, len(loras))
    for slot, entry in zip(lora_slots, loras):
        values[slot] = str(entry["name"])
        values[f"{slot}_strength"] = float(entry["strength"])
    if w["kind"] in PROMPT_KINDS and composed["prompt"] and "prompt" not in have:
        # The one prepared value that may never be dropped quietly: a workflow that
        # takes no prompt would generate from its saved text while the record
        # claimed the composed words were sent.
        raise RunError(f"{w['label']} cannot take this run's prompt: its workflow has no "
                       "DD:prompt input, so the words the run composed would never reach the model")
    values = {k: v for k, v in values.items() if k in have}
    lora_keys = {key for slot in lora_slots for key in (slot, f"{slot}_strength")}
    used = {k: v for k, v in values.items() if k in SETTING_KEYS or k in lora_keys or k == "seconds"}
    # A picture-derived size is not an asked size: it draws no pool warning
    # (issue #694) — the warning exists for sizes someone chose.
    warning = None if picture_sized else size_warning(w, values)
    api = W.to_api(ui, values, set_widgets=set_widgets)
    problems = W.fill_problems(ui, api, values, set_widgets=set_widgets)
    if problems:
        raise RunError("; ".join(problems))
    sent = {k: v for k, v in W.sent_values(ui, api).items() if k in values}
    if any(n.get("class_type") == "TextEncodeQwenImage21" for n in api.values()):
        qwen_size = width if width is not None and width == height else int(game.export.get("source_px") or 0) or None
        W.qwen_references(api, len(pictures), negative=composed["negative"], match_size=bool(pictures),
                          size=qwen_size)
    if passes and any(n.get("class_type") == "Hi3DRefineStage" for n in api.values()):
        W.hi3d_passes(api, tuple(passes), seed=seed)
    if mesh is not None:
        for _nid, node in W.by_class(api, "Load3D"):
            node["inputs"]["image"] = W.load3d_preview(values.get("image", "dd-input.png"))
    uploads = pictures
    if mesh is not None and "mesh" in have:
        uploads = uploads + [Path(mesh)]
    if mask is not None and "mask" in have:
        uploads = uploads + [Path(mask)]
    notes: list[str] = []
    # The pack's declared LoRAs are named when they never reach the
    # model (issue #1820: a pack's LoRAs are never silently dropped).
    # The lock's own LoRAs keep the standing silence — a workflow that
    # takes no LoRA keeps its saved default, and the lock's list was
    # never a promise to every workflow — so the naming covers the
    # pack setup's stack alone: its entries that no slot took, judged
    # by name against what the fill actually applied.
    applied_names = {str(values[slot]) for slot in lora_slots if slot in values}
    unapplied_pack = [str(e["name"]) for e in (pack_setup.get("loras") or [])
                      if str(e["name"]) not in applied_names]
    if unapplied_pack:
        names = ", ".join(unapplied_pack)
        if lora_slots:
            notes.append(f"{w['label']} takes {len(lora_slots)} LoRA(s), so {names} from the "
                         f"style pack's setup for {w['kind']} were not applied — the workflow "
                         f"has no slot for them.")
        else:
            notes.append(f"{w['label']} takes no LoRA, so {names} from the style pack's "
                         f"setup for {w['kind']} were not applied.")
    untaken_presets = [k for k in (pack_setup.get("settings") or {}) if k not in have]
    if untaken_presets:
        notes.append(f"the style pack's setup for {w['kind']} names {', '.join(untaken_presets)}, "
                     f"which {w['label']} does not take — those presets were not applied.")
    if exclude:
        # Said in plain words wherever the plan's warnings are shown (the studio
        # job log, the CLI's stderr): this run read its subject with streams
        # missing, and only the records can tell — the output cannot.
        notes.append(f"This run leaves out the {', '.join(exclude)} stream(s) of {subject}: "
                     "what it makes comes from the subject without them, and its record "
                     "says so. The subject itself is unchanged.")
    if warning:
        notes.append(warning)
    notes += panel_notes
    notes += ref_notes
    return Plan(workflow=w, api=api, composed=composed, uploads=uploads, used=used, sent=sent,
                warnings=notes, streams_excluded=exclude,
                refs_used=refs_used, refs_dropped=refs_dropped, panel=panel,
                look=game.look_for(type_id))


def run(game, kind: str, *, client=None, backend=None, dest: Path | None = None, dry: bool = False,
        timeout: float = 3600, cancelled=None, emit=None, session_dir: Path | None = None, **kw) -> Plan:
    """Plan, then execute the plan on a backend, saving the outputs under <wip>/gen/.
    Returns the executed plan with `dest` set (and `saved` / `provenance` carrying the
    backend's whole account).

    Extra keywords go to `plan()` — including `settings`, the adjust panel's numeric settings.

    The execution route is a registered backend (drivers/backends.py, issue #1808): with
    no backend named, the run takes the ComfyUI backend — the local route, exactly the
    execution this function always performed — and `client` is that backend's own client
    (the studio passes its). A named backend and a client never ride together. Before
    anything executes, the backend's declared capabilities are checked against the plan:
    a step the route cannot satisfy refuses here, in the backend's plain words — at
    planning time, never mid-run.

    `cancelled` is a no-arg callable the wait polls (the studio passes the job's cancel flag):
    when it turns true, the wait interrupts the run and raises `ComfyCancelled`, so a
    cancelled run saves nothing here. `emit` and `session_dir` are the agent backend's
    plumbing (a job's event sink; where its session stands), passed by drivers/execute.py.

    `timeout` is the wait's absolute ceiling, not a judgement on a slow run (issue #2928):
    the wait follows the server's word below it — a run standing in the server's queue is
    alive however long it takes — and 3,600 s is the ceiling stated here, twice the longest
    sound completion on record through the client (1,861.6 s). At the ceiling the wait
    cancels the run it abandons and raises the client's timeout error."""
    if dry:
        return plan(game, kind, **kw)
    if backend is not None and client is not None:
        raise RunError("a run takes a backend or a client, not both: the client is the "
                       "comfyui backend's own — pass the backend alone, or the client alone")
    from depthdriver.drivers import backends as backends_mod

    if backend is None:
        backend = backends_mod.ComfyBackend(client=client)
    if isinstance(backend, backends_mod.AgentBackend) and kind == "video" \
            and "picture_room" not in kw:
        # An agent route executes a video run with its own tools: the
        # local workflow's picture slots are not its limit, so the plan
        # carries the caller's feed — and the capability check below
        # judges it (two or more pictures ask first-last-frame of the
        # declared route, in the backend's own refusal words).
        kw["picture_room"] = len(kw.get("images") or [])
    kw.setdefault("fit_prompts", getattr(backend, "id", "comfyui") == "comfyui")
    first = plan(game, kind, **kw)
    missing = backend.missing(first)
    if missing:
        raise RunError(backend.refusal(first, missing))
    request = backends_mod.request_from_plan(
        first, type_id=str(kw.get("type_id") or ""), step=str(kw.get("step") or ""),
        subject=kw.get("subject"), mesh=kw.get("mesh"), mask=kw.get("mask"),
        backend=backend)
    outcome = backend.execute(game, first, kind=kind, dest=dest, timeout=timeout,
                              cancelled=cancelled,
                              replan=lambda names: plan(game, kind, names=names,
                                                        **{k: v for k, v in kw.items()
                                                           if k != "names"}),
                              emit=emit, session_dir=session_dir, request=request)
    p = outcome.plan
    p.saved = list(outcome.saved)
    p.provenance = dict(outcome.provenance)
    return p
