"""The style gate: a generated picture checked against a locked
style profile, on the picture as generated — before the finish
touches it.

A game's look is a lock (style-packs.md): a prompt, an avoid-list,
reference pictures, a palette, LoRAs. What the lock never carried
was measurable terms, and nothing checked a generation against the
ones it implied. The production findings log's observation #7 is
the cost: "generation cannot hold NES fidelity by prompt: every
generator round drifted toward detailed illustration; fidelity only
held via the mandatory post-pass." The post-pass — downscale to
the grid, snap to the shared palette, upscale — homogenises: a
drifted set and a faithful set come out of it looking like one
style, so the finish was the only thing standing between a drifted
generation and a style-consistency claim, and it certifies quietly.
This module is the missing instrument, in the marker gate's
tradition: pure image work, no model, no GPU, verdicts in the
Verify shape with the numbers published.

* **The profile is data** — a grid (the cell grid the art must
  survive, as the finish's own downscale defines it), a palette cap
  (the most effective colours the style allows), the locked palette
  itself where the style has one, and the bands each measure is
  judged against. It rides in a spec file or on a subject record
  (`profile_from_subject`), it is **derived from reference frames**
  (`profile_from_refs`: the palette the references actually use,
  at the share a colour must cover to count as the style's rather
  than an accident), and the game's style lock contributes its
  resolved palette (`profile_from_lock`).
* **The measures are taken pre-finish**, on the generation as the
  route delivered it:
  - *effective colours* — the distinct colours covering at least a
    speck-floor share of the figure, against the cap. A detailed
    illustration carries hundreds; a locked style carries its
    palette.
  - *speck share* — the share of the figure carried by colours
    below the speck floor: the mass the effective-colour count
    cannot see. A locked style's figure is its palette colours at
    real shares; a figure carried by specks is fine detail wearing
    the count's blind spot, so the share is judged against its
    own band.
  - *detail loss* — the picture forced onto the locked grid by the
    finish's own majority vote (flatfinish.majority_downscale),
    rendered back at the picture's size: the share of figure pixels
    that do not survive. Detail the grid cannot hold is detail the
    style never had. The vote follows the picture's own shape, as
    the finish's does; a picture whose shape is not the grid's is
    named for its shape, never folded into this number. And a
    picture already at the grid's own resolution gives the vote
    nothing to destroy — its detail loss is not 0 but unmeasured,
    and the verdict says so.
  - *off-palette share* — the share of figure pixels whose nearest
    locked colour (in OKLab) sits beyond the palette tolerance.
    A profile carrying no palette (a file-path palette locks the
    grid and cap alone) takes no such measure, and the verdict
    names the measure as not taken rather than passing in silence.
* **Conditioning is the profile's other half** — `conditioning`
  turns the profile into the words and reference terms a generation
  ask can carry (the grid, the cap, the palette named), so the lock
  a generation is checked against is the same data the ask was
  built from. The routes' own conditioning (the lock's prompt,
  refs and LoRAs, style/compose.py) is unchanged; the profile gives
  it measurable terms to state.

Measured on the production record while this was built: the
remake's finished smith key reads 16 effective colours and 0.087
detail loss against the 256x144 grid; the raw generator frame of
the same subject reads 166 effective colours, 0.343 detail loss,
and 0.657 of its figure off the refs-derived palette — the drift
finding #7 logged, as numbers, on the gate that now names it.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import STYLEGATE_NOT_PROVEN, not_proven

from . import flatfinish
from .color import rgb_to_oklab
from .imgio import hex_of

# A colour must cover this share of the figure to count toward the
# effective colour count — below it, a colour is a speck (a stray
# pixel, an antialiasing fringe), not a colour the style used.
SPECK_SHARE = 0.0002
# Default bands, stated as shares. The detail-loss default sits
# between the production record's two sides: faithful art measured
# 0.017–0.087 under the grid render, the drifted generator frame
# 0.343. The palette defaults likewise: the faithful key reads
# 0.002 off-palette at this tolerance, the drifted frame 0.657.
DEFAULT_MAX_DETAIL_LOSS = 0.20
DEFAULT_MAX_OFF_PALETTE = 0.10
# The speck band: the share of the figure that may sit in colours
# below the speck floor before the effective-colour count stops
# describing the figure. Past half, the count certifies a minority
# of the picture — the majority is specks, which is fine detail by
# another name.
DEFAULT_MAX_SPECK_SHARE = 0.5
DEFAULT_PALETTE_TOL = 0.08  # OKLab distance to the nearest locked colour
# A colour must cover this share of its own reference frame to
# enter a derived palette.
DEFAULT_REF_SHARE = 0.005

_BANDS = ("max_detail_loss", "max_off_palette", "max_speck_share",
          "palette_tol")


def _hex_colour(value) -> tuple[int, int, int]:
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) == 6:
            try:
                return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
            except ValueError:
                pass
    if isinstance(value, (list, tuple)) and len(value) == 3:
        rgb = tuple(int(v) for v in value)
        if all(0 <= v <= 255 for v in rgb):
            return rgb
    raise ValueError(f"not a colour: {value!r} — a #rrggbb word or an "
                     "[r, g, b] triple")


def parse_palette(value) -> list[tuple[int, int, int]]:
    """A palette out of data: a list of colours, or one string of
    hex words separated by commas, spaces or newlines (the shape a
    style lock's palette string takes when it is a hex list)."""
    if value is None or value == "":
        return []
    if isinstance(value, str):
        words = value.replace(",", " ").split()
        return [_hex_colour(w) for w in words]
    if isinstance(value, (list, tuple)):
        return [_hex_colour(v) for v in value]
    raise ValueError(f"a palette is a list of colours or a hex string, "
                     f"not {type(value).__name__}")


def validate_profile(data) -> dict:
    """A style profile checked as data: {grid: [w, h], palette_cap,
    palette, max_detail_loss, max_off_palette, max_speck_share,
    palette_tol}. The grid and the cap are the lock's hard terms
    and are required; the palette may be empty (the palette measure
    then does not run, and the verdict names it as not taken); the
    bands default to the module's stated defaults."""
    if not isinstance(data, dict):
        raise ValueError("a style profile is an object: {grid: [w, h], "
                         "palette_cap: n, palette: [...], ...}")
    grid = data.get("grid")
    if (not isinstance(grid, (list, tuple)) or len(grid) != 2
            or not all(isinstance(v, int) and v > 0 for v in grid)):
        raise ValueError("a style profile names its grid: [width, height] "
                         "in cells, both positive")
    cap = data.get("palette_cap")
    if not isinstance(cap, int) or cap < 1:
        raise ValueError("a style profile names its palette_cap: the most "
                         "effective colours the style allows, at least 1")
    out = {"grid": [int(grid[0]), int(grid[1])], "palette_cap": int(cap),
           "palette": parse_palette(data.get("palette"))}
    for band in _BANDS:
        value = data.get(band)
        if value is None:
            value = {"max_detail_loss": DEFAULT_MAX_DETAIL_LOSS,
                     "max_off_palette": DEFAULT_MAX_OFF_PALETTE,
                     "max_speck_share": DEFAULT_MAX_SPECK_SHARE,
                     "palette_tol": DEFAULT_PALETTE_TOL}[band]
        value = float(value)
        if value < 0 or (band != "palette_tol" and value > 1):
            raise ValueError(f"{band} is a share between 0 and 1, "
                             f"not {value}")
        out[band] = value
    return out


def profile_from_subject(doc) -> dict | None:
    """The locked style profile a subject record carries, or None:
    a top-level `style` object, a `style` facet, or a style
    section's data — the store's own shapes, read in that order
    (the marker gate's homes, for the style lock's terms)."""
    if not isinstance(doc, dict):
        return None
    candidates = [doc.get("style")]
    facets = doc.get("facets")
    if isinstance(facets, dict):
        candidates.append(facets.get("style"))
    sections = doc.get("sections")
    if isinstance(sections, dict):
        section = sections.get("style")
        if isinstance(section, dict):
            data = section.get("data")
            if isinstance(data, dict):
                candidates.append(data.get("style"))
    for cand in candidates:
        if isinstance(cand, dict) and cand.get("grid"):
            return validate_profile(cand)
    return None


def load_spec(data) -> dict:
    """A style profile out of a spec document: a bare profile
    object, a {style: {...}} object, or a subject record carrying
    one."""
    if isinstance(data, dict):
        found = profile_from_subject(data)
        if found is not None:
            return found
        if "style" in data and isinstance(data["style"], dict):
            return validate_profile(data["style"])
        return validate_profile(data)
    raise ValueError("the spec holds no style profile — a {grid, "
                     "palette_cap, ...} object, a {style: {...}} "
                     "object, or a subject record carrying one")


def _figure(im: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """(rgba array with clear pixels zeroed, figure mask): the
    figure is the opaque pixels (alpha >= 128, the flat finish's
    threshold); a picture with no transparency is all figure."""
    arr = np.array(im.convert("RGBA"))
    arr[arr[..., 3] == 0] = 0
    return arr, arr[..., 3] >= 128


def _effective_colours(px: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """(colours, counts, effective): the distinct colours of a
    figure's pixels, and how many of them cover at least the speck
    floor — the count the cap is judged against."""
    colours, counts = np.unique(px, axis=0, return_counts=True)
    floor = max(1, int(SPECK_SHARE * len(px)))
    return colours, counts, int((counts >= floor).sum())


def profile_from_refs(images, *, grid, palette_cap=None,
                      ref_share: float = DEFAULT_REF_SHARE,
                      **bands) -> dict:
    """A profile derived from reference frames: the locked palette
    is the union of the colours covering at least `ref_share` of
    their own frame (a colour the references barely use is an
    accident of one frame, not the style's working set), and the
    cap defaults to the most effective colours any single
    reference uses — so a reference never fails the cap its own
    derivation set, while its minor colours outside the shared
    palette are left to the off-palette band, where they belong.
    The grid is the caller's — the references show the style's
    colours, not its cell geometry."""
    if not images:
        raise ValueError("deriving a profile needs at least one "
                         "reference frame")
    if not 0 < ref_share <= 1:
        raise ValueError("ref_share is a share between 0 and 1")
    palette: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int, int]] = set()
    worst = 0
    for im in images:
        _arr, figure = _figure(im)
        px = _arr[figure][:, :3]
        if len(px) == 0:
            continue
        colours, counts, effective = _effective_colours(px)
        worst = max(worst, effective)
        floor = max(1, int(ref_share * len(px)))
        for colour, n in zip(colours.tolist(), counts.tolist()):
            key = tuple(int(v) for v in colour)
            if n >= floor and key not in seen:
                seen.add(key)
                palette.append(key)
    if not palette:
        raise ValueError("the reference frames hold no figure pixels "
                         "to derive a palette from")
    data = {"grid": list(grid), "palette": palette,
            "palette_cap": int(palette_cap) if palette_cap else worst}
    data.update(bands)
    return validate_profile(data)


def profile_from_lock(style: dict, *, grid, palette_cap=None,
                      **bands) -> dict:
    """A profile from a game's resolved style lock (config
    style_for): the lock's palette becomes the profile's, and the
    cap defaults to the palette's size. A lock whose palette is a
    file path carries no colours to measure against — the profile
    then locks the grid and cap alone, and says so by its empty
    palette."""
    raw = (style or {}).get("palette") or ""
    palette: list[tuple[int, int, int]] = []
    if isinstance(raw, str) and raw.strip() and not raw.strip().endswith(
            (".txt", ".gpl", ".hex", ".pal")) and "/" not in raw \
            and "\\" not in raw:
        palette = parse_palette(raw)
    elif isinstance(raw, (list, tuple)):
        palette = parse_palette(raw)
    data = {"grid": list(grid), "palette": palette,
            "palette_cap": int(palette_cap) if palette_cap
            else max(1, len(palette))}
    data.update(bands)
    return validate_profile(data)


def conditioning(profile: dict) -> dict:
    """The profile as generation terms: the words an ask can carry
    so the generation is conditioned by the same data it will be
    gated against. The palette is named by its hex words; the
    negative names the drift the findings log observed (detailed
    illustration, gradients the grid cannot hold)."""
    prof = validate_profile(profile)
    gw, gh = prof["grid"]
    words = (f"flat colours, at most {prof['palette_cap']} colours, "
             f"drawn on a {gw}x{gh} pixel grid, every pixel a whole "
             f"grid cell, no detail finer than one cell")
    if prof["palette"]:
        words += (", only these colours: "
                  + " ".join(hex_of(c) for c in prof["palette"]))
    return {"prompt": words,
            "negative": "detailed illustration, smooth gradients, "
                        "antialiasing, shading between palette "
                        "colours, detail finer than the grid"}


def _grid_cells(im: Image.Image, grid) -> Image.Image:
    """The finish's majority vote over the picture: the grid's
    width in cells, the height following the picture's own shape —
    the vote flatfinish itself takes. The cells are never stretched
    to the grid's rows: a picture whose shape is not the grid's
    votes onto its own rows, and the mismatch is named as a shape
    problem by the check, not folded into the detail-loss number
    as phantom loss."""
    return flatfinish.majority_downscale(im, to=grid[0])


def check_style(im: Image.Image, profile) -> dict:
    """The style gate over one picture, measured as generated:
    {ok, measurements, problems, unmeasured, note} in the Verify
    piece shape, every measure with its number and its band. A
    measure the configuration gives the gate no purchase on — the
    palette distance under a palette-less profile, detail loss on
    a picture already at the grid's resolution — is named in
    `unmeasured`, never passed in silence."""
    prof = validate_profile(profile)
    gw, gh = prof["grid"]
    arr, figure = _figure(im)
    n = int(figure.sum())
    base = {"grid": prof["grid"], "palette_cap": prof["palette_cap"]}
    if n == 0:
        return {"ok": False, "measurements": {**base, "figure_px": 0},
                "problems": ["the picture holds no figure to measure"],
                "unmeasured": [], "note": "no figure"}
    px = arr[figure][:, :3]
    colours, counts, effective = _effective_colours(px)
    floor = max(1, int(SPECK_SHARE * n))
    speck_share = float(counts[counts < floor].sum()) / n
    unmeasured = []
    if im.size == (gw, gh):
        # Already at the grid's own resolution: the vote is the
        # identity by construction (its cells are the picture's own
        # pixels), so a 0 here would be a claim the measure never
        # earned — and the vote itself need not be taken.
        detail_loss = None
        cells_size = (gw, gh)
        unmeasured.append(
            f"detail loss: the picture is already at the locked "
            f"grid's {gw}x{gh} resolution, so the finish's majority "
            f"vote would change nothing — the measure has nothing "
            f"to read")
    else:
        cells = _grid_cells(im.convert("RGBA"), prof["grid"])
        cells_size = cells.size
        rendered = np.array(cells.resize(im.size, Image.NEAREST))
        changed = (rendered[:, :, :3] != arr[:, :, :3]).any(-1) & figure
        detail_loss = float(changed.sum()) / n
    measures = {"figure_px": n, "distinct_colours": int(len(colours)),
                "effective_colours": effective,
                "speck_floor_px": floor,
                "speck_share": round(speck_share, 4),
                "grid_cells": [cells_size[0], cells_size[1]],
                "detail_loss": (None if detail_loss is None
                                else round(detail_loss, 4))}
    problems = []
    if effective > prof["palette_cap"]:
        problems.append(
            f"{effective} effective colours (colours covering at least "
            f"{floor} of the figure's {n} pixels), the locked style "
            f"allows {prof['palette_cap']}")
    if speck_share > prof["max_speck_share"]:
        problems.append(
            f"{speck_share * 100:.1f}% of the figure sits in colours "
            f"below the speck floor of {floor} pixels — colour the "
            f"effective-colour count cannot see; a figure carried by "
            f"specks is fine detail the locked style's flat colours "
            f"never had, the band allows "
            f"{prof['max_speck_share'] * 100:.1f}%")
    if cells_size != (gw, gh):
        problems.append(
            f"the picture's shape votes onto {cells_size[0]}x"
            f"{cells_size[1]} cells, not the locked grid's {gw}x{gh} "
            f"— the picture is not shaped for the grid its style "
            f"locks, and the loss the grid's rows would name is not "
            f"folded into the detail-loss measure")
    if detail_loss is not None and detail_loss > prof["max_detail_loss"]:
        problems.append(
            f"{detail_loss * 100:.1f}% of the figure does not survive "
            f"the locked {prof['grid'][0]}x{prof['grid'][1]} grid under "
            f"the finish's majority vote, the band allows "
            f"{prof['max_detail_loss'] * 100:.1f}% — detail the grid "
            f"cannot hold is detail the style never had")
    if prof["palette"]:
        palette = np.array(prof["palette"], dtype=np.float64)
        plab = rgb_to_oklab(palette)
        lab = rgb_to_oklab(colours.astype(np.float64))
        dist = np.sqrt(((lab[:, None, :] - plab[None, :, :]) ** 2).sum(-1))
        off = float(counts[dist.min(1) > prof["palette_tol"]].sum()) / n
        measures["off_palette"] = round(off, 4)
        measures["palette_size"] = len(prof["palette"])
        if off > prof["max_off_palette"]:
            problems.append(
                f"{off * 100:.1f}% of the figure sits off the locked "
                f"palette (nearest locked colour farther than "
                f"{prof['palette_tol']} in OKLab), the band allows "
                f"{prof['max_off_palette'] * 100:.1f}%")
    else:
        unmeasured.append(
            "off-palette share: the profile carries no palette (a "
            "file-path palette locks the grid and cap alone), so "
            "the figure's distance from the locked colours is not "
            "measured")
    ok = not problems
    if not ok:
        note = (f"{len(problems)} measure(s) outside the locked "
                f"style's bands")
    elif unmeasured:
        note = ("the picture holds the locked style on every measure "
                "the profile could take; the measure(s) named in "
                "unmeasured could not be taken")
    else:
        note = "the picture holds the locked style on every measure"
    return {"ok": ok, "measurements": {**base, **measures},
            "problems": problems, "unmeasured": unmeasured,
            "note": note}


def style_report(im: Image.Image, profile) -> dict:
    """The style gate as a standalone Verify result: {ok, fail,
    checked, message, profile, measurements, unmeasured,
    notProven}. The checked list names what was actually read —
    a measure that could not be taken is listed as not measured,
    never as read."""
    prof = validate_profile(profile)
    check = check_style(im, prof)
    m = check["measurements"]
    shown = {"grid": prof["grid"], "palette_cap": prof["palette_cap"],
             "palette": [hex_of(c) for c in prof["palette"]],
             "max_detail_loss": prof["max_detail_loss"],
             "max_off_palette": prof["max_off_palette"],
             "max_speck_share": prof["max_speck_share"],
             "palette_tol": prof["palette_tol"]}
    checked = ["the picture as generated, before any finish: "
               "effective colours against the cap, and the share of "
               "the figure sitting below the speck floor"]
    if m["detail_loss"] is not None:
        checked.append("the picture forced onto the locked grid by "
                       "the finish's own majority vote: the share of "
                       "the figure that does not survive")
    else:
        checked.append("detail loss on the locked grid: not "
                       "measured — the picture is already at the "
                       "grid's resolution, so the vote would change "
                       "nothing")
    if "off_palette" in m:
        checked.append("the figure's distance from the locked palette")
    else:
        checked.append("the figure's distance from the locked "
                       "palette: not measured — the profile carries "
                       "no palette")
    if check["ok"]:
        clauses = [f"{m['effective_colours']} effective colours "
                   f"against a cap of {prof['palette_cap']}"]
        if m["speck_share"]:
            clauses.append(f"{m['speck_share'] * 100:.1f}% of the "
                           f"figure in colours below the speck floor")
        if m["detail_loss"] is not None:
            clauses.append(f"{m['detail_loss'] * 100:.1f}% detail "
                           f"loss on the {prof['grid'][0]}x"
                           f"{prof['grid'][1]} grid")
        else:
            clauses.append("detail loss not measured at the grid's "
                           "own resolution")
        if "off_palette" in m:
            clauses.append(f"{m['off_palette'] * 100:.1f}% off the "
                           f"locked palette")
        message = ("The picture holds the locked style: "
                   + ", ".join(clauses) + ".")
    else:
        message = ("The picture has drifted from the locked style: "
                   + "; ".join(check["problems"]) + ".")
    return {"ok": check["ok"], "fail": not check["ok"],
            "checked": checked,
            "message": message, "profile": shown, "measurements": m,
            "unmeasured": check["unmeasured"],
            "notProven": not_proven(STYLEGATE_NOT_PROVEN)}


def profile_report(images, *, grid, palette_cap=None,
                   ref_share: float = DEFAULT_REF_SHARE, **bands) -> dict:
    """Deriving a profile, as a result: the profile itself (palette
    as hex words, ready to save as a spec), the conditioning terms
    it hands a generation ask, and what the derivation read."""
    prof = profile_from_refs(images, grid=grid, palette_cap=palette_cap,
                             ref_share=ref_share, **bands)
    shown = {"grid": prof["grid"], "palette_cap": prof["palette_cap"],
             "palette": [hex_of(c) for c in prof["palette"]],
             "max_detail_loss": prof["max_detail_loss"],
             "max_off_palette": prof["max_off_palette"],
             "max_speck_share": prof["max_speck_share"],
             "palette_tol": prof["palette_tol"]}
    return {"profile": shown, "conditioning": conditioning(prof),
            "derived_from": len(images),
            "message": (f"A locked style profile derived from "
                        f"{len(images)} reference frame(s): a "
                        f"{prof['grid'][0]}x{prof['grid'][1]} grid, a "
                        f"cap of {prof['palette_cap']}, and the "
                        f"{len(prof['palette'])} colours the references "
                        f"actually use.")}
