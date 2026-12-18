"""Pool-sheet pattern consistency: a pattern that stands in one view of a
subject's sheets and in no other (issue #2400).

A pool sheet teaches every generation fed from the pool what the subject
wears. When one view of a garment carries a pattern the other views do
not — the recorded case is a plaid crosshatch on a jacket tail in the
front view of a chibi sheet whose side and back views are solid — the
sheet teaches the error as canon. This check reads every current pool
picture of every subject, splits multi-view sheets into their panels,
and compares pattern presence per colour region across the views of a
sheet set, and across a subject's sibling sheets view by view.

The pattern read, per region (a colour cluster) in one view: a second
colour (the line colour) falling inside the region's filled silhouette
is measured two ways — **line-thin**, the share of its pixels whose 5x5
neighbourhood is mostly not itself (a lattice is made of thin lines;
shading lies in patches, whose interiors fail this), and **short runs**,
the share of the region's own pixels sitting in runs of at most a
fortieth of the panel height inside the two-colour span (a lattice chops
the base colour into short runs; a solid garment's runs are long). A
view reads patterned for a region/line pair when both measures clear
their lines; a candidate is a pair patterned in exactly one view and
flat in every other view it was measured in, with the line-thin margin
over the other views named. Both lines were set from the recorded case's
own measures (front 0.39/0.42 against side 0.23/0.24 and back 0.25/0.11)
with the shading reads of the same sheet as the negative control.

Candidates only: whether a flagged variation is a defect against the
subject's canon or a legitimate variant is a person's call, per
candidate. The check never edits a store or an image. A clean read does
not establish that a pool is pattern-consistent: a pattern whose line
colour clusters with its base colour, a pattern finer than the cell
scale, and a view the pool does not hold are all outside this read.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.core.store import Store
from depthdriver.data.refs import _abs, is_video
from depthdriver.imaging.stripgrid import BG_DIFF, content_groups


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square dilation by shift-or, separable over the two axes (the
    imaging mask helpers' PIL rank filter costs half a second a call
    at sheet sizes; this is the same Chebyshev dilation in numpy)."""
    if radius <= 0:
        return mask
    grown = mask.copy()
    for s in range(1, radius + 1):
        grown[:, s:] |= mask[:, :-s]
        grown[:, :-s] |= mask[:, s:]
    out = grown.copy()
    for s in range(1, radius + 1):
        out[s:, :] |= grown[:-s, :]
        out[:-s, :] |= grown[s:, :]
    return out


def _erode(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square erosion, outside the picture counting as empty."""
    if radius <= 0:
        return mask
    return ~_dilate(~mask, radius)


def _content_mask(rgba: Image.Image) -> np.ndarray:
    """A panel's drawn content, by the strip grid's rule (the panels
    are cut by that segmentation, so the read uses its mask): alpha
    where the picture carries any, else colour differing from the
    border's modal colour by more than the strip grid's line."""
    alpha = np.asarray(rgba)[:, :, 3]
    if int(alpha.min()) < 250:
        return alpha > 127
    rgb = np.asarray(rgba.convert("RGB")).astype(int)
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    values, counts = np.unique(border, axis=0, return_counts=True)
    background = values[counts.argmax()]
    return np.abs(rgb - background).sum(axis=2) > BG_DIFF

# Colour clustering: exact colours are binned at this step, bins chain
# into a cluster while each new bin sits within CHAIN of a member and
# within SPREAD of the cluster's seed — a garment's shades chain
# together, a plaid's dark line colour (a hundred points from the base
# red in the recorded case) stays its own cluster.
BIN_STEP = 16
CHAIN = 34.0
SPREAD = 58.0
MIN_BIN = 60
# A region worth measuring: at least this many pixels and this share of
# the panel's content, among the panel's largest clusters.
MIN_REGION_PX = 400
MIN_REGION_SHARE = 0.01
MAX_CLUSTERS = 10
# The region's filled silhouette (its closing at the closing radius)
# may exceed the region's own area by at most this before the "region"
# is a network of lines rather than a garment piece.
ZONE_FILL_MAX = 1.8
# The line colour inside the silhouette: at least this many pixels and
# this share of the silhouette, and no more than half of it (past half
# it is not lines on a ground, it is the other half of the garment).
MIN_LINE_PX = 80
LINE_SHARE_MIN = 0.03
LINE_SHARE_MAX = 0.50
# The two pattern measures and their lines (see the module docstring
# for the measures these were set from).
THIN_MIN = 0.33
RUN_MIN = 0.33
THIN_MARGIN = 0.05
# Region and line colours match across views within these distances.
REGION_MATCH = 30.0
LINE_MATCH = 32.0
# A cell of the silhouette counts as pattern-dense when the line colour
# covers at least this share of it; the dense cells' centroid names
# where in the view the pattern sits.
DENSE_CELL_SHARE = 0.12
# Panels whose drawn content stands shorter than this are not read:
# at sprite scale the measures cannot separate a lattice from pixel
# grain (every shading edge reads thin, every run reads short), so a
# small picture is named too small rather than read badly.
MIN_PANEL_HEIGHT = 320

VIEW_WORDS = ("front", "side", "back", "three-quarter", "quarter", "left", "right")
PANEL_VIEWS = ("front", "side", "back")
PIC_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def colour_name(rgb) -> str:
    """A plain-words name for a colour: a lightness word over a hue word,
    from the colour itself. Names are for reading, not for matching —
    matching is by the numbers."""
    r, g, b = (float(v) for v in rgb)
    mx, mn = max(r, g, b), min(r, g, b)
    light = (mx + mn) / 2 / 255
    if mx - mn < 18:
        return "black" if light < 0.16 else "white" if light > 0.88 else "grey"
    if mx == r:
        hue = (60 * ((g - b) / (mx - mn)) + 360) % 360
    elif mx == g:
        hue = 60 * ((b - r) / (mx - mn)) + 120
    else:
        hue = 60 * ((r - g) / (mx - mn)) + 240
    word = ("red" if hue < 15 or hue >= 345 else
            "orange" if hue < 45 else
            "yellow" if hue < 70 else
            "green" if hue < 160 else
            "teal" if hue < 195 else
            "blue" if hue < 255 else
            "purple" if hue < 290 else "pink")
    if word in ("orange", "yellow") and light < 0.32:
        word = "brown"
    if light < 0.30:
        return f"dark {word}"
    if light > 0.72:
        return f"pale {word}"
    return word


def _panels(im: Image.Image) -> list[tuple[int, int]]:
    """The column spans of a picture's views: a multi-view sheet splits
    into its panels (the strip grid's segmentation); a single figure is
    one span, the whole width."""
    groups = content_groups(im)
    if len(groups) <= 1:
        return [(0, im.width)]
    return [(g["x0"], g["x1"]) for g in groups]


def _clusters(arr: np.ndarray, mask: np.ndarray) -> list[dict]:
    """The panel's colour clusters, largest first: {col, n, mask}.
    Bin means come from one bincount pass per channel, and each
    cluster's mask is one equality read over the bin-index array —
    at sheet sizes the naive per-bin mask scans cost seconds."""
    q = arr // BIN_STEP
    keys = q[:, :, 0] * 256 + q[:, :, 1] * 16 + q[:, :, 2]
    vals, inverse, counts = np.unique(keys[mask], return_inverse=True, return_counts=True)
    flat = arr[mask]
    means = np.stack([np.bincount(inverse, weights=flat[:, ch], minlength=len(vals))
                      for ch in range(3)], axis=1) / counts[:, None]
    bins: list[dict] = []
    for idx in np.argsort(-counts):
        if int(counts[idx]) < MIN_BIN:
            break
        bins.append({"n": int(counts[idx]), "col": means[idx], "bin": int(idx)})
    # The whole panel's bin index per pixel (only content pixels carry one).
    bin_at = np.full(keys.shape, -1, np.int32)
    bin_at[mask] = inverse
    claimed = [False] * len(bins)
    clusters: list[dict] = []
    for i, seed in enumerate(bins):
        if claimed[i]:
            continue
        claimed[i] = True
        members, frontier = [i], [i]
        while frontier:
            nxt = []
            for f in frontier:
                for j, other in enumerate(bins):
                    if claimed[j]:
                        continue
                    if (np.linalg.norm(other["col"] - bins[f]["col"]) < CHAIN
                            and np.linalg.norm(other["col"] - seed["col"]) < SPREAD):
                        claimed[j] = True
                        members.append(j)
                        nxt.append(j)
            frontier = nxt
        n = sum(bins[j]["n"] for j in members)
        col = np.average([bins[j]["col"] for j in members], axis=0,
                         weights=[bins[j]["n"] for j in members])
        member_bins = [bins[j]["bin"] for j in members]
        clusters.append({"col": col, "n": n, "mask": np.isin(bin_at, member_bins) & mask})
    clusters.sort(key=lambda c: -c["n"])
    return clusters


def _thin_share(line: np.ndarray) -> float:
    """The share of the line colour's pixels whose 5x5 neighbourhood is
    mostly not the line colour — lattice lines pass, shading patches
    (whose interiors are all themselves) fail."""
    cnt = np.zeros(line.shape, np.int32)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            cnt += np.roll(np.roll(line, dy, 0), dx, 1)
    return float(((cnt < 13) & line).sum() / max(int(line.sum()), 1))


def _run_lengths(mask: np.ndarray) -> np.ndarray:
    """Each pixel's run length along rows, for a bool mask."""
    out = np.zeros(mask.shape, np.int32)
    for r in range(mask.shape[0]):
        row = mask[r]
        if not row.any():
            continue
        d = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
        for s, e in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
            out[r, s:e] = e - s
    return out


def _short_run_share(region: np.ndarray, cap: int) -> float:
    """The share of the region's pixels in runs of at most `cap`, along
    rows and columns averaged. The region's runs are already broken
    wherever another colour crosses it, so the raw run lengths carry
    the read (verified identical to the span-clipped read on the
    recorded case: 0.42 front against 0.24 side and 0.11 back)."""
    y0, y1, x0, x1 = _bbox(region)
    sub = region[y0:y1, x0:x1]
    across = _run_lengths(sub)
    down = _run_lengths(sub.T).T
    frac = ((across <= cap) & sub).sum() / max(int(sub.sum()), 1)
    frac += ((down <= cap) & sub).sum() / max(int(sub.sum()), 1)
    return float(frac / 2)


def _bbox(mask: np.ndarray) -> tuple[int, int, int, int]:
    ys = np.where(mask.any(axis=1))[0]
    xs = np.where(mask.any(axis=0))[0]
    return int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1


def _position(zone: np.ndarray, line: np.ndarray, cell: int) -> str:
    """Where the pattern-dense cells sit in the view, in plain words."""
    y0, y1, x0, x1 = _bbox(zone)
    zsub, lsub = zone[y0:y1, x0:x1], line[y0:y1, x0:x1]
    pts = []
    for cy in range(0, zsub.shape[0], cell):
        for cx in range(0, zsub.shape[1], cell):
            zs = zsub[cy:cy + cell, cx:cx + cell]
            if zs.sum() >= 10 and lsub[cy:cy + cell, cx:cx + cell].sum() >= DENSE_CELL_SHARE * zs.sum():
                pts.append((x0 + cx + cell / 2, y0 + cy + cell / 2))
    if not pts:
        return ""
    hx = float(np.mean([p[0] for p in pts])) / zone.shape[1]
    hy = float(np.mean([p[1] for p in pts])) / zone.shape[0]
    horiz = "left" if hx < 0.38 else "right" if hx > 0.62 else "centre"
    vert = "upper" if hy < 0.38 else "lower" if hy > 0.62 else "middle"
    return f"{horiz}/{vert}"


def _pair_measures(clusters: list[dict], mask: np.ndarray) -> list[dict]:
    """Every region/line pair's pattern measures in one view picture:
    {region, line, thin, shortrun, share, position}."""
    height = mask.shape[0]
    cell = min(48, max(10, round(height / 28)))
    radius = min(12, max(3, round(height / 90)))
    run_cap = max(6, round(height / 40))
    total = int(mask.sum())
    out: list[dict] = []
    for region in clusters[:MAX_CLUSTERS]:
        if region["n"] < max(MIN_REGION_PX, MIN_REGION_SHARE * total):
            continue
        # The closing is local within its radius, so it runs on the
        # region's box (padded by the radius) rather than the panel.
        ry0, ry1, rx0, rx1 = _bbox(region["mask"])
        py0, py1 = max(0, ry0 - radius), min(mask.shape[0], ry1 + radius)
        px0, px1 = max(0, rx0 - radius), min(mask.shape[1], rx1 + radius)
        closed = _erode(_dilate(region["mask"][py0:py1, px0:px1], radius), radius)
        zone = np.zeros_like(mask)
        zone[py0:py1, px0:px1] = closed & mask[py0:py1, px0:px1]
        if zone.sum() / region["n"] > ZONE_FILL_MAX:
            continue
        shortrun = _short_run_share(region["mask"], run_cap)
        for line in clusters[:MAX_CLUSTERS]:
            if line is region:
                continue
            inside = zone & line["mask"]
            n_in = int(inside.sum())
            if n_in < MIN_LINE_PX:
                continue
            share = n_in / int(zone.sum())
            if not (LINE_SHARE_MIN <= share <= LINE_SHARE_MAX):
                continue
            y0, y1, x0, x1 = _bbox(inside)
            thin = _thin_share(inside[y0:y1, x0:x1])
            out.append({"region": region["col"], "line": line["col"],
                        "region_px": region["n"],
                        "thin": round(thin, 2), "shortrun": round(shortrun, 2),
                        "share": round(float(share), 3),
                        "position": _position(zone, inside, cell)})
    return out


def _panel_measures(im: Image.Image, span: tuple[int, int]) -> list[dict] | None:
    """One panel's pair measures; None when the panel's content stands
    under the height floor (too small to read, named by the caller),
    and an empty list when it holds too little content to read."""
    x0, x1 = span
    crop = im.crop((x0, 0, x1, im.height)).convert("RGB")
    mask = _content_mask(crop.convert("RGBA"))
    if int(mask.sum()) < 400:
        return []
    ys = np.where(mask.any(axis=1))[0]
    if int(ys.max()) + 1 - int(ys.min()) < MIN_PANEL_HEIGHT:
        return None
    crop = crop.crop((0, int(ys.min()), crop.width, int(ys.max()) + 1))
    mask = mask[int(ys.min()):int(ys.max()) + 1]
    arr = np.asarray(crop).astype(int)
    return _pair_measures(_clusters(arr, mask), mask)


def _filename_view(stem: str) -> tuple[str, str] | None:
    """A loose picture's (set, view) from its file name: the view word
    among its dash/underscore parts, the set being the name with the
    view word and any trailing frame or variant token removed. None
    when the name carries no view word — the picture is not a view of
    a sheet set this check can compare."""
    parts = stem.replace("_", "-").split("-")
    for i, part in enumerate(parts):
        view = None
        used = 1
        if part in VIEW_WORDS:
            view = part
        elif part == "three" and i + 1 < len(parts) and parts[i + 1] == "quarter":
            view, used = "three-quarter", 2
        if view is None:
            continue
        rest = parts[:i] + parts[i + used:]
        while rest and (len(rest[-1]) == 1 or rest[-1] == "px"):
            rest.pop()
        return "-".join(rest) or stem, view
    return None


def _subject_pictures(store: Store, doc: dict) -> tuple[list[dict], list[str]]:
    """One subject's view pictures: {set, view, file, measures} per
    panel of every current pool picture that names a view — by family
    and slot, or by file name for loose entries. Multi-panel sheets
    denominate their panels by position (front, side, back, then
    panel N). Unreadable pictures are named in the skipped list."""
    pictures: list[dict] = []
    skipped: list[str] = []
    refs = doc.get("refs")
    pool = refs.get("pool") if isinstance(refs, dict) else None
    if not isinstance(pool, list):
        return pictures, skipped
    for entry in pool:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            continue
        if entry.get("superseded") or is_video(entry):
            continue
        path = _abs(store, entry["path"])
        if path.suffix.lower() not in PIC_SUFFIXES or not path.is_file():
            continue
        family = entry.get("family")
        slot = entry.get("slot")
        if family and slot in VIEW_WORDS:
            set_key, declared = str(family), str(slot)
        elif family:
            continue  # a family picture with no view slot is not a view picture
        else:
            found = _filename_view(path.stem)
            if found is None:
                continue
            set_key, declared = found
        try:
            with Image.open(path) as im:
                im.load()
                spans = _panels(im)
                for n, span in enumerate(spans):
                    if len(spans) == 1:
                        view = declared
                    elif n < len(PANEL_VIEWS):
                        view = PANEL_VIEWS[n]
                    else:
                        view = f"panel {n + 1}"
                    measures = _panel_measures(im, span)
                    if measures is None:
                        skipped.append(f"{doc['type']}/{doc['id']}: {path.name} "
                                       f"stands under the pattern read's height floor "
                                       f"({MIN_PANEL_HEIGHT}px of drawn content)")
                        continue
                    pictures.append({"set": set_key, "view": view, "file": path.name,
                                       "measures": measures})
        except (OSError, ValueError):
            skipped.append(f"{doc['type']}/{doc['id']}: {path.name} could not be read as a picture")
    return pictures, skipped


def _patterned(measure: dict) -> bool:
    return measure["thin"] >= THIN_MIN and measure["shortrun"] >= RUN_MIN


def _candidates_in_group(rows: list[dict], axis: str) -> list[dict]:
    """Rows are pair measures from one comparison group, each tagged
    with its `label` (a view, or a sheet set) and its picture. The
    grouping is by region: a view may hold the region with several
    line colours, or with none that pass the share floor — a line
    colour absent from a view is that view reading flat, not the
    pair being unmeasured. A region patterned (any of its line
    colours over both lines) in exactly one label, flat in at least
    one other, with the thin margin over every other label's read of
    the same line colour, is a candidate."""
    groups: list[dict] = []
    for row in rows:
        for g in groups:
            if np.linalg.norm(g["region"] - row["region"]) <= REGION_MATCH:
                g["rows"].append(row)
                break
        else:
            groups.append({"region": row["region"], "rows": [row]})
    out: list[dict] = []
    for g in groups:
        by_label: dict[str, list[dict]] = {}
        for row in g["rows"]:
            by_label.setdefault(row["label"], []).append(row)
        if len(by_label) < 2:
            continue
        patterned = [label for label, rs in by_label.items() if any(_patterned(r) for r in rs)]
        if len(patterned) != 1:
            continue
        label = patterned[0]
        hot = max((r for r in by_label[label] if _patterned(r)), key=lambda r: r["thin"])
        others_thin: dict[str, float] = {}
        for other, rs in by_label.items():
            if other == label:
                continue
            same_line = [r["thin"] for r in rs
                         if np.linalg.norm(r["line"] - hot["line"]) <= LINE_MATCH]
            others_thin[other] = max(same_line) if same_line else 0.0
        if any(hot["thin"] - t < THIN_MARGIN for t in others_thin.values()):
            continue
        out.append({"label": label, "hot": hot, "others": by_label, "axis": axis,
                    "region": g["region"], "line": hot["line"]})
    return out


def sheet_pattern_candidates(store: Store, subject_id: str | None = None) -> dict:
    """Read every subject's pool sheets (or one subject's) and return
    the pattern-consistency candidates: {candidates, subjects,
    pictures, skipped}. Each candidate names the subject, the sheet
    set and file, the view, the region and where in the view it sits,
    and the variance — the pattern measures in the standing view
    against every view it was compared with. Read-only."""
    candidates: list[dict] = []
    skipped: list[str] = []
    n_subjects = n_pictures = 0
    for row in store.list_subjects():
        if subject_id is not None and row["id"] != subject_id:
            continue
        try:
            doc = store.load_raw(row["id"])
        except (ValueError, OSError):
            continue
        pictures, miss = _subject_pictures(store, doc)
        skipped += miss
        if not pictures:
            continue
        n_subjects += 1
        n_pictures += len(pictures)
        subject = f"{doc['type']}/{doc['id']}"
        found: dict[tuple, tuple] = {}

        def keep(cand: dict, set_key: str) -> None:
            """One candidate per pattern: the same line colour standing
            in the same view of the same file, read against two shades
            of one garment (its base and its shading tone, whose closing
            zones overlap on the same lattice), is one candidate — the
            larger region's read stands. A within-set read (more views
            compared) stands over an across-set read of the same
            pattern."""
            hot_pic = cand["hot"]["pic"]
            rank = 0 if cand["axis"] == "view" else 1
            key = (hot_pic["file"], hot_pic["view"],
                   tuple(np.round(cand["line"] / 16) * 16))
            if key in found:
                old_cand, _old_set, _old_pic, old_rank = found[key]
                if np.linalg.norm(old_cand["region"] - cand["region"]) > 2 * REGION_MATCH:
                    key = key + (tuple(np.round(cand["region"] / 16) * 16),)
                elif rank > old_rank or (rank == old_rank
                                         and cand["hot"]["region_px"] <= old_cand["hot"]["region_px"]):
                    return
            found[key] = (cand, set_key, hot_pic, rank)

        # Within each sheet set, view against view.
        sets: dict[str, list[dict]] = {}
        for pic in pictures:
            sets.setdefault(pic["set"], []).append(pic)
        for set_key, pics in sets.items():
            rows = [{**m, "label": pic["view"], "pic": pic}
                    for pic in pics for m in pic["measures"]]
            for cand in _candidates_in_group(rows, "view"):
                keep(cand, set_key)
        # Across sibling sets, the same view in one set against another.
        views: dict[str, list[dict]] = {}
        for pic in pictures:
            views.setdefault(pic["view"], []).append(pic)
        for view, pics in views.items():
            if len({p["set"] for p in pics}) < 2:
                continue
            rows = [{**m, "label": pic["set"], "pic": pic}
                    for pic in pics for m in pic["measures"]]
            for cand in _candidates_in_group(rows, "sheet"):
                keep(cand, cand["hot"]["pic"]["set"])
        for cand, set_key, hot_pic, _rank in found.values():
            region, line = cand["region"], cand["line"]
            other_words = []
            for label, rs in sorted(cand["others"].items()):
                if label == cand["label"]:
                    continue
                same_line = [r for r in rs
                             if np.linalg.norm(r["line"] - line) <= LINE_MATCH]
                if same_line:
                    best = max(same_line, key=lambda r: r["thin"])
                    other_words.append(f"{label}: line-thin {best['thin']:.2f}, "
                                       f"short runs {best['shortrun']:.2f}")
                else:
                    other_words.append(f"{label}: no such lines inside the region")
            others = "; ".join(other_words)
            axis_word = "view" if cand["axis"] == "view" else "sheet"
            variance = (f"pattern measures — {cand['label']}: line-thin {cand['hot']['thin']:.2f}, "
                        f"short runs {cand['hot']['shortrun']:.2f}; {others} — "
                        f"the pattern stands in one {axis_word} only")
            candidates.append({
                "subject": subject, "sheet": set_key, "file": hot_pic["file"],
                "view": hot_pic["view"],
                "region": (f"{colour_name(region)} region "
                           f"(rgb {int(region[0])}, {int(region[1])}, {int(region[2])}) with "
                           f"{colour_name(line)} lines "
                           f"(rgb {int(line[0])}, {int(line[1])}, {int(line[2])})"),
                "position": cand["hot"]["position"],
                "variance": variance})
    candidates.sort(key=lambda c: (c["subject"], c["sheet"], c["view"], c["region"]))
    return {"candidates": candidates, "subjects": n_subjects,
            "pictures": n_pictures, "skipped": skipped}


def candidate_words(candidate: dict) -> str:
    """One candidate as one plain-words line, for the CLI's print."""
    where = f", {candidate['position']}" if candidate["position"] else ""
    return (f"{candidate['subject']} · {candidate['sheet']} · {candidate['file']} · "
            f"{candidate['view']} view · {candidate['region']}{where} — {candidate['variance']}")
