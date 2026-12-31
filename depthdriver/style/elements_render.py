"""The declared elements' rendering hand (issue #3214): the pure
picture work of the element performance, beside the effects leg's
own rendering hand.

An element is drawn in the placed figure's own coordinates, over
the figure and under nothing else, from the figure's geometry:
the landmarks are fractions of the figure's content box, refined
by the figure's own alpha — at a landmark's height, the figure's
opaque runs set the band's span, so a rope at the thighs reads
two legs as two bands and a skirt's single run as one; at the
thighs the spans are read from the rows below the landmark,
where a spread standing in the landmark row does not follow the
legs down, so what merges with a leg at that row is not wrapped
as leg. The draw
carries the discipline the acceptance names — an element that
reads as pasted detail fails, however exactly it is declared:

- the element's alpha is clipped to the figure's alpha, feathered
  at the edge, so the element exists only where the figure stands
  and follows its outline;
- each band is shaded as a wrap — dark at its edges, lit at its
  centre — and modulated by the figure's own luminance beneath
  it, so the element takes the plate's light;
- a soft contact shadow is laid on the figure under the element
  first, so the element rests on the figure;
- a rope is drawn as wraps: stacked sub-bands with thin dark
  separations and a deterministic strand texture, no drawn knot.

All of it is pure: the same declarations over the same figure
render the same figure, byte for byte — the strand texture is a
function of the pixel coordinates, never of a clock. An element
whose landmark the figure's geometry cannot locate is not drawn:
the hand returns it named unperformed with its cause, the
standing form for work a hand does not perform.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# An element's colour, by the colour word its declaration names —
# the effects leg's glow-table shape: the words are read for a
# name, and the kind's standing colour stands when no colour is
# named.
ELEMENT_COLOURS = {"brown": (122, 84, 50), "red": (150, 44, 38),
                   "black": (26, 24, 30), "white": (228, 224, 214),
                   "natural": (168, 138, 96), "hemp": (168, 138, 96),
                   "dark": (52, 46, 40)}
KIND_COLOURS = {"rope": (168, 138, 96), "blindfold": (24, 22, 28),
                "strap": (122, 84, 50)}
# Each kind's standing band thickness, as a share of the figure's
# height, where the declaration states no extent. The shares are
# read off the centre panels' viewed specimens (the proof act on
# issue #3214): a rope's wraps must read as cord, not board — at
# 0.045 of the height the band stood as a plank across the figure.
KIND_EXTENTS = {"rope": 0.030, "blindfold": 0.062, "strap": 0.038}

_OPAQUE = 8  # an alpha above this stands as the figure


def _colour(element: dict) -> tuple[int, int, int]:
    words = str(element.get("words") or "").lower()
    for name, rgb in ELEMENT_COLOURS.items():
        if name in words:
            return rgb
    return KIND_COLOURS[element["kind"]]


def _runs(alpha: np.ndarray, y: int) -> list[tuple[int, int]]:
    """The opaque runs on one row of the figure, as (left, right)
    spans, right exclusive."""
    row = alpha[y] > _OPAQUE
    out: list[tuple[int, int]] = []
    x = 0
    w = row.shape[0]
    while x < w:
        if row[x]:
            start = x
            while x < w and row[x]:
                x += 1
            out.append((start, x))
        else:
            x += 1
    return out


def _centre_x(alpha: np.ndarray, y0: int, y1: int) -> float | None:
    """The alpha-weighted centre across a band of rows, or None
    where the figure does not stand in the band."""
    band = alpha[y0:y1].astype(np.float64)
    total = band.sum()
    if total <= 0:
        return None
    xs = np.arange(band.shape[1], dtype=np.float64)
    return float((band.sum(axis=0) * xs).sum() / total)


def _leg_spans(alpha: np.ndarray) -> list[tuple[int, int]]:
    """The figure's leg spans, read from the rows below the
    thighs landmark (0.74 / 0.78 / 0.82 of the height): a spread
    standing behind the legs does not follow them down, so the
    runs a little below the landmark name the legs themselves.
    The rows' runs are clustered by overlap — one leg drifting
    across the rows is one span, its extent the cluster's
    union — and returned in standing order."""
    h, w = alpha.shape
    spans: list[tuple[int, int]] = []
    for frac in (0.74, 0.78, 0.82):
        row = min(int(frac * h), h - 1)
        spans.extend(r for r in _runs(alpha, row)
                     if r[1] - r[0] >= 0.045 * w)
    spans.sort()
    legs: list[tuple[int, int]] = []
    for left, right in spans:
        if legs and left < legs[-1][1]:
            legs[-1] = (legs[-1][0], max(legs[-1][1], right))
        else:
            legs.append((left, right))
    return legs


def _landmark(element: dict, alpha: np.ndarray) -> \
        list[tuple[float, float, float]] | None:
    """One element's bands over the figure, as (left, right, y)
    spans in figure coordinates with each band's centre row, or
    None where the figure's geometry cannot locate the landmark.
    (The strap's diagonal is not a horizontal band; it is drawn by
    _strap.) The landmark heights are fractions of a standing
    figure's content box, read off the centre subjects' own
    plates in the proof act on this issue: the eye lines of the
    three centre figures stand at 0.13, 0.165 and 0.18 of their
    heights (read from the plates' head crops), so the eyes
    landmark stands at 0.155 and the blindfold — a wide cloth in
    the panels' own declarations — spans them; the waist at
    0.43, the wrists at 0.52, the thighs at 0.70. The thighs'
    spans are not read off the landmark row alone: a spread
    standing in that row merges with a leg there, and the row
    would name limb + spread as limb — so the leg spans are read
    from the rows below the landmark (see _leg_spans), where the
    spread does not follow the legs down, and each of the
    landmark row's runs is cut to the leg spans overlapping it
    where those are materially narrower."""
    h, w = alpha.shape
    anchor = element["anchor"]
    if anchor == "eyes":
        y = int(0.155 * h)
        cx = _centre_x(alpha, 0, max(1, int(0.22 * h)))
        runs = _runs(alpha, min(y, h - 1))
        if cx is None or not runs:
            return None
        head = min(runs, key=lambda r: abs((r[0] + r[1]) / 2 - cx))
        # The face, not the hair's whole width: the run at the
        # eyes' height carries the hair at both sides of the face.
        inset = 0.16 * (head[1] - head[0])
        return [(head[0] + inset, head[1] - inset, float(y))]
    if anchor == "waist":
        y = int(0.43 * h)
        runs = _runs(alpha, min(y, h - 1))
        if not runs:
            return None
        cx = _centre_x(alpha, int(0.36 * h), int(0.52 * h))
        torso = min(runs,
                    key=lambda r: abs((r[0] + r[1]) / 2 - (cx or w / 2)))
        # The span is the body's, not whatever spreads at the
        # waist's height: a cape spread over a crossbeam stands in
        # the waist row's run, and a rope over its whole spread
        # reads as a board. The chest's run above the spread caps
        # the span, centred on the waist run.
        chest = _runs(alpha, min(int(0.30 * h), h - 1))
        if chest:
            chest_run = min(
                chest,
                key=lambda r: abs((r[0] + r[1]) / 2 - (cx or w / 2)))
            cap = chest_run[1] - chest_run[0]
            if cap < torso[1] - torso[0]:
                mid = (torso[0] + torso[1]) / 2
                torso = (mid - cap / 2, mid + cap / 2)
        inset = 0.02 * (torso[1] - torso[0])
        return [(torso[0] + inset, torso[1] - inset, float(y))]
    if anchor == "thighs":
        y = int(0.70 * h)
        runs = [r for r in _runs(alpha, min(y, h - 1))
                if r[1] - r[0] >= 0.045 * w]
        if not runs:
            return None
        legs = _leg_spans(alpha)
        if not legs:
            # Nothing stands below the landmark to read (a plate
            # cropped at the knees): the landmark row's own runs
            # stand as the spans, the form's fallback.
            if len(runs) == 1 and runs[0][1] - runs[0][0] > 0.5 * w:
                left, right = runs[0]
                span = right - left
                return [(left + 0.12 * span, right - 0.12 * span,
                         float(y))]
            return [(left + 0.08 * (right - left),
                     right - 0.08 * (right - left), float(y))
                    for left, right in runs]
        # The landmark row's runs are suspect wherever a spread
        # can stand in them, as the waist's run is: a caped
        # figure's run at the thigh row is limb + spread, and a
        # band over the whole run wraps the spread as limb — the
        # plank the centre's S22 stood with. Each run is cut to
        # the leg spans read below it: where those together are
        # materially narrower than the run, the run carries a
        # spread and the bands are the legs' own spans, split at
        # the figure's own gaps; where they are not — the run is
        # the limb, or a skirt standing merged above and below
        # alike — the run's own span stands as before. A run no
        # leg span overlaps, while leg spans stand elsewhere, is
        # a spread standing apart: no band on it. Where no run
        # carries a leg at all, the landmark does not stand.
        bands: list[tuple[float, float, float]] = []
        for left, right in runs:
            cut = [(max(left, ll), min(right, rr))
                   for ll, rr in legs
                   if max(left, ll) < min(right, rr)]
            if not cut:
                continue
            if sum(r - l for l, r in cut) < 0.8 * (right - left):
                bands.extend(
                    (l + 0.08 * (r - l), r - 0.08 * (r - l),
                     float(y)) for l, r in cut)
            elif len(runs) == 1 and right - left > 0.5 * w:
                span = right - left
                bands.append((left + 0.12 * span,
                              right - 0.12 * span, float(y)))
            else:
                bands.append((left + 0.08 * (right - left),
                              right - 0.08 * (right - left),
                              float(y)))
        if not bands:
            return None
        return bands
    if anchor == "wrists":
        y = int(0.52 * h)
        cx = _centre_x(alpha, 0, h)

        def arms_at(row: int) -> list[tuple[int, int]]:
            runs = _runs(alpha, min(max(row, 0), h - 1))
            if not runs:
                return []
            torso = min(runs, key=lambda r: abs(
                (r[0] + r[1]) / 2 - (cx or w / 2)))
            # A run too narrow to be an arm a band could wrap —
            # an edge, a bar, a notch of the figure's own mass —
            # is not an arm, however it stands apart (issue
            # #3221: a 6px cage-edge sliver on a 687px figure was
            # taken for an arm and banded inside the cape, and
            # the account called the patch laid).
            return [r for r in runs if r != torso
                    and r[1] - r[0] >= 0.03 * w]

        arms = arms_at(y)
        if not arms:
            # The arms may stand merged with the figure at the
            # wrist's own row — hair falling over them, a cape
            # touching both sides — while standing apart a little
            # above it. Project the nearest separate arm runs
            # downward, and hold each only where the figure still
            # stands under it at the wrist's row and the span
            # stands at the merged mass's edge there: where the
            # mass stands on both sides of the span, the span is
            # the mass's interior — no wrist stands in it, and a
            # band drawn there is a patch on the body, not a wrap
            # on a wrist (issue #3221). Where no arm stands apart
            # anywhere near, the landmark does not stand (a
            # cape's edge is not a wrist), and the element is
            # named unperformed.
            base_runs = _runs(alpha, min(y, h - 1))
            for row in range(y, max(int(0.40 * h), y - int(0.07 * h)),
                             -1):
                found = arms_at(row)
                if not found:
                    continue
                held = []
                for left, right in found:
                    rows = alpha[max(0, y - 2):y + 3, left:right]
                    if not rows.size \
                            or (rows > _OPAQUE).mean() < 0.55:
                        continue
                    if base_runs:
                        host = next(
                            (r for r in base_runs
                             if r[0] <= (left + right) / 2 < r[1]),
                            None)
                        if host is not None \
                                and left - host[0] > right - left \
                                and host[1] - right > right - left:
                            continue
                    held.append((left, right))
                arms = held
                break
        if not arms:
            return None
        return [(float(left), float(right), float(y))
                for left, right in arms]
    if anchor == "wrists-out":
        y = int(0.36 * h)
        runs = _runs(alpha, min(y, h - 1))
        if not runs:
            return None
        # Outstretched arms read one of two ways: arms standing
        # apart from the torso, each sticking out beyond it by an
        # arm's length; or one run much wider than the waist's run
        # (the arms merged with the torso at the shoulder, the
        # figure's width at this height mostly arm). Arms hanging
        # at the sides read as neither — the landmark does not
        # stand, and the element is named unperformed.
        cx = _centre_x(alpha, 0, h)
        torso = min(runs,
                    key=lambda r: abs((r[0] + r[1]) / 2 - (cx or w / 2)))
        if len(runs) > 1:
            # The stick-out is measured from the torso's edge to
            # the figure's edge: a hanging arm sticks out by its
            # own width (a fifth of the figure, or less), an
            # outstretched arm by its length (a quarter, or more).
            if torso[0] - runs[0][0] < 0.25 * w \
                    or runs[-1][1] - torso[1] < 0.25 * w:
                return None
            return [(float(runs[0][0]), runs[0][0] + 0.12 * w, float(y)),
                    (runs[-1][1] - 0.12 * w, float(runs[-1][1]), float(y))]
        waist = _runs(alpha, min(int(0.43 * h), h - 1))
        waist_w = max((r[1] - r[0] for r in waist), default=0)
        left, right = runs[0]
        if waist_w <= 0 or (right - left) < 1.6 * waist_w:
            return None
        return [(float(left), left + 0.10 * w, float(y)),
                (right - 0.10 * w, float(right), float(y))]
    return None


def _luminance(figure: Image.Image) -> np.ndarray:
    rgb = np.asarray(figure.convert("RGB")).astype(np.float64)
    return (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1]
            + 0.114 * rgb[:, :, 2]) / 255.0


def _feathered_alpha(figure: Image.Image) -> np.ndarray:
    blurred = figure.getchannel("A").filter(ImageFilter.GaussianBlur(1))
    return np.asarray(blurred).astype(np.float64) / 255.0


def _over(figure: Image.Image, layer_rgba: np.ndarray) -> Image.Image:
    """A figure with one RGBA layer composited over it, the
    layer's alpha first clipped to the figure's feathered alpha —
    the layer exists only where the figure stands."""
    clipped = layer_rgba.copy()
    clipped[:, :, 3] = np.minimum(
        clipped[:, :, 3],
        _feathered_alpha(figure) * 255.0)
    layer = Image.fromarray(np.clip(clipped, 0, 255).astype(np.uint8),
                            "RGBA")
    return Image.alpha_composite(figure.convert("RGBA"), layer)


def _contact_shadow(figure: Image.Image,
                    box: tuple[int, int, int, int]) -> Image.Image:
    """The figure with one band's contact shadow laid on it: a
    soft dark band standing just under the element's place,
    clipped to the figure's alpha, so the element rests on the
    figure."""
    left, top, right, bottom = box
    drop = max(2, (bottom - top) // 4)
    shadow = Image.new("RGBA", figure.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle(
        [left, top + drop, right, bottom + drop], fill=(0, 0, 0, 80))
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(1, drop // 2)))
    return _over(figure, np.asarray(shadow).astype(np.float64))


def _band(figure: Image.Image, colour: tuple[int, int, int],
          box: tuple[int, int, int, int], *, wraps: int = 1,
          strands: bool = False) -> Image.Image:
    """The figure with one horizontal band drawn over it: the
    wrap shading (dark at the edges, lit at the centre, the wraps'
    separations darker still), the figure's own luminance beneath
    modulating the colour, the strand texture for a rope — the
    band clipped to the figure as it is laid."""
    left, top, right, bottom = box
    height = max(1, bottom - top)
    width = max(1, right - left)
    lum = _luminance(figure)
    band = np.zeros((height, width, 4), dtype=np.float64)
    for i in range(height):
        share = i / max(1, height - 1) if height > 1 else 0.5
        wrap = 0.52 + 0.48 * np.sin(np.pi * share) ** 0.6
        if wraps > 1:
            sub = (share * wraps) % 1.0
            wrap *= 0.78 + 0.22 * np.sin(np.pi * sub) ** 0.6
            if sub < 0.10:
                wrap *= 0.45  # the separation between wraps
        tone = wrap * (0.62 + 0.38 * lum[top + i, left:right])
        band[i, :, 0] = colour[0] * tone
        band[i, :, 1] = colour[1] * tone
        band[i, :, 2] = colour[2] * tone
        band[i, :, 3] = 255.0
    if strands:
        xs = np.arange(width)[None, :]
        ys = np.arange(height)[:, None]
        stripe = ((xs + 2 * ys) % 5) == 0
        band[:, :, :3] *= np.where(stripe, 0.72, 1.0)[:, :, None]
    layer = np.zeros((figure.size[1], figure.size[0], 4),
                     dtype=np.float64)
    layer[top:bottom, left:right] = band
    return _over(figure, layer)


def _strap(figure: Image.Image, thick: int,
           colour: tuple[int, int, int]) -> tuple[Image.Image, dict]:
    """The figure with the diagonal strap drawn over it — a band
    from the figure's upper left to its lower right across the
    torso, shaded by the figure's own light and clipped to the
    figure — or the figure unchanged with the cause named, where
    the figure does not stand under the diagonal's course."""
    w, h = figure.size
    alpha = np.asarray(figure.getchannel("A"))
    x0, y0 = 0.20 * w, 0.16 * h
    x1, y1 = 0.80 * w, 0.60 * h
    steps = 24
    covered = sum(
        1 for i in range(steps + 1)
        if alpha[int(y0 + (y1 - y0) * i / steps),
                 int(x0 + (x1 - x0) * i / steps)] > _OPAQUE)
    if covered < steps * 0.35:
        return figure, {"performed": None,
                        "note": ("the figure does not stand under "
                                 "the strap's diagonal course across "
                                 "its torso — the diagonal crosses "
                                 "empty ground where the strap is "
                                 "declared to lie")}
    layer_img = Image.new("RGBA", figure.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer_img).line([x0, y0, x1, y1],
                                   fill=colour + (255,), width=thick)
    band = np.asarray(layer_img).astype(np.float64)
    tone = 0.62 + 0.38 * _luminance(figure)
    band[:, :, :3] *= tone[:, :, None]
    shadow_box = (int(x0), int(y0 + thick * 0.4), int(x1),
                  int(y1 + thick * 0.4))
    work = _contact_shadow(figure, shadow_box)
    return _over(work, band), {"performed": "laid"}


def draw_elements(figure: Image.Image,
                  elements: list[dict]) -> tuple[Image.Image, list[dict]]:
    """A figure with its declared elements drawn over it, and one
    outcome per element, in declaration order: {performed: "laid"}
    or {performed: None, note: the cause}. The figure is the
    placed subject's keyed, trimmed art; the elements are drawn in
    its own coordinates, before it is laid, so they take the lay's
    scale and the panel's treatments with the figure."""
    work = figure.convert("RGBA")
    outcomes: list[dict] = []
    for element in elements:
        h = work.size[1]
        extent = element.get("extent")
        share = extent if isinstance(extent, (int, float)) \
            and not isinstance(extent, bool) \
            else KIND_EXTENTS[element["kind"]]
        thick = max(2, int(round(share * h)))
        colour = _colour(element)
        if element["kind"] == "strap":
            work, outcome = _strap(work, thick, colour)
            outcomes.append(outcome)
            continue
        alpha = np.asarray(work.getchannel("A"))
        bands = _landmark(element, alpha)
        if bands is None:
            outcomes.append(
                {"performed": None,
                 "note": (f"the figure's geometry names no "
                          f"{element['anchor']} landmark to bind — "
                          f"no opaque run of the figure stands "
                          f"where the {element['kind']} is declared "
                          f"to lie")})
            continue
        wraps = 3 if element["kind"] == "rope" else 1
        for left, right, y in bands:
            box = (int(left), int(y - thick / 2), int(right),
                   int(y + thick / 2))
            work = _contact_shadow(work, box)
            work = _band(work, colour, box, wraps=wraps,
                         strands=element["kind"] == "rope")
        outcomes.append({"performed": "laid"})
    return work, outcomes
