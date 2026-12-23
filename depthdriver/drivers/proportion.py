"""Measure a silhouette (or a mesh's front/side projection) against the measures one asset lists.

The tool does not assume a head, a thigh or a calf: an asset's recipe or subject lists the measures it wants
and the numbers live there. A recipe lists them as rows (``measures: [{id: head, view: front, min: 0.75,
max: 1.2}, ...]``); a subject filled in through the form lists the picked names (``measures: [head, thigh]``)
with the allowed ranges in its ``bands`` (``front_head_min``, ``front_head_max``, ...), and `gates_for`
translates that shape into the same rows. A missing list is an error. A pass is not a look approval; the
vision review and the person still judge the picture.

Measures: head, thigh and calf as a share of the chest width, the silhouette aspect, and an ear-lobe flag. A fail
names a fix id (head_wide, thigh_thin, ...) that the checklist's fix library words for auto-tune. Measuring does
not change a picture or a mesh.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageFilter


BG_DISTANCE = 28
# A flat plate keeps nearly every border pixel inside BG_DISTANCE.
# A vignette pushes a large share of that border outside it.
FIELD_UNEVEN = 0.15
# A silhouette is the subject, not the plate: a mask covering more than
# this share of the frame is the plate itself, not a figure on it.
_PLATE_MAX = 0.85
_MAGENTA_GAP = 45.0
_MAGENTA_SAT = 0.35

VIEWS = ("front", "side", "back")


def still_view(role_spec: dict | None) -> str | None:
    """The silhouette a tuned still is measured as: the checklist role's ``view`` (front, side or back), if any."""
    view = (role_spec or {}).get("view")
    return view if view in VIEWS else None


# One entry per measure. high/low are the fail ids the tune loop already words.
# A new subject picks from this list. A new kind of measure is one entry here.
_RATIO = {
    "head": {"field": "head_ratio", "high": "head_wide", "low": "head_narrow", "views": ("front", "side")},
    "thigh": {"field": "thigh_ratio", "high": "thigh_thick", "low": "thigh_thin", "views": ("front", "side")},
    "calf": {"field": "calf_ratio", "high": "calf_thick", "low": None, "views": ("front", "side")},
    "aspect": {"field": "aspect_ratio", "high": "aspect_wide", "low": "aspect_tall", "views": ("front", "side", "any")},
}
_FLAG = {
    "ears": {"fail": "no_ears", "views": ("front",)},
}
_FIELDS = (
    "ok", "view", "head_ratio", "thigh_ratio", "calf_ratio", "aspect_ratio",
    "head_px", "chest_px", "thigh_px", "calf_px", "failed", "reason", "reference",
)


def _form_rows(name: str, bands: dict) -> list[dict]:
    """One picked measure name from the form, as gate rows.

    The form's bands hold one optional bound per view and measure
    (``front_head_min``, ``side_thigh_max``, ...): a view with at least one
    bound set becomes a row, a view left blank is simply not gated. A flag
    measure (ears) takes no bounds and is always a front row. A ratio
    measure whose bands are all blank has nothing to check against, and
    that is refused in plain words rather than silently not measured."""
    if name not in _RATIO and name not in _FLAG:
        known = ", ".join(sorted([*_RATIO, *_FLAG]))
        raise ValueError(f"unknown measure {name}. Known measures: {known}")
    if name in _FLAG:
        return [{"id": name, "view": "front"}]
    rows = []
    for view in ("front", "side"):
        row: dict = {"id": name, "view": view}
        for bound in ("min", "max"):
            value = bands.get(f"{view}_{name}_{bound}")
            if value is not None:
                row[bound] = value
        if len(row) > 2:
            rows.append(row)
    if not rows:
        raise ValueError(f"measure {name} has no allowed range set")
    return rows


def _finite_number(value, where: str) -> float:
    """One authored bound or delta, as a finite number.

    A key that is absent never arrives here: `_form_rows` leaves a
    blank band unset, and a measure row simply omits a bound it does
    not set. A null written into the row, a value that is not a
    number, and nan or inf are refused. nan and inf compare as
    never-greater, so accepting them would leave the gate unable
    to fail."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = None
    if number is None or not math.isfinite(number):
        raise ValueError(f"{where} must be a number, got {value!r}")
    return number


def gates_for(spec: dict) -> dict:
    """Read one asset's measure list. An unknown measure or a missing bound is an error.

    Rows may be authored dicts ({id, view, min, max}) or picked names from
    the form, whose bounds live in the spec's ``bands`` (see `_form_rows`);
    both shapes are validated by the one path below. A null, a non-number,
    or a nan or inf in an authored bound or delta is refused in plain words;
    a band left blank stays unset. A minimum above its maximum is refused."""
    raw = spec.get("measures")
    if not isinstance(raw, list) or not raw:
        raise ValueError("body data needs measures")
    bands = spec.get("bands")
    if not isinstance(bands, dict):
        bands = {}
    raw = [row for item in raw for row in (_form_rows(item, bands) if isinstance(item, str) else [item])]
    measures = []
    seen: set[tuple[str, str]] = set()
    for index, row in enumerate(raw):
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise ValueError(f"measures[{index}] needs an id")
        mid = row["id"]
        ratio = _RATIO.get(mid)
        flag = _FLAG.get(mid)
        if ratio is None and flag is None:
            known = ", ".join(sorted([*_RATIO, *_FLAG]))
            raise ValueError(f"unknown measure {mid}. Known measures: {known}")
        kind = ratio or flag
        view = row.get("view")
        if not isinstance(view, str) or view not in kind["views"]:
            raise ValueError(f"measure {mid} does not apply to view {view!r}")
        if (mid, view) in seen:
            raise ValueError(f"measure {mid} is listed twice for {view}")
        seen.add((mid, view))
        item: dict = {"id": mid, "view": view, "kind": "ratio" if ratio else "flag"}
        if ratio:
            if "min" not in row and "max" not in row:
                raise ValueError(f"measure {mid} needs min or max")
            if "min" in row:
                if not ratio["low"]:
                    raise ValueError(f"measure {mid} has no lower bound")
                item["min"] = _finite_number(row["min"], f"measure {mid} {view} min")
            if "max" in row:
                item["max"] = _finite_number(row["max"], f"measure {mid} {view} max")
            if "min" in item and "max" in item and item["min"] > item["max"]:
                raise ValueError(f"measure {mid} {view} min is above max")
            item["field"] = ratio["field"]
            item["high"] = ratio["high"]
            item["low"] = ratio["low"]
        else:
            if "min" in row or "max" in row:
                raise ValueError(f"measure {mid} takes no bounds")
            item["fail"] = flag["fail"]
        measures.append(item)
    deltas_raw = spec.get("deltas") or {}
    if not isinstance(deltas_raw, dict):
        raise ValueError("deltas must be an object")
    asked = {item["id"] for item in measures}
    deltas = {}
    for key, value in deltas_raw.items():
        if key not in _RATIO:
            raise ValueError(f"delta {key} is not a ratio measure")
        if key not in asked:
            raise ValueError(f"delta {key} has no measure")
        deltas[key] = _finite_number(value, f"delta {key}")
    return {"measures": measures, "deltas": deltas}


def gate_names(gates: dict) -> set[str]:
    """Fail tokens this asset listed. A match sentence does not replace one of these."""
    names: set[str] = set()
    for item in gates.get("measures") or []:
        if not isinstance(item, dict):
            continue
        for key in ("high", "low", "fail"):
            token = item.get(key)
            if token:
                names.add(str(token))
    return names


_BOUND = {
    "head": ("The head is {value:.2f} of the chest.", "Make the head a little larger", "Make the head a little smaller"),
    "thigh": ("The thighs are {value:.2f} of the chest.", "Make the thighs a little wider", "Make the thighs a little slimmer"),
    "calf": ("The calves are {value:.2f} of the chest.", "Make the calves a little wider", "Make the calves a little slimmer"),
}


def _ratio_items(gates: dict, view: str):
    """The gates' ratio measures that speak to `view` (or to any view),
    each with its field name: the filter every ratio read shares."""
    for item in gates.get("measures") or []:
        if not isinstance(item, dict) or item.get("kind") != "ratio":
            continue
        if view and item.get("view") not in (view, "any"):
            continue
        yield item, str(item.get("field") or "")


def bound_map(measure: dict, gates: dict) -> dict[str, str]:
    """One small correction per open ratio. The number is this still, so the next miss reads differently."""
    failed = {str(item) for item in measure.get("failed") or []}
    view = str(measure.get("view") or "")
    out: dict[str, str] = {}
    for item, field in _ratio_items(gates, view):
        if field not in measure:
            continue
        value = float(measure[field])
        low = item.get("low")
        high = item.get("high")
        if low and str(low) in failed and "min" in item:
            out[str(low)] = _bound_sentence(str(item["id"]), value, "at least", float(item["min"]), wider=True)
        elif high and str(high) in failed and "max" in item:
            out[str(high)] = _bound_sentence(str(item["id"]), value, "at most", float(item["max"]), wider=False)
    if "proportion_mismatch" in failed and isinstance(measure.get("reference"), dict):
        lines = []
        for item, field in _ratio_items(gates, view):
            target = measure["reference"].get(field)
            if field not in measure or target is None:
                continue
            lines.append(_match_sentence(str(item["id"]), float(measure[field]), float(target)))
        if lines:
            out["proportion_mismatch"] = " ".join(lines)
    return out


def _bound_sentence(measure_id: str, value: float, word: str, bound: float, *, wider: bool) -> str:
    lead, grow, shrink = _BOUND.get(
        measure_id,
        (f"The {measure_id} is {{value:.2f}}.", f"Make the {measure_id} a little larger", f"Make the {measure_id} a little smaller"),
    )
    move = grow if wider else shrink
    return f"{lead.format(value=value)} That width must be {word} {bound:.2f}. {move} and leave the other widths alone."


def _match_sentence(measure_id: str, value: float, target: float) -> str:
    lead, grow, shrink = _BOUND.get(
        measure_id,
        (f"The {measure_id} is {{value:.2f}}.", f"Make the {measure_id} a little larger", f"Make the {measure_id} a little smaller"),
    )
    move = grow if value < target else shrink
    return (
        f"{lead.format(value=value)} The reference width for this view is {target:.2f}. "
        f"{move} and leave the other widths alone."
    )


def _ref_holds(ref: dict, gates: dict | None) -> bool:
    """A stored pass counts only while it still sits inside the current gates."""
    if not isinstance(ref, dict) or not ref.get("ok"):
        return False
    if not isinstance(gates, dict):
        return True
    view = str(ref.get("view") or "")
    for item, field in _ratio_items(gates, view):
        if field not in ref:
            return False
        value = float(ref[field])
        if "min" in item and value < float(item["min"]):
            return False
        if "max" in item and value > float(item["max"]):
            return False
    return True


def _drifted(measure: dict, ref: dict, deltas: dict) -> dict[str, float]:
    if str(measure.get("view") or "") != str(ref.get("view") or ""):
        return {}
    found: dict[str, float] = {}
    for key, limit in deltas.items():
        field = _RATIO[key]["field"]
        # A field the stored still never recorded is not a drift. Treating
        # the absence as zero both mis-fires and crashes on the read-back
        # (issue #1302): an aspect delta against a front reference that
        # predates aspect_ratio.
        if field not in ref or field not in measure:
            continue
        if abs(float(measure[field]) - float(ref[field])) > float(limit):
            found[field] = float(ref[field])
    return found


def _median(values: list[int]) -> int:
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _magenta_gap(red: int, green: int, blue: int) -> tuple[float, float, float]:
    """Hue gap from magenta, saturation, and value. Skin sits far from this hue."""
    peak = max(red, green, blue)
    floor = min(red, green, blue)
    if peak == 0:
        return 0.0, 0.0, 0.0
    sat = (peak - floor) / peak
    if peak == floor:
        hue = 0.0
    elif peak == red:
        hue = (60.0 * ((green - blue) / (peak - floor))) % 360.0
    elif peak == green:
        hue = 60.0 * ((blue - red) / (peak - floor)) + 120.0
    else:
        hue = 60.0 * ((red - green) / (peak - floor)) + 240.0
    gap = abs(hue - 300.0)
    if gap > 180.0:
        gap = 360.0 - gap
    return gap, sat, peak / 255.0


def _is_magenta(red: int, green: int, blue: int) -> bool:
    """A graded plate stays magenta while its brightness moves. Skin does not."""
    gap, sat, value = _magenta_gap(red, green, blue)
    return gap <= _MAGENTA_GAP and sat >= _MAGENTA_SAT and value >= 0.12


def _magenta_field(rgb):
    """_is_magenta for every pixel of an H x W x 3 integer RGB array at once,
    as a bool H x W field. The arithmetic is _magenta_gap's, expression for
    expression, in float64: each elementary operation (subtract, divide,
    multiply, modulo) is a correctly rounded IEEE 754 double operation in
    numpy exactly as in CPython, and the branch order is the scalar rule's
    (grey first, then red, green, blue), so the field agrees with the
    per-pixel predicate everywhere — the equivalence is pinned by
    tests/unit/test_proportion.py (issue #955)."""
    import numpy as np

    red = rgb[..., 0].astype(np.float64)
    green = rgb[..., 1].astype(np.float64)
    blue = rgb[..., 2].astype(np.float64)
    peak_i = rgb.max(axis=-1)
    floor_i = rgb.min(axis=-1)
    peak = peak_i.astype(np.float64)
    span = peak - floor_i.astype(np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        sat = span / peak
        hue_red = (60.0 * ((green - blue) / span)) % 360.0
        hue_green = 60.0 * ((blue - red) / span) + 120.0
        hue_blue = 60.0 * ((red - green) / span) + 240.0
    hue = np.select([peak_i == floor_i, peak_i == rgb[..., 0], peak_i == rgb[..., 1]],
                    [0.0, hue_red, hue_green], default=hue_blue)
    dark = peak_i == 0  # the scalar rule returns (0, 0, 0) outright there
    sat = np.where(dark, 0.0, sat)
    hue = np.where(dark, 0.0, hue)
    gap = np.abs(hue - 300.0)
    gap = np.where(gap > 180.0, 360.0 - gap, gap)
    return (gap <= _MAGENTA_GAP) & (sat >= _MAGENTA_SAT) & (peak / 255.0 >= 0.12)


def _field_mask(im: Image.Image, w: int, h: int, border_clear: bool) -> bytearray:
    """Foreground is distance from a smooth background field fitted to the border.

    A graded plate (vignette, raking-light backdrop, grainy render) is not one
    colour, but the backdrop is smooth: a per-channel quadratic surface through
    the border samples tracks it across the frame, and the figure — which is
    not part of that surface — stands off it. The fit is read off a lightly
    blurred copy so per-pixel grain does not read as foreground, and fitted
    twice: border samples the first fit cannot explain (a figure touching the
    frame edge) are dropped before the second. A clear border also drops
    alpha under 128, as in the flat path.
    """
    import numpy as np

    arr = np.asarray(im.convert("RGB").filter(ImageFilter.GaussianBlur(2)), dtype=np.float64)
    xs = np.concatenate([np.arange(w), np.arange(w), np.zeros(h), np.full(h, w - 1)])
    ys = np.concatenate([np.zeros(w), np.full(w, h - 1), np.arange(h), np.arange(h)])
    pts = np.concatenate([arr[0], arr[h - 1], arr[:, 0], arr[:, w - 1]])
    xn = xs / max(1, w - 1)
    yn = ys / max(1, h - 1)

    def design(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        return np.stack([np.ones_like(a), a, b, a * a, a * b, b * b], axis=1)

    coef, *_ = np.linalg.lstsq(design(xn, yn), pts, rcond=None)
    resid = np.sqrt(((pts - design(xn, yn) @ coef) ** 2).sum(axis=1))
    keep = resid <= BG_DISTANCE
    if keep.sum() >= 24 and not keep.all():
        coef, *_ = np.linalg.lstsq(design(xn[keep], yn[keep]), pts[keep], rcond=None)
    gx, gy = np.meshgrid(np.linspace(0.0, 1.0, w), np.linspace(0.0, 1.0, h))
    grid = design(gx.ravel(), gy.ravel())
    dist = ((arr.reshape(-1, 3) - grid @ coef) ** 2).sum(axis=1)
    on = dist > BG_DISTANCE * BG_DISTANCE
    if border_clear:
        on &= np.asarray(im.convert("RGBA"))[:, :, 3].ravel() >= 128
    return bytearray(on.astype(np.uint8).tobytes())


def _plausible(mask: bytearray, w: int, h: int) -> bool:
    """A silhouette covers some of the plate, never nearly all of it."""
    cover = sum(mask) / (w * h)
    return 0.0 < cover <= _PLATE_MAX


def _edge_mask(im: Image.Image, w: int, h: int) -> bytearray:
    """Fill the outline. Last resort for an uneven field the border fit cannot read:
    on a grainy render its dilated edge web either fills background pockets or,
    when the web spans the frame, the whole plate — so its result is only
    trusted when it reads as a plausible silhouette."""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(np.array(im.convert("RGB")), cv2.COLOR_RGB2GRAY)
    edges = cv2.dilate(cv2.Canny(gray, 40, 120), np.ones((3, 3), np.uint8), iterations=2)
    contours, _hier = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros((h, w), np.uint8)
    for contour in contours:
        if cv2.contourArea(contour) < w * h * 0.01:
            continue
        cv2.drawContours(filled, [contour], -1, 1, thickness=cv2.FILLED)
    return bytearray(int(item) for item in filled.ravel())


def _mask(im: Image.Image) -> tuple[bytearray, int, int]:
    """Foreground is distance from the border color. A clear border also drops alpha under 128.

    A border that spreads past that distance is not one plate color. Magenta that only
    changes brightness is keyed by hue. Anything else is measured against a smooth
    background field fitted to the border; the outline fill remains as a last
    resort when that field reads no plausible silhouette.
    """
    rgba = im.convert("RGBA")
    w, h = rgba.size
    pix = rgba.load()
    border_clear = False
    for x in range(0, w, max(1, w // 32)):
        if pix[x, 0][3] < 128 or pix[x, h - 1][3] < 128:
            border_clear = True
            break
    if not border_clear:
        for y in range(0, h, max(1, h // 32)):
            if pix[0, y][3] < 128 or pix[w - 1, y][3] < 128:
                border_clear = True
                break
    samples = [pix[x, 0][:3] for x in range(w)]
    samples.extend(pix[x, h - 1][:3] for x in range(w))
    samples.extend(pix[0, y][:3] for y in range(h))
    samples.extend(pix[w - 1, y][:3] for y in range(h))
    bg = tuple(_median([sample[channel] for sample in samples]) for channel in range(3))
    limit = BG_DISTANCE * BG_DISTANCE
    far = 0
    for sample in samples:
        dist = (sample[0] - bg[0]) ** 2 + (sample[1] - bg[1]) ** 2 + (sample[2] - bg[2]) ** 2
        if dist > limit:
            far += 1
    uneven = far / len(samples) > FIELD_UNEVEN
    if uneven and not _is_magenta(*bg):
        mask = _field_mask(im, w, h, border_clear)
        if not _plausible(mask, w, h):
            try:
                edge = _edge_mask(im, w, h)
            except Exception:
                edge = None  # cv2 is an optional extra; the field mask stands.
            if edge is not None and _plausible(edge, w, h):
                mask = edge
        return _largest(mask, w, h), w, h
    import numpy as np

    arr = np.asarray(rgba)
    if uneven:
        on = ~_magenta_field(arr[..., :3])
    else:
        rgb = arr[..., :3].astype(np.int64)
        dist = ((rgb - np.array(bg, dtype=np.int64)) ** 2).sum(axis=-1)
        on = dist > limit
    if border_clear:
        on &= arr[..., 3] >= 128
    mask = bytearray(on.astype(np.uint8).tobytes())
    return _largest(mask, w, h), w, h


def _largest(mask: bytearray, w: int, h: int) -> bytearray:
    """Keep the largest 8-connected mass so a speck cannot set the bbox.

    The masses are found by run-length union-find instead of a per-pixel
    flood fill (issue #955: the fill cost ~1.2-1.7 s on a 1280x720 mask).
    Each row's runs of set pixels are labelled; a run is unioned with the
    runs of the row above whose spans touch its own span widened by one
    pixel either side — the 8-connectivity reach. The winning mass is
    the largest, ties going to the mass whose first pixel comes first in
    scan order: exactly the flood fill's verdict (it met the masses in
    scan order and kept the first of a tied size), pinned pixel for
    pixel by tests/unit/test_proportion.py."""
    import numpy as np

    if w <= 0 or h <= 0 or not any(mask):
        return bytearray(w * h)
    grid = (np.frombuffer(mask, dtype=np.uint8).reshape(h, w) != 0).astype(np.uint8)
    padded = np.zeros((h, w + 2), dtype=np.uint8)
    padded[:, 1:-1] = grid
    steps = np.diff(padded.astype(np.int16), axis=1)
    s_rows, s_cols = np.nonzero(steps == 1)
    _e_rows, e_cols = np.nonzero(steps == -1)
    starts = s_cols.tolist()
    ends = (e_cols - 1).tolist()
    n_runs = len(starts)
    parent = list(range(n_runs))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    rows: list[list[int]] = [[] for _ in range(h)]
    for i, y in enumerate(s_rows.tolist()):
        rows[y].append(i)
    for y in range(1, h):
        prev = rows[y - 1]
        if not prev:
            continue
        j = 0
        for i in rows[y]:
            s, e = starts[i], ends[i]
            while j < len(prev) and ends[prev[j]] < s - 1:
                j += 1
            k = j
            while k < len(prev) and starts[prev[k]] <= e + 1:
                a, b = find(i), find(prev[k])
                if a != b:
                    parent[max(a, b)] = min(a, b)
                k += 1
    roots = np.array([find(i) for i in range(n_runs)])
    lengths = np.array([ends[i] - starts[i] + 1 for i in range(n_runs)], dtype=np.int64)
    sizes = np.bincount(roots, weights=lengths, minlength=n_runs)
    first = s_rows.astype(np.int64) * w + np.array(starts, dtype=np.int64)
    min_index = np.full(n_runs, w * h + 1, dtype=np.int64)
    np.minimum.at(min_index, roots, first)
    tied = np.nonzero(sizes == sizes.max())[0]
    winner = int(tied[np.argmin(min_index[tied])])
    out = np.zeros((h, w), dtype=np.uint8)
    for i in np.nonzero(roots == winner)[0]:
        y = int(s_rows[i])
        out[y, starts[i]:ends[i] + 1] = 1
    return bytearray(out.tobytes())


def _row_stats(mask: bytearray, w: int, h: int) -> tuple[list[int], list[list[int]]]:
    """Span and solid runs per row. A one or two pixel hole is closed."""
    spans = [0] * h
    runs: list[list[int]] = [[] for _ in range(h)]
    for y in range(h):
        row = bytearray(mask[y * w:(y + 1) * w])
        index = 0
        while index < w:
            if row[index]:
                index += 1
                continue
            end = index
            while end < w and not row[end]:
                end += 1
            if index > 0 and end < w and end - index <= 2:
                for fill in range(index, end):
                    row[fill] = 1
            index = end
        first = -1
        last = -1
        run = 0
        widths: list[int] = []
        for x in range(w):
            if row[x]:
                if first < 0:
                    first = x
                last = x
                run += 1
            elif run:
                widths.append(run)
                run = 0
        if run:
            widths.append(run)
        if first >= 0:
            spans[y] = last - first + 1
        runs[y] = widths
    return spans, runs


def _head_width(spans: list[int], top: int, height: int) -> tuple[int, int, bool]:
    """Widest row above the neck. A shoulder that widens in steps must not count as the head."""
    seen = 0
    neck_y = None
    neck_w = 10**9
    shrinking = False
    limit = min(len(spans), top + int(height * 0.45))
    ready = top + max(3, int(height * 0.05))
    for y in range(top, limit):
        width = spans[y]
        if not shrinking:
            if width >= seen:
                seen = width
                continue
            if seen >= 8 and y >= ready and width <= seen * 0.85:
                shrinking = True
                neck_y = y
                neck_w = width
            continue
        if 0 < width < neck_w:
            neck_w = width
            neck_y = y
        if width > seen and width > neck_w * 1.5:
            break
    if neck_y is None:
        band = [spans[y] for y in range(top, min(limit, top + int(height * 0.28)))]
        return (max(band) if band else 0), top + int(height * 0.28), False
    band = [spans[y] for y in range(top, neck_y)]
    return (max(band) if band else 0), neck_y, True


def _widest(row: list[int]) -> int:
    return max(row) if row else 0


def _chest_width(spans: list[int], runs: list[list[int]], top: int, bottom: int, head_end: int) -> int:
    """Chest width: the median widest run in the band just under the head.

    The band runs from the neck down a fixed slice of the figure's height —
    the shoulders into the upper chest. Outstretched arms cross that band in
    a few rows only, and the median reads past them, so the arm span is not
    the chest; arms hanging at the sides or fused to the torso are part of
    the mass the band honestly measures. The same band on a still and on a
    mesh of that still reads the same anatomical width.

    This replaces a walk that started at the widest row below the head (the
    arm span) and stepped down until the rows narrowed to 42% of it (#682).
    On a figure whose torso never narrows that far — hanging arms, a robe, a
    mesh whose arms are fused to its body — the walk either kept going into
    the legs and read a leg as the chest (a mannequin with a known 0.67
    head-to-torso ratio read 3.27), or reached its floor still wide and read
    the widest belly band instead (the body meshes built since the cutout
    fix, whose front head read 0.39–0.49 against side 0.92–1.09). The band
    cannot wander."""
    height = bottom - top + 1
    y1 = min(bottom + 1, head_end + max(4, int(height * 0.16)))
    widths = [_widest(runs[y]) for y in range(head_end, y1) if runs[y]]
    return _median(widths) if widths else 0


def _ear_lobes(spans: list[int], top: int, neck_y: int) -> bool:
    """True when the lower head widens again. A smooth oval has one width peak."""
    span = neck_y - top
    if span < 16:
        return False
    cut = top + int(span * 0.55)
    upper = [spans[y] for y in range(top, cut) if spans[y] > 0]
    lower = [spans[y] for y in range(cut, neck_y) if spans[y] > 0]
    if not upper or not lower:
        return False
    skull = max(upper)
    if skull < 8:
        return False
    bulge = max(3, int(skull * 0.025))
    if max(lower) >= skull + bulge:
        return True
    valley = skull
    rebound = 0
    for width in lower:
        if width < valley:
            valley = width
        rebound = max(rebound, width - valley)
    # A lobe can widen after a dip and still stay under the skull's own
    # width. That rebound is the same bulge the crude test uses.
    return rebound >= bulge

def _limb(runs: list[list[int]], top: int, height: int, start: float, stop: float) -> tuple[int, bool]:
    """Median width of the thicker leg in a height band, and whether the legs are two masses."""
    widths: list[int] = []
    split = 0
    y0 = top + int(height * start)
    y1 = max(y0 + 1, top + int(height * stop))
    for y in range(y0, min(y1, len(runs))):
        row = sorted(runs[y], reverse=True)
        if not row:
            continue
        if len(row) >= 2 and row[1] >= row[0] * 0.45:
            split += 1
        widths.append(row[0])
    if not widths:
        return 0, False
    return _median(widths), split * 2 >= len(widths)


def _requested(gates: dict, view: str) -> list[dict]:
    return [item for item in gates["measures"] if item["view"] in (view, "any")]


def _blank_ratios() -> dict:
    return {
        "head_ratio": 0.0,
        "thigh_ratio": 0.0,
        "calf_ratio": 0.0,
        "aspect_ratio": 0.0,
        "head_px": 0,
        "chest_px": 0,
        "thigh_px": 0,
        "calf_px": 0,
    }


def _closed(gates: dict, view: str, reason: str) -> dict:
    """Fail the measures this asset asked for. Do not invent a body part it did not list."""
    failed: list[str] = []
    for item in _requested(gates, view):
        if item["kind"] != "ratio" or not item.get("high"):
            continue
        if item["high"] not in failed:
            failed.append(item["high"])
    if not failed:
        for item in _requested(gates, view):
            fail = item.get("fail") or item.get("high")
            if fail and fail not in failed:
                failed.append(fail)
    if not failed:
        failed = ["unmeasured"]
    return {"ok": False, "view": view, "failed": failed, "reason": reason, **_blank_ratios()}


def _apply(readings: dict, gates: dict) -> dict:
    kind = str(readings["view"])
    failed: list[str] = []
    for item in _requested(gates, kind):
        if item["kind"] == "flag":
            if item["id"] == "ears" and readings["ears"]:
                failed.append(item["fail"])
            continue
        if item["id"] != "aspect" and not readings["measurable"]:
            failed.append(item["high"])
            continue
        value = float(readings[item["field"]])
        if "max" in item and value > item["max"]:
            failed.append(item["high"])
        elif item.get("low") and "min" in item and value < item["min"]:
            failed.append(item["low"])
    asked = {item["id"] for item in _requested(gates, kind)}
    if "aspect" in asked and "head" not in asked:
        reason = f"{kind} aspect {readings['aspect_ratio']:.2f}"
    else:
        reason = (
            f"{kind} head {readings['head_ratio']:.2f} "
            f"thigh {readings['thigh_ratio']:.2f} calf {readings['calf_ratio']:.2f}"
        )
    if failed:
        reason += " fail " + ",".join(failed)
    return {
        "ok": not failed,
        "view": kind,
        "failed": failed,
        "reason": reason,
        "head_ratio": readings["head_ratio"],
        "thigh_ratio": readings["thigh_ratio"],
        "calf_ratio": readings["calf_ratio"],
        "aspect_ratio": readings["aspect_ratio"],
        "head_px": readings["head_px"],
        "chest_px": readings["chest_px"],
        "thigh_px": readings["thigh_px"],
        "calf_px": readings["calf_px"],
    }


def _silhouette(mask: bytearray, w: int, h: int, view: str | None) -> dict | None:
    spans, runs = _row_stats(mask, w, h)
    occupied = [y for y in range(h) if spans[y]]
    if len(occupied) < 16:
        return None
    top, bottom = occupied[0], occupied[-1]
    height = bottom - top + 1
    head_px, head_end, _necked = _head_width(spans, top, height)
    chest_px = _chest_width(spans, runs, top, bottom, head_end)
    thigh_px, split = _limb(runs, top, height, 0.62, 0.70)
    calf_px, _calf_split = _limb(runs, top, height, 0.80, 0.88)
    # An explicit back stays back. Front bands and the ear flag are not applied to it.
    kind = view if view in ("front", "side", "back") else ("front" if split else "side")
    width = max(spans[top:bottom + 1])
    measurable = chest_px >= 4 and head_px >= 4
    return {
        "view": kind,
        "head_ratio": round(head_px / chest_px, 3) if measurable else 0.0,
        "thigh_ratio": round(thigh_px / chest_px, 3) if measurable else 0.0,
        "calf_ratio": round(calf_px / chest_px, 3) if measurable else 0.0,
        "aspect_ratio": round(width / height, 3) if height else 0.0,
        "head_px": head_px,
        "chest_px": chest_px,
        "thigh_px": thigh_px,
        "calf_px": calf_px,
        "ears": bool(measurable and kind == "front" and _ear_lobes(spans, top, head_end)),
        "measurable": measurable,
    }


def measure_mask(mask: bytearray, w: int, h: int, gates: dict, *, view: str | None = None) -> dict:
    """Judge one silhouette by the measures this asset listed. view forces front, side, or back."""
    readings = _silhouette(mask, w, h, view)
    if readings is None:
        kind = view if view in ("front", "side", "back") else "front"
        return _closed(gates, kind, "no silhouette")
    body = [
        item for item in _requested(gates, readings["view"])
        if item["kind"] == "ratio" and item["id"] != "aspect"
    ]
    if body and not readings["measurable"]:
        return _closed(gates, readings["view"], "no ribcage to measure")
    return _apply(readings, gates)


def measure_image(path: Path, gates: dict, *, view: str | None = None) -> dict:
    """Measure a still. A missing file is an error. A blank plate fails the measures it was given."""
    if not path.is_file():
        raise ValueError(f"no image {path}")
    with Image.open(path) as im:
        mask, w, h = _mask(im)
    return measure_mask(mask, w, h, gates, view=view)


def measure_names() -> list[str]:
    """Every measure a subject can list, in the reader's own order."""
    return sorted([*_RATIO, *_FLAG])


def measure_views(name: str) -> tuple[str, ...] | None:
    """The views one measure can be taken from, in the order a reader
    tries them; None when the name is not a measure. An aspect reading
    rides any view a silhouette can read as, so its list runs to the
    back as well."""
    if name in _FLAG:
        return _FLAG[name]["views"]
    spec = _RATIO.get(name)
    if spec is None:
        return None
    views = tuple(v for v in spec["views"] if v != "any")
    return views + ("back",) if "any" in spec["views"] else views


def measure_field(name: str) -> str | None:
    """The readings field a ratio measure's value lives in; None for a
    flag measure (its value is the flag itself) or an unknown name."""
    spec = _RATIO.get(name)
    return spec["field"] if spec else None


def silhouette_readings(path: Path, *, view: str | None = None) -> dict | None:
    """One still's raw silhouette readings, unjudged: the head, thigh and
    calf ratios, the aspect ratio, the pixel widths behind them, the
    ear-lobe flag and the view the silhouette reads as (or the view it was
    forced to). None when the still holds no silhouette to read. The gates
    a subject lists stay gates_for's business — this is the evidence a
    gate judges, and the evidence a record can stand on when no gate was
    ever the question."""
    if not path.is_file():
        raise ValueError(f"no image {path}")
    with Image.open(path) as im:
        mask, w, h = _mask(im)
    return _silhouette(mask, w, h, view)


def with_reference(
    wip: Path, subject_id: str, measure: dict, deltas: dict, *, gates: dict | None = None,
) -> dict:
    """Fail a passing still that drifts from the first passing still of that asset and view.

    A stored still that misses the current gates is not that reference. The
    drift record names only the widths that moved, for this same view.
    """
    path = Path(wip) / "gen" / f"{subject_id}-proportion-ref.json"
    blob: dict = {}
    if path.is_file():
        blob = json.loads(path.read_text(encoding="utf-8"))
    kind = str(measure.get("view") or "front")
    ref = blob.get(kind)
    holds = _ref_holds(ref, gates) if isinstance(ref, dict) else False
    drifted = _drifted(measure, ref, deltas) if holds else {}
    failed = list(measure.get("failed") or [])
    if measure.get("ok") and drifted:
        failed.append("proportion_mismatch")
    elif measure.get("ok") and not holds:
        kept = ("ok", "view", "head_ratio", "thigh_ratio", "calf_ratio")
        blob[kind] = {key: measure[key] for key in kept}
        # aspect_ratio is a gated field. Leaving it out means an aspect
        # gate can never hold this still, so drift never fires (issue #1302).
        if "aspect_ratio" in measure:
            blob[kind]["aspect_ratio"] = measure["aspect_ratio"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(blob, indent=2) + "\n", encoding="utf-8")
    out = dict(measure)
    out["failed"] = failed
    out["ok"] = not failed
    if drifted:
        out["reference"] = drifted
    if failed and "proportion_mismatch" in failed:
        out["reason"] = str(measure.get("reason") or kind) + " fail " + ",".join(failed)
    return out


# How far a pose reading may drift from the source picture before it is named.
# Fractions of the frame (lean, centre) or of the figure height (leg gap).
_POSE_TOLERANCE = {"lean": 0.035, "centre": 0.03, "leg_gap": 0.02}


def pose_readings(mask: bytearray, w: int, h: int) -> dict | None:
    """Pose readings of one silhouette: lean, body centre and the gap between the legs.

    Lean is the top band's centre minus the bottom band's centre, centre is the whole
    silhouette's centre — both as fractions of the frame width. The leg gap is the
    median space between the two legs in the leg band, as a fraction of the figure
    height (0 when the legs read as one mass). None when there is no silhouette."""
    occupied = []
    for y in range(h):
        row = mask[y * w:(y + 1) * w]
        if any(row):
            occupied.append(y)
    if len(occupied) < 16:
        return None
    top, bottom = occupied[0], occupied[-1]
    height = bottom - top + 1

    def centre_x(y0: int, y1: int) -> float | None:
        total, count = 0, 0
        for y in range(max(top, y0), min(bottom, y1) + 1):
            row = mask[y * w:(y + 1) * w]
            for x, on in enumerate(row):
                if on:
                    total += x
                    count += 1
        return (total / count) / w if count else None

    top_cx = centre_x(top, top + int(height * 0.2))
    bottom_cx = centre_x(bottom - int(height * 0.2), bottom)
    whole_cx = centre_x(top, bottom)
    if top_cx is None or bottom_cx is None or whole_cx is None:
        return None
    gaps = []
    for y in range(top + int(height * 0.6), top + int(height * 0.95)):
        row = mask[y * w:(y + 1) * w]
        runs: list[tuple[int, int]] = []
        start = None
        for x, on in enumerate(row):
            if on and start is None:
                start = x
            elif not on and start is not None:
                runs.append((start, x - 1))
                start = None
        if start is not None:
            runs.append((start, w - 1))
        if len(runs) >= 2:
            gaps.append(runs[1][0] - runs[0][1] - 1)
    gaps.sort()
    leg_gap = (gaps[len(gaps) // 2] / height) if gaps else 0.0
    return {"lean": round(top_cx - bottom_cx, 4), "centre": round(whole_cx, 4),
            "leg_gap": round(leg_gap, 4)}


def source_match(source: Path, still: Path) -> list[dict]:
    """Match sentences for a tuned still that drifted from its source picture.

    One entry per drifted reading: {id, sentence}. Empty when either picture has no
    silhouette, or when every reading sits within tolerance of the source. The
    sentences only name the drift; whether a drift matters stays with the person."""
    readings = []
    for path in (source, still):
        if not Path(path).is_file():
            return []
        with Image.open(path) as im:
            mask, w, h = _mask(im)
        got = pose_readings(mask, w, h)
        if got is None:
            return []
        readings.append(got)
    base, now = readings
    out: list[dict] = []
    if abs(now["lean"] - base["lean"]) > _POSE_TOLERANCE["lean"]:
        side = "right" if now["lean"] > base["lean"] else "left"
        out.append({"id": "lean", "sentence": f"The silhouette leans further {side} than the source picture."})
    if abs(now["centre"] - base["centre"]) > _POSE_TOLERANCE["centre"]:
        side = "right" if now["centre"] > base["centre"] else "left"
        out.append({"id": "centre", "sentence": f"The body sits further {side} in the frame than in the source picture."})
    if abs(now["leg_gap"] - base["leg_gap"]) > _POSE_TOLERANCE["leg_gap"]:
        word = "wider" if now["leg_gap"] > base["leg_gap"] else "narrower"
        out.append({"id": "leg_gap", "sentence": f"The gap between the legs is {word} than in the source picture."})
    return out


def proportion_review(measure: dict) -> dict | None:
    """A failing measure is the whole review. A pass returns None so the vision pass still runs."""
    if measure.get("ok"):
        return None
    return merge_review(
        {"verdict": "fail", "failed": [], "checks": [], "clauses": {}},
        measure,
    )


def merge_review(doc: dict, measure: dict) -> dict:
    """Add measurement fails to a vision review. An empty fail list leaves the vision verdict."""
    failed = [str(item) for item in doc.get("failed") or []]
    checks = list(doc.get("checks") or [])
    for cid in measure.get("failed") or []:
        if cid not in failed:
            failed.append(cid)
        checks.append({"id": cid, "pass": False, "reason": measure.get("reason", "")})
    out = dict(doc)
    out["failed"] = failed
    out["checks"] = checks
    out["verdict"] = "fail" if failed else out.get("verdict", "pass")
    out["proportion"] = {key: measure[key] for key in _FIELDS if key in measure}
    return out


# The face count above which _raster welds before it fills (issue
# #2092). The scanline fill below is interpreted Python per face; the
# ordinary mesh population (the meshset's enrolled entries, the smoke
# cases' kept meshes) sits far under this, and their masks are drawn
# by the unmodified path. Above it, a mesh is dense enough that its
# faces are sub-pixel at the raster's own grid, and the weld in
# _cluster_faces reduces it to that grid before the same fill runs.
_RASTER_FACE_LIMIT = 500_000


def _cluster_faces(points, faces, horizontal: int, size: int):
    """Weld a too-dense mesh to the raster's own grid: vertices that
    fall in one cell (the projection's span divided by the grid's
    inner size, so a cell is about one pixel) merge at their mean
    position, and the faces the weld degenerates drop out. Returns
    (points, faces) as tuple lists for the scanline fill. The welded
    mesh's silhouette at grid resolution is the original's: the weld
    moves a vertex by less than a cell, and a face it removes covered
    less than a cell of the grid. A mesh that welds away entirely
    (every face inside two cells) returns its welded points with no
    faces, and the caller splats the points — the silhouette of a
    sub-grid blob is its points, one pixel each."""
    import numpy as np

    pts = np.asarray(points, dtype=np.float64)
    fac = np.asarray(faces, dtype=np.int64)
    xs, ys = pts[:, horizontal], pts[:, 1]
    span = max(float(xs.max() - xs.min()), float(ys.max() - ys.min()), 1e-6)
    cell = span / max(1, size - 16)
    keys = np.floor((pts - pts.min(axis=0)) / cell).astype(np.int64)
    _uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = np.asarray(inverse).reshape(-1)
    counts = np.bincount(inverse).astype(np.float64)
    welded = np.column_stack([
        np.bincount(inverse, weights=pts[:, axis], minlength=len(_uniq)) / counts
        for axis in range(3)])
    remapped = inverse[fac]
    keep = ((remapped[:, 0] != remapped[:, 1])
            & (remapped[:, 1] != remapped[:, 2])
            & (remapped[:, 0] != remapped[:, 2]))
    remapped = remapped[keep]
    new_points = [tuple(float(v) for v in p) for p in welded.tolist()]
    new_faces = [tuple(int(v) for v in f) for f in remapped.tolist()]
    return new_points, new_faces


def _raster(points: list[tuple[float, float, float]], faces: list[tuple[int, int, int]], horizontal: int, size: int = 180) -> bytearray:
    """Fill the mesh silhouette. horizontal 0 is X (front). horizontal 2 is Z (side)."""
    if not points:
        return bytearray(size * size)
    splat = False
    if len(faces) > _RASTER_FACE_LIMIT:
        points, faces = _cluster_faces(points, faces, horizontal, size)
        splat = not faces
    return _fill_raster(points, faces, horizontal, size, splat)


def _raster_welded(points: list[tuple[float, float, float]], faces: list[tuple[int, int, int]], horizontal: int, size: int = 180) -> bytearray:
    """The raster of a mesh _cluster_faces has already welded: the
    same fill _raster runs after its own weld, the same splat when
    the weld left no faces. A caller that holds the weld (the panel
    verdict's bounded route, issue #2361) skips _raster's weld step
    instead of paying it on a second full conversion."""
    if not points:
        return bytearray(size * size)
    return _fill_raster(points, faces, horizontal, size, not faces)


def _fill_raster(points: list[tuple[float, float, float]], faces: list[tuple[int, int, int]], horizontal: int, size: int, splat: bool) -> bytearray:
    xs = [point[horizontal] for point in points]
    ys = [point[1] for point in points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span = max(max_x - min_x, max_y - min_y, 1e-6)
    pad = 8
    scale = (size - 2 * pad) / span

    def project(index: int) -> tuple[float, float]:
        point = points[index]
        px = pad + (point[horizontal] - min_x) * scale
        py = pad + (max_y - point[1]) * scale
        return px, py

    mask = bytearray(size * size)

    if splat:
        for index in range(len(points)):
            px, py = project(index)
            x, y = int(px), int(py)
            if 0 <= x < size and 0 <= y < size:
                mask[y * size + x] = 1
        return mask

    def edge(a: tuple[float, float], b: tuple[float, float], y: float, hits: list[float]) -> None:
        y0, y1 = a[1], b[1]
        if y0 == y1 or y < min(y0, y1) or y > max(y0, y1):
            return
        hits.append(a[0] + (y - y0) / (y1 - y0) * (b[0] - a[0]))

    for tri in faces:
        proj = [project(tri[0]), project(tri[1]), project(tri[2])]
        y0 = max(0, int(min(p[1] for p in proj)))
        y1 = min(size - 1, int(max(p[1] for p in proj)))
        for y in range(y0, y1 + 1):
            hits: list[float] = []
            edge(proj[0], proj[1], y + 0.5, hits)
            edge(proj[1], proj[2], y + 0.5, hits)
            edge(proj[2], proj[0], y + 0.5, hits)
            if len(hits) < 2:
                continue
            x0 = max(0, int(min(hits)))
            x1 = min(size - 1, int(max(hits)))
            row = y * size
            for x in range(x0, x1 + 1):
                mask[row + x] = 1
    return mask


def _skip(view: str) -> dict:
    return {"ok": True, "view": view, "failed": [], "reason": f"{view} not requested", **_blank_ratios()}


# A background panel baked into a mesh reads, from the front, as a solid
# rectangle: it fills (nearly) its whole outline box, where a figure —
# however bulky — leaves the gaps between head, arms and legs empty. It
# also covers much of the frame; a small solid part does neither at once.
_PANEL_FILL = 0.90
_PANEL_COVER = 0.40


def panel_reading(mask: bytearray, size: int) -> dict | None:
    """The front projection's panel reading, or None when it is not a panel.

    The readings (the outline box's fill, the frame's cover) ride along so
    the verdict can quote them."""
    total = sum(mask)
    if not total:
        return None
    rows = [y for y in range(size) if any(mask[y * size:(y + 1) * size])]
    if not rows:
        return None
    top, bottom = rows[0], rows[-1]
    left = min(x for y in range(top, bottom + 1) for x in range(size) if mask[y * size + x])
    right = max(x for y in range(top, bottom + 1) for x in range(size) if mask[y * size + x])
    fill = total / ((bottom - top + 1) * (right - left + 1))
    cover = total / (size * size)
    if fill >= _PANEL_FILL and cover >= _PANEL_COVER:
        return {"fill": round(fill, 3), "cover": round(cover, 3)}
    return None


def _panel_reason(reading: dict) -> str:
    return ("the mesh carries its background as a solid panel: the front projection fills "
            f"{reading['fill']:.0%} of its outline, a plaque rather than a figure, "
            "so there are no proportions to measure")


def panel_verdict_from_raster(mask: bytearray, size: int) -> dict | None:
    """One front-projection raster's panel verdict ({fill, cover,
    reason}), or None when it carries no panel: panel_verdict's
    reading, taken on a raster the caller already holds. A mesh
    context rasters the front projection at this size when it loads
    (issue #2321), so the verdict can ride the context instead of
    reloading the mesh for every panel claim a reading raises."""
    reading = panel_reading(mask, size)
    if reading is None:
        return None
    return {**reading, "reason": _panel_reason(reading)}


# The panel verdict is a pure function of the mesh file, so repeat
# calls on an unchanged file collapse into the first (issue #2361,
# the path route's half of #2321's per-context memo): the memo is
# keyed by path + the file's fingerprint (size and mtime), so a
# rewritten file re-reads. The cap keeps a long-lived judge process
# from holding every mesh it has ever seen; clearing costs a reload,
# never a verdict.
_PANEL_VERDICT_MEMO: dict[tuple[str, int, int], dict | None] = {}
_PANEL_VERDICT_MEMO_LIMIT = 512
_PANEL_VERDICT_UNSET = object()


def panel_verdict(path: Path) -> dict | None:
    """One mesh file's panel verdict ({fill, cover, reason}), or None when it carries no panel.

    For judges that run without measure gates: a plaque is not a body,
    whatever would have been measured on it."""
    path = Path(path)
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    verdict = _PANEL_VERDICT_MEMO.get(key, _PANEL_VERDICT_UNSET)
    if verdict is _PANEL_VERDICT_UNSET:
        verdict = _panel_verdict_uncached(path)
        if len(_PANEL_VERDICT_MEMO) >= _PANEL_VERDICT_MEMO_LIMIT:
            _PANEL_VERDICT_MEMO.clear()
        _PANEL_VERDICT_MEMO[key] = verdict
    return dict(verdict) if verdict is not None else None


def _panel_verdict_uncached(path: Path) -> dict | None:
    """The verdict computed from the file: the load, and only the
    conversion the capped raster consumes. A mesh past the raster's
    face limit is welded from the loaded arrays themselves — the
    weld's input is the whole mesh either way, but the Python tuple
    conversion the fill runs on is paid only on the welded subset
    _cluster_faces returns, never on every face the file carries
    (issue #2361: on a multi-million-face mesh the full conversion
    alone was minutes per call). The weld's numbers are the arrays'
    own, so the reading is the standing route's reading."""
    from depthdriver.mesh import glb

    pts, tris = glb.load(path)
    if not len(tris):
        return None
    if len(tris) > _RASTER_FACE_LIMIT:
        points, faces = _cluster_faces(pts, tris, 0, 180)
        return panel_verdict_from_raster(_raster_welded(points, faces, 0), 180)
    points = [tuple(float(v) for v in p) for p in pts.tolist()]
    faces = [tuple(int(v) for v in f) for f in tris.tolist()]
    return panel_verdict_from_raster(_raster(points, faces, 0), 180)


def refine_reading(before: Path, after: Path) -> dict:
    """The before/after read of one refine: the fed body's and the
    returned body's vertex and face counts, how far the returned
    body's silhouette moved from the fed body's (front and side
    projections; the differing share of the two silhouettes' union,
    and the two views combined), and each axis's extent in the
    returned body as a ratio of the fed body's.

    Each projection is drawn in its own mesh's frame (see _raster),
    so the silhouette share reads shape change only: a moved or
    uniformly rescaled copy of the fed body reads as no change,
    and the extent ratios are what catch the rescale. Raises
    whatever glb.load raises on an unreadable file."""
    from depthdriver.mesh import glb

    def load(path: Path):
        pts, tris = glb.load(Path(path))
        return ([tuple(float(v) for v in p) for p in pts.tolist()],
                [tuple(int(v) for v in f) for f in tris.tolist()])

    bp, bf = load(before)
    ap, af = load(after)
    per_view: dict[str, float] = {}
    diff = union = 0
    for axis, name in ((0, "front"), (2, "side")):
        a = _raster(bp, bf, axis)
        b = _raster(ap, af, axis)
        d = sum(1 for x, y in zip(a, b) if x != y)
        u = sum(1 for x, y in zip(a, b) if x or y)
        per_view[name] = round(d / u, 4) if u else 0.0
        diff += d
        union += u
    extents: dict[str, float] = {}
    for axis, name in ((0, "x"), (1, "y"), (2, "z")):
        fed = (max(p[axis] for p in bp) - min(p[axis] for p in bp)) if bp else 0.0
        got = (max(p[axis] for p in ap) - min(p[axis] for p in ap)) if ap else 0.0
        extents[name] = round(got / fed, 3) if fed > 0 else 0.0
    return {"verts_before": len(bp), "verts_after": len(ap),
            "faces_before": len(bf), "faces_after": len(af),
            "silhouette_front": per_view["front"], "silhouette_side": per_view["side"],
            "silhouette_delta": round(diff / union, 4) if union else 0.0,
            "extent_x": extents["x"], "extent_y": extents["y"], "extent_z": extents["z"]}


# How much wider than its own upper body a mesh may run at mid-height
# before the width is an attached sheet rather than the figure, and
# how much of the height that width must span before it counts
# (issue #1007). The kept smith body that filed the issue runs 2.4x
# on the front axis across 0.61 of its height: a curved sheet rising
# half the figure's height from a ground sheet at its feet, one piece
# with the body, so the one-body check passed it and — the asset
# listing no measures — no silhouette read of any kind ran. A
# standing figure's mid-height is hips and coat, no wider than the
# body above by this much; a floor-length dress flares below the
# mid bands, not through them, and a cape's backward spread at
# mid-height spans far less of the height than the sheet did.
_FLARE_BAR = 2.0
_FLARE_MIN_SHARE = 0.45
_FLARE_AXES = (("front", 0), ("side", 2))


def appendage_reading(points: list) -> dict | None:
    """The mid-height flare of one mesh's vertices, or None when no
    axis flares past the bar. Mid-height (30–50% of the span) is read
    against the upper body (60–100%): geometry a figure grows —
    legs, hips, a coat — is never this much wider there than the
    body above it, across this much of the height; a sheet or train
    fused to the body is exactly that."""
    if not points:
        return None
    ys = [p[1] for p in points]
    lo, hi = min(ys), max(ys)
    span = hi - lo
    if span <= 0:
        return None
    worst = None
    for name, axis in _FLARE_AXES:
        mid = [p[axis] for p in points if lo + 0.3 * span <= p[1] <= lo + 0.5 * span]
        upper = [p[axis] for p in points if p[1] >= lo + 0.6 * span]
        if not mid or not upper:
            continue
        mid_ext = max(mid) - min(mid)
        up_ext = max(upper) - min(upper)
        if up_ext <= 0:
            continue
        ratio = mid_ext / up_ext
        if (ratio > _FLARE_BAR and mid_ext >= _FLARE_MIN_SHARE * span
                and (worst is None or ratio > worst["ratio"])):
            worst = {"axis": name, "ratio": round(ratio, 2),
                     "mid_share": round(mid_ext / span, 3),
                     "upper_share": round(up_ext / span, 3)}
    return worst


def _appendage_reason(reading: dict) -> str:
    return (f"the mesh flares to {reading['ratio']:.1f}x its upper body's width at mid-height "
            f"on the {reading['axis']} axis, across {reading['mid_share']:.0%} of its height — "
            "an attached sheet or train a standing figure does not grow, "
            "and no listed measure was there to catch it")


def appendage_verdict(path: Path) -> dict | None:
    """One mesh file's appendage verdict ({axis, ratio, mid_share,
    upper_share, reason}), or None when no axis flares.

    Runs whether or not the asset lists measures: attached geometry
    is not a body part, whatever would have been measured on it."""
    from depthdriver.mesh import glb

    pts, tris = glb.load(path)
    if not len(tris):
        return None
    points = [tuple(float(v) for v in p) for p in pts.tolist()]
    reading = appendage_reading(points)
    if reading is None:
        return None
    return {**reading, "reason": _appendage_reason(reading)}


def check_glb(path: Path, gates: dict) -> dict:
    """Project a GLB and judge the views this asset listed. A fragment is the mesh check's job.

    A mesh carrying its background as a panel (#641) fails the front under
    its own name — background_panel — before any proportion is read off
    it: a plaque's 1.00/1.00/1.00 ratios are the panel's shape, not a
    body's, and naming them as proportion failures sends the fix to the
    wrong place."""
    from depthdriver.mesh import glb

    pts, tris = glb.load(path)
    points = [tuple(float(v) for v in p) for p in pts.tolist()]
    faces = [tuple(int(v) for v in f) for f in tris.tolist()]
    wants = {
        "front": any(item["view"] in ("front", "any") for item in gates["measures"]),
        "side": any(item["view"] in ("side", "any") for item in gates["measures"]),
    }
    panel = None
    if not faces:
        front = _closed(gates, "front", "mesh has no triangles") if wants["front"] else _skip("front")
        side = _closed(gates, "side", "mesh has no triangles") if wants["side"] else _skip("side")
    else:
        front_mask = _raster(points, faces, 0)
        panel = panel_reading(front_mask, 180)
        if panel is not None:
            front = {"ok": False, "view": "front", "failed": ["background_panel"],
                     "reason": _panel_reason(panel), **_blank_ratios()}
        elif wants["front"]:
            front = measure_mask(front_mask, 180, 180, gates, view="front")
        else:
            front = _skip("front")
        side = measure_mask(_raster(points, faces, 2), 180, 180, gates, view="side") if wants["side"] else _skip("side")
    failed: list[str] = []
    if wants["front"] or panel is not None:
        failed.extend(f"front {cid}" for cid in front["failed"])
    if wants["side"]:
        failed.extend(f"side {cid}" for cid in side["failed"])
    reason = f"front {front['reason']}; side {side['reason']}"
    return {"ok": not failed, "reason": reason, "failed": failed, "front": front, "side": side}


