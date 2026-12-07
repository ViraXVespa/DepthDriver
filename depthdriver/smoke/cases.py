"""Smoke cases: derived from the catalogs, with hand declarations on top.

Derivation is the point — a workflow someone saves tomorrow gets a case
without anyone registering it, and the coverage report can name everything
that has no case. What derivation cannot know lives in
depthdriver/catalog/smoke.yaml (see that file's header): per-workflow size
overrides and skips, and the action cases.

A case's fingerprint covers the workflow file's bytes, its catalog row and
the case's own definition, so a case goes stale exactly when what it tests
changed — never merely because time passed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from depthdriver import PKG_DIR, shared, yamlio
from depthdriver.core import catalog
from depthdriver.smoke import fixtures

DECL_FILE = PKG_DIR / "catalog" / "smoke.yaml"
SEED = 4242

# The judge each workflow kind gets, and the run driver kind that fills it.
_KIND_JUDGE = {"still": "picture", "multi-ref-still": "picture", "edit": "picture",
               "inpaint": "picture", "denoise": "denoise", "tile": "tile",
               "wang-tile": "picture", "frames": "guide", "mesh": "mesh",
               "refine": "mesh", "review": "review", "audio": "audio", "video": "video"}

# The prompt a review case asks with: a question the test card answers plainly.
REVIEW_ASK = ("Look at this picture and answer in one short sentence: "
              "which shapes and colours does it show?")

# ---- what the picture cases ask -------------------------------------------------
# A result can only be judged against an ask with checkable content, so the
# picture cases name exactly what to draw — never a bare "object" the model
# is free to invent. One canonical still, the same for every model, so the
# results compare apples-to-apples; the other kinds get the closest concrete
# equivalent for the fixture picture they actually receive. These words are
# part of each case's definition, so they are part of its fingerprint:
# change one and that case's earlier results read stale and re-run.

# The canonical still: one named object, concrete attributes, a plain setting.
STILL_PROMPT = ("A single red glass potion bottle with a round body and a cork stopper, "
                "centered, on a plain white background, nothing else in the picture.")
# The still's negative: the item recipe's avoid-list minus "white background" —
# the canonical ask wants one, so the negative must not fight the prompt.
STILL_NEGATIVE = ("extra subject, crowd, collage, scenery, text, letters, "
                  "watermark, border, frame, blurry")
# The edit cases receive the test card (fixtures.card): a red square, a blue
# circle, a yellow triangle and a purple rectangle on a green ground. The
# instruction changes exactly one named thing and protects the rest, so an
# editor that redraws the whole picture has visibly not followed it.
EDIT_PROMPT = ("Change the blue circle to a yellow circle. Keep the red square, "
               "the yellow triangle, the purple rectangle and the green background "
               "exactly as they are, and change nothing else.")
# The inpaint case gets the same card, with the mask over its centre.
INPAINT_PROMPT = ("Fill the masked centre with the plain green background, matching "
                  "the rest of the picture. Keep the red square, the blue circle, "
                  "the yellow triangle and the purple rectangle exactly as they are, "
                  "and add nothing new.")
# The Wang workflow case blends its two input pictures across the mask —
# two different material fixtures (grass and stone), the way production
# blends two different material pictures.
WANG_PROMPT = ("Blend the two pictured surfaces into one seamless transition, top-down, "
               "even light, the join soft and gradual, fills the whole frame, "
               "no objects, no text.")
# The tile workflow case makes a texture, so its ask is a texture ask: a
# named material, edge to edge — close to the opposite of the still-life
# ask ("one object, centred") it used to inherit.
TILE_PROMPT = ("A seamless grass texture, top-down, filling the whole frame "
               "edge to edge, even light, no objects, no text.")
# The audio case's ask names a sound, in sound words — the model makes
# noise, not a picture, and is judged on whether a sound came back.
AUDIO_PROMPT = "A short wooden door creak, then a soft thud."
# The video case's first frame is the silhouette fixture, and its ask is
# that figure in motion — production's video words ("a short video clip,
# the action, in place, locked camera") with the figure as the subject.
VIDEO_PROMPT = ("A short video clip of a standing figure walking in place, "
                "arms swinging gently, in place, locked camera, the figure "
                "stays centred, plain magenta background.")
# The guide-redraw case's ask describes the guide fixture's own figure —
# the Batch 5 pattern: the prompt that scored 0.901 against a guide
# described the guide's subject (pose class, figure type, ground), while
# the inherited still-life ask ("this object, three-quarter view, flat
# magenta background") pulled away from the guide on all three at once.
GUIDE_REDRAW_PROMPT = ("A standing figure facing the camera, full body, one arm "
                       "raised and one arm lowered, plain light grey background.")
# The frames-2d case asks the way the flatanim handler asks: the subject
# named first, then the strip words — one horizontal strip of frames of
# the same subject. The count here, the run's `frames` and the declared
# size in smoke.yaml are one fact in three places: 4 frames.
FRAMES_STRIP_PROMPT = ("A standing figure facing the camera, full body, one arm raised "
                       "and one arm lowered, drawn as one horizontal strip of 4 "
                       "animation frames of the same subject, side by side in order, "
                       "evenly spaced, the subject the same size and in the same "
                       "position in every frame, plain background.")
FRAMES_COUNT = 4

# The multi-reference still's ask: the figure from the first reference
# (the silhouette) with the second reference's shapes (the test card)
# arranged around it, every shape named — naming is how these reference
# models take content from a reference; the words point, the references
# supply. The A/B proof (live, 2026-12-07, same seed and words): with
# both references the output merges the two — the figure centred, the
# card's four shapes around it; with either reference dropped the
# picture changes visibly (arrangement, rotation and figure placement
# all move), though the model redraws the named shapes from the words
# rather than losing them — the case proves the references condition
# the result, not that the words alone couldn't name the content. An
# unenumerated version of this ask was tried and dropped: "the shapes
# from the second reference picture" alone pulled nothing from the
# card at all — the output was the figure by itself, references or
# not. This is the gap Vira flagged, 2026-12-07: the case was labelled
# multi-reference but fed no references at all, and the saved graph had
# no reference inputs to feed — both halves are fixed with this PR;
# the graph now wires up to three reference slots the way the Klein
# edit file does.
MULTI_REF_PROMPT = ("The standing figure from the first reference picture, with the "
                    "four flat shapes from the second reference picture arranged "
                    "around it — a red square, a blue circle, a yellow triangle "
                    "and a purple rectangle — on a plain magenta background, flat "
                    "colours, simple shapes, clean edges, no text.")

# Driver kind -> (prompt, negative). Kinds absent here have no prompt to
# give: review asks REVIEW_ASK; mesh, refine and denoise take no text
# prompt at all (their saved workflows have no prompt input).
_KIND_ASK = {"still": (STILL_PROMPT, STILL_NEGATIVE),
             "multi-ref-still": (MULTI_REF_PROMPT, STILL_NEGATIVE),
             "edit": (EDIT_PROMPT, None),
             "inpaint": (INPAINT_PROMPT, None),
             "wang-tile": (WANG_PROMPT, None),
             "tile": (TILE_PROMPT, None),
             "audio": (AUDIO_PROMPT, None),
             "video": (VIDEO_PROMPT, None)}

# Per-workflow asks, where two workflows of one kind need different words:
# both frames workflows condition on the guide, but one redraws it as a
# single drawing and the other draws a strip of frames from it.
_WORKFLOW_ASK = {"guide-redraw": GUIDE_REDRAW_PROMPT,
                 "frames-2d": FRAMES_STRIP_PROMPT}

# Per-workflow judges, where a kind's usual judge does not fit what the
# workflow makes: frames-2d's product is a strip of frames, and a single
# figure's silhouette check is a bar no correct strip can clear — the
# strip judge checks the strip as a strip. Guide-keeping proof stays
# with guide-redraw, whose case keeps the guide judge and its bars.
_WORKFLOW_JUDGE = {"frames-2d": "strip"}


@dataclass
class Case:
    id: str                      # workflow:<id> or action:<name>
    kind: str                    # "workflow" | "action"
    label: str
    workflows: tuple[str, ...]   # catalog workflow ids the case exercises
    models: tuple[str, ...]      # weight files the case loads
    judge: str                   # a key of verdicts.JUDGES ("video" = existence only, unjudged)
    color: bool = True           # colour expected in the output (the saturation floor applies)
    skip: str | None = None      # declared untested, with the reason coverage shows
    run: dict = field(default_factory=dict)
    base: str | None = None      # the base model/checkpoint among `models`, when one is known
                                 # (the catalog lists it first); the scheduler groups on it
    fingerprint: str = ""

    def describe(self) -> str:
        return self.label


def declarations() -> dict:
    if not DECL_FILE.is_file():
        return {"workflows": {}, "actions": []}
    doc = yamlio.load(DECL_FILE) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"{DECL_FILE.name}: the smoke declarations must be a mapping")
    return {"workflows": dict(doc.get("workflows") or {}), "actions": list(doc.get("actions") or [])}


def _hash(payload: object) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _file_hash(path: Path | None) -> str:
    if path is None or not path.is_file():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _run_size(w: dict, decl: dict) -> tuple[int, int] | None:
    """The smallest sane run size that does not change what is being tested:
    a declared size wins; a model with a native pool runs at its pool (running
    SDXL at 512 would test a size it was never made for); anything else that
    takes a size runs at 512. Workflows without size inputs get None."""
    inputs = {i[3:] for i in w.get("inputs") or []}
    if not {"width", "height"} <= inputs:
        return None
    if decl.get("size"):
        return (int(decl["size"][0]), int(decl["size"][1]))
    native = w.get("native_px")
    if native:
        side = min(int(native), 1024)
        return (side, side)
    return (512, 512)


def _workflow_case(w: dict, decl: dict) -> Case:
    kind = w["kind"]
    inputs = {i[3:] for i in w.get("inputs") or []}
    # Which fixture pictures the run feeds, by kind: a still is text-only (its
    # base rigging); a multi-ref still gets the two references its ask
    # needs; an edit works on the card; a multi-view mesh gets a
    # genuinely different view per slot it declares (front, left, back,
    # right — the same figure drawn four ways, never one view four times);
    # a refine also gets a mesh of the same figure its picture shows; a
    # video gets the silhouette as its first frame, the way production's
    # video path feeds a subject's picture.
    pictures: list[str] = []
    if kind in ("edit", "review"):
        pictures = ["card"]
    elif kind == "multi-ref-still":
        # Two references, in slot order: the figure (DD:image) and the
        # card (DD:image2) — the ask above needs both. A third slot
        # stays empty and is dropped at run time, as in production.
        pictures = ["silhouette", "card"]
    elif kind == "denoise":
        # The noised card, never the clean one: denoising a clean picture
        # proves almost nothing. The judge compares the flat areas' noise
        # before and after (see the `denoise` judge in runner.py).
        pictures = ["noised_card"]
    elif kind == "inpaint":
        pictures = ["card"]
    elif kind == "frames":
        pictures = ["guide"]
    elif kind == "wang-tile":
        pictures = ["grass", "stone"]
    elif kind == "mesh":
        pictures = (["view_front", "view_left", "view_back", "view_right"]
                    if "image4" in inputs else ["silhouette"])
    elif kind == "refine":
        pictures = ["silhouette"]
    elif kind == "video":
        pictures = ["silhouette"]
    prompt, negative = _KIND_ASK.get(kind, (None, None))
    if w["id"] in _WORKFLOW_ASK:
        prompt = _WORKFLOW_ASK[w["id"]]
    if kind == "review":
        prompt = REVIEW_ASK
    run = {"driver_kind": kind, "workflow": w["id"], "size": _run_size(w, decl),
           "pictures": pictures, "mask": "mask" if "mask" in inputs and kind in ("inpaint", "wang-tile") else None,
           "mesh": "figure_mesh" if kind == "refine" else None,
           "prompt": prompt,
           "seconds": 2.0 if kind == "audio" else None}
    if kind == "review":
        # The review judge's expectation: the words a correct answer to
        # REVIEW_ASK names, from the card fixture the case feeds. Part of
        # the definition, so a card change re-proves the case.
        run["expect"] = {"shapes": list(fixtures.CARD_SHAPES),
                         "colours": list(fixtures.CARD_COLOURS)}
    if kind == "denoise":
        # The noise level the case feeds, from the fixture: part of the
        # definition, so retuning the noise re-proves the case.
        run["expect"] = {"noise_sigma": fixtures.NOISE_SIGMA}
    if w["id"] == "frames-2d":
        run["frames"] = FRAMES_COUNT
    # Only a case that overrides the recipe's negative carries the key: the
    # run dict is fingerprinted, and a case whose ask did not change must
    # keep the fingerprint it already had.
    if negative is not None:
        run["negative"] = negative
    payload = {"file": _file_hash(shared("workflows") / w["file"]) if w.get("file") else "missing",
               "row": {k: w.get(k) for k in ("id", "kind", "file", "inputs", "models", "native_px")},
               "run": run, "decl": decl}
    files = tuple((w.get("models") or {}).get("files") or [])
    return Case(id=f"workflow:{w['id']}", kind="workflow", label=w["label"],
                workflows=(w["id"],), models=files, base=files[0] if files else None,
                judge=_WORKFLOW_JUDGE.get(w["id"], _KIND_JUDGE.get(kind, "picture")),
                skip=(decl.get("skip") or None),
                run=run, fingerprint=_hash(payload))


def _action_expect(action: str) -> dict:
    """What a picture-operation case's judge holds its output to, derived
    from the fixtures the case feeds — part of the case's definition, so
    a fixture change re-proves the case (the review case's precedent)."""
    if action == "majority-vote":
        return {"speckle": list(fixtures.BLOCKS_SPECKLE)}
    if action == "unfake":
        return {"grid": list(fixtures.FAKE_GRID)}
    if action == "lone-cleanup":
        return {"cleaned": len(fixtures.SPECKLED_PLANTED),
                "planted": [list(p) for p in fixtures.SPECKLED_PLANTED],
                "spared": list(fixtures.SPECKLED_SPARED)}
    if action == "correct":
        # The starter checks' fix for the seeded review's missed check
        # (catalog/checks.yaml, role `isolated`): the prompt gains the
        # magenta sentence, the negative gains the scenery words.
        return {"gain": "flat magenta background", "negative_gain": "scenery"}
    return {}


def _action_case(decl: dict) -> Case:
    action = str(decl["action"])
    spec = catalog.actions().get(action) or {}
    # The workflows the action's kind can pick: coverage by family, so the case
    # names the models its runs may load (the pick depends on the profile).
    kind = spec.get("workflow_kind")
    workflows = tuple(w["id"] for w in catalog.workflows() if kind and w["kind"] == kind and w.get("file"))
    models = tuple(sorted({f for w in catalog.workflows() if w["id"] in workflows
                           for f in (w.get("models") or {}).get("files") or []}))
    judge = {"tile": "tile", "wang": "wang", "body": "mesh", "smooth": "mesh",
             "pixel": "pixel", "frame": "frame", "majority-vote": "majority",
             "palette-snap": "palette", "unfake": "unfake", "lone-cleanup": "lone",
             "outline": "outline", "shade-steps": "shades", "normal-map": "normal",
             "proportion": "check", "correct": "correct"}.get(action, "picture")
    # Declared inputs: an argument fed from a fixture, or from a saved
    # workflow file ("workflow:<id>", resolved to its file here so the
    # fingerprint names it). The runner copies the file into the scratch
    # game and passes its path as that argument.
    inputs: dict[str, str] = {}
    for arg, source in (decl.get("inputs") or {}).items():
        source = str(source)
        if source.startswith("workflow:"):
            row = catalog.workflow(source.split(":", 1)[1]) or {}
            if not row.get("file"):
                raise ValueError(f"smoke case {action}: no saved workflow file for {source}")
            inputs[str(arg)] = f"workflow-file:{row['file']}"
        else:
            inputs[str(arg)] = source
    run = {"action": action, "type": str(decl["type"]), "step": str(decl["step"]),
           "args": dict(decl.get("args") or {}), "data": dict(decl.get("data") or {}),
           "setup": list(decl.get("setup") or []), "inputs": inputs,
           "offer": bool(decl.get("offer")), "palette": [list(c) for c in decl.get("palette") or []],
           "expect": _action_expect(action)}
    # The base model is known only when the action's whole family shares one
    # (tile, wang); a family spanning several bases (generate, body) leaves it
    # unknown rather than guessed — the scheduler groups on what is known.
    bases = {(catalog.workflow(wid).get("models") or {}).get("files", [None])[0]
             for wid in workflows if catalog.workflow(wid)}
    return Case(id=f"action:{action}", kind="action",
                label=f"{spec.get('label', action)} (studio action)", workflows=workflows,
                models=models, base=bases.pop() if len(bases) == 1 else None,
                judge=judge, run=run,
                fingerprint=_hash({"decl": decl, "workflows": workflows, "models": models,
                                   "inputs": run["inputs"], "expect": run["expect"]}))


def derive_cases() -> list[Case]:
    """Every smoke case: one per saved workflow, plus the declared action cases.
    A workflow with no saved file gets no case — coverage reports it as missing."""
    decls = declarations()
    out: list[Case] = []
    for w in catalog.workflows():
        if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
            continue
        out.append(_workflow_case(w, dict(decls["workflows"].get(w["id"]) or {})))
    for decl in decls["actions"]:
        out.append(_action_case(decl))
    return out


def case_by_id(cases: list[Case], name: str) -> Case | None:
    """A case by its full id, or by the bare workflow id / action name."""
    for case in cases:
        if case.id == name or case.id.split(":", 1)[1] == name:
            return case
    return None
