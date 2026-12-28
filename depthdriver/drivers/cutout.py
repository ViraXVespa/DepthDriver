"""Cut one finished character picture into a 2D cutout rig (docs/design/cutout-rig.md).

The recipe, in DepthDriver's own terms (the SpriteKiln audit's workflow 27 supplied the
idea only — SpriteKiln is GPL v3.0, so nothing of its code or workflow JSON is used):

1. The parts are named, in back-to-front draw order. Nothing guesses the list.
2. A segmentation workflow (SAM 3, ``sam3-segment``) finds each named part and saves
   its mask. Where two parts' masks claim one pixel, the front part owns it — the back
   part is hidden there in the original.
3. An edit workflow redraws each part complete. The run works on a crop around
   the part (its found box, grown by three fifths on each side) showing only the
   part's visible pixels on the flat key colour, so the model invents the areas
   other parts hid — a crop, not the whole canvas, because an edit model given a
   mostly empty canvas composes a new picture in the empty space instead of
   finishing the part (seen live: a second head drawn under the first). The crop
   is pasted back at its offset, so the layers still align by construction. The
   finished layer is the completion with the part's visible pixels pasted back
   over it from the original, byte for byte — visible pixels never change.
4. Pixels no named part claims go to a ``rest`` layer at the back, so the layers
   (rest first, then the parts in draw order) stack back into the original picture.

Out: one full-canvas PNG per part plus ``rest.png``, a ``stack.png`` of the layers
composited back together (the proof they align), and ``parts.json`` — each part's
file, draw order, box and pivot guess (the part pixel nearest the whole figure's
centre: where a limb meets the body is the joint it turns around), the data an
engine 2D skeleton (Godot Skeleton2D) imports.

A part the segmentation finds nothing for is a plain-words failure, never a silent
empty layer. A part whose completion run fails keeps its visible pixels only and
says so in the report — the rig is still usable, that part just has nothing behind
its visible area. A part whose slug is a file the rig itself writes in that folder
(``rest`` and ``stack``) is refused in the same words as two parts that would share
a layer file, before anything is written over those files.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.comfy.client import ComfyError
from depthdriver.drivers import run as runner
from depthdriver.imaging import _mask

SEGMENT_WORKFLOW = "sam3-segment"
KEY = (255, 0, 255)
_SLUG_OK = re.compile(r"[^a-z0-9]+")
_SPLIT = re.compile(r"[\n,;]+")
_COUNT = re.compile(r"^(.+?)\s*:\s*(\d+)$")  # `boot:2`: SAM 3.1 finds up to two


class CutoutError(ValueError):
    pass


def parse_parts(text: object) -> list[str]:
    """Part names from the caller's words: split on lines, commas and semicolons,
    trimmed, empties and repeats dropped (the first spelling wins). The order is
    the draw order, back to front — it is never re-sorted."""
    out: list[str] = []
    for chunk in _SPLIT.split(str(text or "")):
        name = " ".join(chunk.split())
        if name and name.lower() not in {p.lower() for p in out}:
            out.append(name)
    return out


def slug(name: str) -> str:
    return _SLUG_OK.sub("-", name.lower()).strip("-") or "part"


def keyed(image: Image.Image) -> Image.Image:
    """The picture as RGBA with a real alpha. A picture with no real alpha is
    keyed on its border colour first (the house key), so a character drawn on
    a flat ground cuts the same way as one saved with transparency. "No real
    alpha" includes the near-opaque alpha some workflows save (every value in
    the 250s, never near 0): that is not a cutout, and treating it as one
    makes the whole rectangle the silhouette."""
    im = image.convert("RGBA")
    if im.getextrema()[3][0] >= 240:
        from depthdriver.imaging.key import key_simple

        im, _info = key_simple(im)
    return im


def _clean(mask: np.ndarray) -> np.ndarray:
    """Drop speck components: anything under a hundredth of the mask's own area
    (and under 8 px) is segmentation noise, not part of the part."""
    if not mask.any():
        return mask
    n, lab, areas, _touch = _mask.components(mask)
    keep = [i for i in range(1, n + 1) if areas[i] >= max(8, 0.01 * mask.sum())]
    return np.isin(lab, keep) if keep else np.zeros_like(mask)


def _box(mask: np.ndarray) -> list[int] | None:
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1 - int(xs.min()), int(ys.max()) + 1 - int(ys.min())]


def _pivot(mask: np.ndarray, centroid: tuple[float, float]) -> list[int] | None:
    """The mask pixel nearest the figure's centre — a joint guess, recorded as one."""
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    d = (xs - centroid[0]) ** 2 + (ys - centroid[1]) ** 2
    i = int(np.argmin(d))
    return [int(xs[i]), int(ys[i])]


def segment_prompt(part: str) -> str:
    """The ask the segment run is given for one part: the part named in
    the context of the whole it is cut from (issue #2954). SAM 3.1's text
    encoder reads a short noun phrase of at most 32 tokens; a sentence of
    instructions made it mask the whole character for every part (#3046)."""
    m = _COUNT.match(part)
    if m:
        return f"{m.group(1)} of the character:{m.group(2)}"
    return f"{part} of the character"


SAME_MASK = 0.9  # two parts' masks overlapping this much are one mask


def _same_masks(raw: dict[str, np.ndarray]) -> list[str]:
    """The parts whose masks are all but the same as another part's."""
    names = list(raw)
    same: list[str] = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            union = np.count_nonzero(raw[a] | raw[b])
            if union and np.count_nonzero(raw[a] & raw[b]) / union >= SAME_MASK:
                same += [n for n in (a, b) if n not in same]
    return same


def completion_prompt(part: str) -> str:
    """What the edit run is asked for, in the shape the edit cases proved: one named
    change, everything else protected."""
    part = _COUNT.sub(r"\1", part)
    return (f"Show only the {part} of this character, complete and whole, including the parts of the "
            f"{part} that are hidden behind the body. Keep the visible {part} exactly as it is, "
            f"remove everything else, and keep the background one flat magenta colour.")


def build_rig(game, image_path: Path, parts: list[str], *, dest: Path, type_id: str = "character",
              step: str = "animation", subject: str | None = None, client=None, seed: int | None = None,
              edit_workflow: str | None = None, cancelled=None, progress=None,
              allow_extension: bool = True) -> dict:
    """Run the whole recipe and write the rig under `dest`. Returns the report:
    {parts: [...parts data...], files, problems, runs: [(plan, path), ...]}.

    `progress` is an optional callable(stage_text, percent) the studio handler
    wires to its job; the CLI and tests call without it.

    `allow_extension` is the rig setup's answer to whether a part's
    completion may extend past the original silhouette (issue #1920,
    the Author's ruling of 2026-12-13: it depends on the scenario, so
    the allowance comes from the setup that produced the rig, never
    from a hard-coded answer here). Extension is always measured and
    named in the report either way; with the allowance off it is a
    problem. A completion repainting pixels inside the silhouette
    that are not its own is a problem in every scenario — stacked
    back, the picture there is no longer the original."""
    def say(text: str, pct: int) -> None:
        if progress:
            progress(text, pct)

    parts = [str(p).strip() for p in parts if str(p).strip()]
    if not parts:
        raise CutoutError("name the parts first, in back-to-front draw order")
    if len(parts) > 24:
        raise CutoutError("at most 24 parts in one rig")
    # rest.png and stack.png are this function's own files in the rig folder
    # (parts.json is not a part-layer name). A part slug that matches one is
    # the same clash as two parts sharing a layer, so it takes that refusal
    # and nothing is written over the rig's file (issue #1877).
    seen_slugs: dict[str, str] = {
        "rest": "the rig's own rest.png",
        "stack": "the rig's own stack.png",
    }
    for part in parts:
        key = slug(part)
        if key in seen_slugs:
            raise CutoutError(f"{part!r} and {seen_slugs[key]!r} would be written to the same "
                              f"layer file ({key}.png) — name them so each part keeps its own")
        seen_slugs[key] = part
    dest = Path(dest)
    work = dest / "work"
    work.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(image_path) as im:
            was_opaque = im.convert("RGBA").getextrema()[3][0] >= 240
            original = keyed(im)
            original.load()
    except (OSError, ValueError):
        raise CutoutError(f"{Path(image_path).name} is not a picture DepthDriver can open") from None
    arr = np.asarray(original).astype(np.int32)
    alpha = arr[:, :, 3]
    silhouette = alpha >= 128
    if not silhouette.any():
        raise CutoutError("the picture has no character in it: every pixel is transparent after keying")
    if was_opaque and silhouette.mean() >= 0.995:
        raise CutoutError("the picture has no outline to cut: it is one solid rectangle, with no "
                          "transparency and no flat key colour behind the character for the keyer "
                          "to cut away. Use the picture the body step saved (it carries transparency), "
                          "or a copy of the character on the flat key colour.")
    ys, xs = np.nonzero(silhouette)
    centroid = (float(xs.mean()), float(ys.mean()))
    source = work / "source.png"
    original.save(source)

    runs: list = []
    problems: list[str] = []
    raw: dict[str, np.ndarray] = {}
    total = len(parts)
    for i, part in enumerate(parts):
        say(f"Finding the {part}", 5 + int(40 * i / total))
        plan = runner.run(game, "segment", workflow=SEGMENT_WORKFLOW, client=client,
                          dest=work / f"segment-{slug(part)}", type_id=type_id, step=step,
                          subject=subject, images=[source], prompt=segment_prompt(part),
                          seed=seed, cancelled=cancelled)
        runs.append((plan, plan.dest))
        with Image.open(plan.dest) as im:
            mask = np.asarray(im.convert("L")) > 127
        if mask.shape != silhouette.shape:
            raise CutoutError(f"the segmentation of the {part} came back at a different size than the picture")
        raw[part] = _clean(mask)
        if not raw[part].any():
            raise CutoutError(f"the segmentation found no {part} in the picture — "
                              f"check the name against what the picture shows")

    same = _same_masks(raw)
    if same:
        raise CutoutError(f"the segmentation found the same area for {', '.join(same)} — "
                          "name each part by what it looks like, such as shirt or boot")

    # Front parts own the pixels they share with parts behind them.
    visible: dict[str, np.ndarray] = {}
    claimed_front = np.zeros_like(silhouette)
    for part in reversed(parts):
        visible[part] = raw[part] & ~claimed_front
        claimed_front |= raw[part]
    claimed_any = claimed_front

    repaint = None
    if game is not None:
        try:
            recipe = game.recipe(type_id, step) or {}
            chosen = runner.choose(game, "edit", workflow=edit_workflow, recipe_model=recipe.get("model"),
                                   recipe_override=bool(recipe.get("model_override")))
            if runner.is_sd_repaint(chosen):
                repaint = chosen["id"]
        except runner.RunError:
            pass  # the completion run below names the refusal
    if repaint:
        problems.append(f"no part was completed: {repaint} repaints a picture and cannot follow "
                        "the completion ask, so each layer holds the visible part only")

    entries: list[dict] = []
    for i, part in enumerate(parts):
        say(f"Completing the {part}", 50 + int(40 * i / total))
        vis = visible[part]
        if not vis.any():
            problems.append(f"the {part} has no pixels of its own — everything the finder gave it is "
                            f"covered by a part in front of it, so its layer is the edit model's "
                            f"invention from the name alone; treat it as a sketch, not a cut")
        elif vis.sum() < 64:
            problems.append(f"the {part} has only {int(vis.sum())} pixels of its own — the finder "
                            f"all but missed it, so its layer is mostly the edit model's invention; "
                            f"treat it as a sketch, not a cut")
        layer = np.zeros_like(arr)
        layer[vis] = arr[vis]
        completed = False
        # The completion runs on a crop around the part's found box, grown by
        # three fifths (at least 24 px) on each side: room to invent the hidden
        # stretch, not a whole empty canvas to compose a new picture in.
        bys, bxs = np.nonzero(raw[part])
        bx0, by0, bx1, by1 = int(bxs.min()), int(bys.min()), int(bxs.max()) + 1, int(bys.max()) + 1
        mx = max(24, int(0.6 * (bx1 - bx0)))
        my = max(24, int(0.6 * (by1 - by0)))
        cx0, cy0 = max(0, bx0 - mx), max(0, by0 - my)
        cx1, cy1 = min(arr.shape[1], bx1 + mx), min(arr.shape[0], by1 + my)
        canvas = work / f"canvas-{slug(part)}.png"
        flat = np.zeros((cy1 - cy0, cx1 - cx0, 4), dtype=np.int32)
        flat[:, :] = (KEY[0], KEY[1], KEY[2], 255)
        sub_vis = vis[cy0:cy1, cx0:cx1]
        flat[sub_vis] = arr[cy0:cy1, cx0:cx1][sub_vis]
        Image.fromarray(flat.astype(np.uint8), "RGBA").convert("RGB").save(canvas)
        if not repaint:
            try:
                plan = runner.run(game, "edit", workflow=edit_workflow, client=client,
                                  dest=work / f"edit-{slug(part)}", type_id=type_id, step=step,
                                  subject=subject, images=[canvas], prompt=completion_prompt(part),
                                  seed=seed, cancelled=cancelled, solo=True)
                runs.append((plan, plan.dest))
                with Image.open(plan.dest) as im:
                    done = keyed(im.convert("RGB"))
                    done.load()
                if done.size != (cx1 - cx0, cy1 - cy0):
                    done = done.resize((cx1 - cx0, cy1 - cy0), Image.LANCZOS)
                done_arr = np.asarray(done).astype(np.int32)
                comp = done_arr[:, :, 3] >= 128
                layer[cy0:cy1, cx0:cx1][comp] = done_arr[comp]
                layer[vis] = arr[vis]  # the visible pixels are the original's, byte for byte
                completed = bool(comp.any())
                if not completed:
                    problems.append(f"the {part}'s completion came back empty — the edit model returned "
                                    f"only the flat key colour, no part; its layer holds the visible part only")
            except (ValueError, ComfyError) as exc:
                problems.append(f"the {part} was not completed ({exc}); its layer holds the visible part only")
        out = dest / f"{slug(part)}.png"
        Image.fromarray(layer.astype(np.uint8), "RGBA").save(out)
        layer_mask = layer[:, :, 3] >= 128
        entries.append({"name": part, "file": out.name, "order": i,
                        "box": _box(layer_mask), "pivot": _pivot(vis if vis.any() else layer_mask, centroid),
                        "completed": completed, "visible_px": int(vis.sum())})

    rest = np.zeros_like(arr)
    rest_mask = silhouette & ~claimed_any
    rest[rest_mask] = arr[rest_mask]
    rest_path = dest / "rest.png"
    Image.fromarray(rest.astype(np.uint8), "RGBA").save(rest_path)

    say("Stacking the layers back together", 95)
    stack = Image.fromarray(rest.astype(np.uint8), "RGBA")
    layers: list[tuple[str, np.ndarray]] = []
    topmost = np.full(silhouette.shape, -1, dtype=np.int32)
    for li, entry in enumerate(entries):
        with Image.open(dest / entry["file"]) as im:
            layer_im = im.convert("RGBA")
        stack.alpha_composite(layer_im)
        layer_arr = np.asarray(layer_im).astype(np.int32)
        layers.append((entry["name"], layer_arr))
        topmost[layer_arr[:, :, 3] >= 128] = li
    stack_path = dest / "stack.png"
    stack.save(stack_path)
    # The stack proof (issue #1920): measured over the whole canvas,
    # alpha included — the layers' promise is that they stack back
    # into the original picture, everywhere, not only inside the
    # silhouette. Differences inside the silhouette are a problem in
    # every scenario, named by the part whose layer paints pixels
    # that are not the original's there. Differences outside are
    # extension: always counted and named, and a problem when the
    # setup's allowance is off.
    diff = np.abs(np.asarray(stack).astype(np.int32) - arr)
    differs = diff.max(axis=2) > 0
    worst = int(diff.max()) if differs.any() else 0
    inside = differs & silhouette
    outside = differs & ~silhouette
    inside_px = int(inside.sum())
    outside_px = int(outside.sum())
    if inside_px:
        for name, layer_arr in layers:
            painted = (layer_arr[:, :, 3] >= 128) & inside & (np.abs(layer_arr - arr).max(axis=2) > 0)
            if painted.any():
                problems.append(f"the {name} repaints {int(painted.sum())} pixels inside the "
                                f"character that are not the {name}'s — stacked back, the picture "
                                "differs from the original there")
    extension_parts: list[str] = []
    for li, (name, layer_arr) in enumerate(layers):
        if ((topmost == li) & outside).any():
            extension_parts.append(name)
    if outside_px and not allow_extension:
        for name in extension_parts:
            problems.append(f"the {name} extends past the character's outline, and this rig's "
                            "setup does not allow extension — stacked back, those pixels are "
                            "not in the original")

    doc = {"schema": "dd.cutout/1", "source": Path(image_path).name,
           "canvas": [original.width, original.height],
           "parts": entries,
           "rest": {"file": rest_path.name, "order": -1, "box": _box(rest_mask),
                    "visible_px": int(rest_mask.sum())}}
    (dest / "parts.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return {"status": "pass" if not problems else "partial", "parts": entries, "rest": doc["rest"],
            "canvas": doc["canvas"], "stack_max_diff": worst,
            "stack_inside_px": inside_px, "stack_outside_px": outside_px,
            "extension_parts": extension_parts,
            "problems": problems, "runs": runs,
            "files": {"parts": [str(dest / e["file"]) for e in entries], "rest": str(rest_path),
                      "stack": str(stack_path), "data": str(dest / "parts.json")}}


__all__ = ["SEGMENT_WORKFLOW", "CutoutError", "build_rig", "completion_prompt", "keyed", "parse_parts", "slug"]
