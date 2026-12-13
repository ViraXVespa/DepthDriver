"""Face hold: whether a pose key set's faces are one face, drawn fresh.

A character's pose keys are generated one at a time, and until now
nothing in the chain asked whether the keys still carry *one face* —
the Video B production held its character's identity by copying the
master key's face pixels verbatim into every pose, so the finished
film evidenced nothing about generation holding a face while looking
exactly like the proof that it does (issue #1106, workaround audit
A3). This module is the missing measurement, in the key registration
tradition: pure image work, no model, no GPU, results in the Verify
shape with the numbers published.

* **The face read** — a key's face zone is read from its head band:
  the head's own rows, found from the silhouette's width profile
  (the first wide mass from the top, down to the neck pinch — a pose
  can move the shoulder read, and a raised prop is not a head), the
  face's own rows inside them, below the hair mass. Inside the
  zone the read publishes three things: a *feature layout* — the
  clusters of pixels that stand off the face's ground colour (eyes,
  mouth, hairline, markings), each as a centroid in shares of the
  zone and a share of its area; a *palette signature* — the zone's
  quantised colour histogram; and a *thumbnail* — the zone normalised
  to a fixed grid, the pixel-level comparison.
* **The check** — `check_faces` gates a set against its master (the
  first key unless `master` says otherwise) on *both* ways a face
  hold can be false. A face that **drifted** fails: its features
  moved past the layout band, its palette shifted past the palette
  band, or its thumbnail is unlike the master's past the likeness
  band — each problem in plain words with the key's numbers in it.
  And a face that was **copied** fails as its own kind of problem: a
  key whose face zone is the master's pixel for pixel (the identity
  threshold is strict — at least 99.9% of pixels within a hair of
  equal and a near-zero mean difference) was not drawn, so it
  certifies nothing about the generation holding anything. The
  gate searches the key for the master's face — at the master's
  coordinates, at the key's own re-read face box, and around that
  box — because a paste sits where the pose needed a face, not
  where the master's had been, and a gate that only looks at the
  master's coordinates reads the wrong place and calls the paste
  drawn (issue #1704); the comparison records where the best
  match was found (`copy_box`). A real
  hold sits between the two failures: alike enough to be the same
  face, different enough to be a fresh drawing of it.
* **The crop** — `face_crop` cuts one picture's face zone out, the
  derivation the pose-variant generation path uses for a subject's
  face reference when the subject's pool holds no face close of its
  own.
* **The basis** — every read publishes the silhouette basis it
  stands on (`guidecheck.silhouette`: `alpha`, `plate` or
  `plate-ring`, the reference colour, the silhouette's share of
  the frame), and the check records the master's basis and each
  key's, flagging any comparison that crosses bases. A basis is
  part of the verdict, never a silent property of the file: the
  read this module replaced rested an opaque plate's whole
  silhouette on one corner pixel, so the same character read 11
  features on the master plate and 1 on a key whose corner pixel
  sat atypically far from its own near-flat background — the
  collapse looked like a property of the drawing (issue #1141).

The check reads front-ish faces in pixel-drawn keys; a turned head
has no layout to read and is named unreadable, not judged — the
`notProven` on every result says what else it does not settle.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import FACEREG_NOT_PROVEN, not_proven

from . import keyreg
from ._mask import components, flood_border
from .guidecheck import _mask, silhouette

# The face's own rows inside the head band: from this share of the
# head's height (below the hair mass's crown) to the band's bottom,
# where the chin sits.
FACE_TOP_SHARE = 0.35
# A pixel is a feature pixel when its colour stands off the face's
# ground colour by more than this (summed channel distance): eyes,
# mouth and hairline against skin sit far past it; shading steps of
# the same hue sit under it.
FEATURE_MIN_DIST = 110
# A feature cluster smaller than this share of the face zone is
# texture, not a feature.
FEATURE_MIN_SHARE = 0.0015
# At most this many feature clusters are published, largest first —
# a face's layout is a handful of marks, not a point cloud.
FEATURE_MAX = 12
# The thumbnail the pixel comparison reads: the face zone resampled
# to this grid, greyscale, 0..1.
THUMB_SIDE = 24
# The gates. Calibrated against the check's own planted fixtures
# (tests/unit/test_facereg.py): a fresh drawing of the same face at
# sprite scale jitters its features by ~0.01 of the zone and its
# thumbnail by ~0.02; the planted wide-eyes defect moves its features
# by ~0.18, the planted swap shifts its palette by ~0.70.
FEATURE_MAX_MOVE = 0.10      # a matched feature's centroid, shares of the zone
PALETTE_MAX_DIST = 0.35      # histogram distance, 0 (same) .. 1 (nothing shared)
THUMB_MAX_DIFF = 0.22        # mean absolute thumbnail difference, 0..1
FACE_BOX_MAX_SHIFT = 0.25    # the face box's height share, relative to the master's
# The copy threshold: a face zone at least this identical to the
# master's, with a mean difference under COPY_MAX_MEAN, was pasted,
# not drawn. Strict on purpose — a fresh drawing that happens to land
# pixel-for-pixel on its master at sprite scale is not a coincidence
# this gate will certify as one.
COPY_MIN_IDENTICAL = 0.999
COPY_MAX_MEAN = 0.01
# The copy gate's search radius, in px around the key's own face
# box: the box is read from the head mass, not from a paste's edges,
# so it can sit a few px off the place a pasted face truly sits.
COPY_SEARCH = 4


def _head_rows(mask: np.ndarray, row: dict) -> tuple[int, int]:
    """The head's rows (first, last): the widest row of the figure's
    top stretch is the head's peak (a hat brim counts — it frames the
    same face), the narrowest row under it is the neck pinch, and the
    head runs from where its width first reaches half the peak's down
    to that pinch. Read from the width profile rather than taken
    from the crown-to-shoulder landmarks, because a pose moves the
    shoulder read — an arm raised beside the head widens the torso
    profile and drags the shoulder line with it — while the head's
    own mass stays put. A figure with no pinch to read (a blob, a
    merged torso) falls back to the landmark band, crown to
    shoulder, and the read says so by its numbers either way."""
    crown, sole = row["crown"], row["sole"]
    height = sole - crown + 1
    raw = mask[crown:sole + 1].sum(axis=1).astype(np.float64)
    counts = keyreg._smooth(raw, max(1, round(0.01 * height)))
    limit = max(4, int(0.35 * height))
    seg = counts[:limit]
    floor = 0.2 * float(seg.max())
    peak = None
    for y in range(limit):
        if seg[y] < floor:
            continue
        left = seg[y - 1] if y > 0 else 0.0
        right = seg[y + 1] if y + 1 < limit else 0.0
        if seg[y] >= left and seg[y] >= right:
            peak = y
            break
    if peak is not None:
        peak_w = float(seg[peak])
        stop = next((y for y in range(peak + 1, limit) if seg[y] > peak_w), limit)
        neck = peak + int(np.argmin(seg[peak:stop])) if stop > peak + 1 else peak
        if neck > peak and seg[neck] < 0.85 * peak_w:
            start = peak
            while start > 0 and counts[start - 1] >= 0.5 * peak_w:
                start -= 1
            if neck - start >= 4:
                return (crown + start, crown + neck)
    return (crown, row["shoulder"])


def _zone(rgba: Image.Image, row: dict) -> tuple[int, int, int, int] | None:
    """The face zone's box (x0, y0, x1, y1, x1/y1 exclusive): the
    face's rows of the figure's head band, and inside them the head's
    own connected mass — a limb raised beside the head is a separate
    mass in those rows and stays out of the zone. None when the
    figure holds no head to read."""
    mask = _mask(rgba)
    if not mask.any():
        return None
    head_top, head_bottom = _head_rows(mask, row)
    head_h = head_bottom - head_top + 1
    if head_h < 4:
        return None
    y0 = head_top + round(FACE_TOP_SHARE * head_h)
    y1 = head_bottom + 1
    zone = mask[y0:y1]
    if not zone.any():
        return None
    n, labels, areas, _border = components(zone)
    if n == 0:
        return None
    biggest = max(range(1, n + 1), key=lambda label: areas[label])
    ys, xs = np.nonzero(labels == biggest)
    return (int(xs.min()), y0 + int(ys.min()), int(xs.max()) + 1, y0 + int(ys.max()) + 1)


def face_box(im: Image.Image) -> tuple[int, int, int, int] | None:
    """One picture's face zone box, or None when the picture holds no
    figure (or no head band) to read a face from."""
    rgba = im.convert("RGBA")
    row = keyreg.landmarks(rgba)
    if row is None:
        return None
    return _zone(rgba, row)


def face_crop(im: Image.Image) -> Image.Image | None:
    """One picture's face zone, cut out — the face reference the
    pose-variant path derives from a subject's identity front or
    master key. None when there is no face to cut."""
    rgba = im.convert("RGBA")
    box = face_box(rgba)
    if box is None:
        return None
    return rgba.crop(box)


def _thumb_array(zone: Image.Image) -> np.ndarray:
    """A face zone normalised to the comparison grid: greyscale,
    THUMB_SIDE², 0..1."""
    return (np.asarray(zone.convert("L").resize((THUMB_SIDE, THUMB_SIDE),
                                                Image.BOX)).astype(np.float64) / 255.0)


def _palette(zone_rgb: np.ndarray, zone_mask: np.ndarray) -> dict:
    """The face zone's quantised colour histogram over its silhouette
    pixels: {\"r,g,b\" (32-step bins): share}, full distribution, so
    two reads compare by histogram distance."""
    px = zone_rgb[zone_mask]
    if not len(px):
        return {}
    q = (px // 32) * 32
    colours, counts = np.unique(q, axis=0, return_counts=True)
    return {f"{int(r)},{int(g)},{int(b)}": round(float(c) / len(px), 4)
            for (r, g, b), c in zip(colours, counts)}


def _features(zone_rgb: np.ndarray, zone_mask: np.ndarray) -> list[dict]:
    """The face's feature layout: clusters of pixels standing off the
    zone's ground colour (its modal colour), largest first, each a
    centroid in shares of the zone plus its share of the zone's area."""
    px = zone_rgb[zone_mask]
    if not len(px):
        return []
    q = (px // 16) * 16
    colours, counts = np.unique(q, axis=0, return_counts=True)
    ground = colours[int(np.argmax(counts))].astype(int)
    dist = np.abs(zone_rgb.astype(int) - ground).sum(axis=2)
    feat = zone_mask & (dist > FEATURE_MIN_DIST)
    if not feat.any():
        return []
    n, labels, areas, _border = components(feat)
    h, w = feat.shape
    zone_area = float(zone_mask.sum())
    out = []
    for label in range(1, n + 1):
        area = float(areas[label])
        if area / zone_area < FEATURE_MIN_SHARE:
            continue
        ys, xs = np.nonzero(labels == label)
        out.append({"cx": round(float(xs.mean()) / w, 4),
                    "cy": round(float(ys.mean()) / h, 4),
                    "share": round(area / zone_area, 4)})
    out.sort(key=lambda f: -f["share"])
    return out[:FEATURE_MAX]


def face_read(im: Image.Image) -> dict | None:
    """One key's face, read: the zone box and its shares of the
    figure, the feature layout, the palette signature, the
    normalised thumbnail (a THUMB_SIDE² list of 0..1 greys), and
    the `basis` the read stands on — the silhouette's kind
    (`alpha`, `plate` or `plate-ring`), the background colour it
    was referenced to, and the silhouette's share of the frame.
    None when the picture holds no figure to read a face from."""
    rgba = im.convert("RGBA")
    row = keyreg.landmarks(rgba)
    if row is None:
        return None
    box = _zone(rgba, row)
    if box is None:
        return None
    _silhouette, basis = silhouette(rgba)
    x0, y0, x1, y1 = box
    zone = rgba.crop(box)
    zone_rgb = np.asarray(zone.convert("RGB")).astype(int)
    # The zone's own pixels: the full picture's silhouette, cropped —
    # with its holes filled, because a dark feature on a dark ground
    # (an eye the silhouette read as background) is still face.
    zone_mask = _mask(rgba)[y0:y1, x0:x1]
    zone_mask = zone_mask | (~zone_mask & ~flood_border(~zone_mask))
    grey = _thumb_array(zone)
    height = row["height_px"]
    return {"box": [x0, y0, x1, y1],
            "basis": basis,
            "box_w_share": round((x1 - x0) / height, 4),
            "box_h_share": round((y1 - y0) / height, 4),
            "features": _features(zone_rgb, zone_mask),
            "palette": _palette(zone_rgb, zone_mask),
            "thumb": [round(float(v), 4) for v in grey.ravel()]}


def measure(frames) -> list[dict]:
    """The per-key face table: one row per key, in order. A key with
    no figure (or no face zone) gets an `empty` row instead of a read."""
    out = []
    for i, im in enumerate(keyreg._frames(frames)):
        read = face_read(im)
        out.append({"index": i, "empty": True} if read is None else {"index": i, **read})
    return out


# ---------------------------------------------------------------- the check

def _palette_dist(a: dict, b: dict) -> float:
    keys = set(a) | set(b)
    return round(0.5 * sum(abs(a.get(k, 0.0) - b.get(k, 0.0)) for k in keys), 4)


def _thumb_stats(a: list[float], b: list[float]) -> tuple[float, float]:
    """(mean absolute difference, share of pixels within a hair of
    equal) between two thumbnails."""
    x = np.asarray(a)
    y = np.asarray(b)
    d = np.abs(x - y)
    return round(float(d.mean()), 4), round(float((d <= 2 / 255).mean()), 4)


def _copy_search(im: Image.Image, mthumb: np.ndarray, mbox, kbox):
    """Search one key for the master's face, and return the best
    placement's ((mean difference, identical share), box). The
    placements are the master's box size cropped at the master's
    own coordinates, at the key's re-read face box, and at every
    step of `COPY_SEARCH` px around that box. A paste certifies
    nothing wherever it sits in the key (issue #1704): the
    production compensation put the master's face where the pose's
    face was, not where the master's had been, and a gate that only
    crops at the master's coordinates reads the wrong place and
    calls the paste drawn. The key's own box can also sit a few px
    off the paste's true place — it is read from the head mass, not
    from the paste — so the placements around it are searched too.
    The best placement is the one whose thumbnail is most identical
    to the master's, ties broken by the smaller mean difference."""
    w, h = mbox[2] - mbox[0], mbox[3] - mbox[1]
    frame_w, frame_h = im.size
    origins = {(mbox[0], mbox[1]), (kbox[0], kbox[1])}
    for dy in range(-COPY_SEARCH, COPY_SEARCH + 1):
        for dx in range(-COPY_SEARCH, COPY_SEARCH + 1):
            origins.add((kbox[0] + dx, kbox[1] + dy))
    rgba = im.convert("RGBA")
    best = None
    for x, y in sorted(origins):
        if x < 0 or y < 0 or x + w > frame_w or y + h > frame_h:
            continue
        thumb = _thumb_array(rgba.crop((x, y, x + w, y + h)))
        d = np.abs(thumb - mthumb)
        stats = (round(float(d.mean()), 4),
                 round(float((d <= 2 / 255).mean()), 4))
        rank = (stats[1], -stats[0])
        if best is None or rank > best[0]:
            best = (rank, stats, (x, y, x + w, y + h))
    if best is None:
        # No placement fits inside the frame (a face box larger
        # than the picture itself): the master's own coordinates,
        # cropped with padding, as the gate read them before the
        # search.
        thumb = _thumb_array(rgba.crop(mbox))
        d = np.abs(thumb - mthumb)
        return (round(float(d.mean()), 4),
                round(float((d <= 2 / 255).mean()), 4)), tuple(mbox)
    return best[1], best[2]


def _compare(read: dict, master: dict, copy_stats: tuple[float, float],
             copy_box=None) -> dict:
    """One key's face against the master's: the numbers the gate
    reads, published whether or not they pass. `copy_stats` is the
    (mean difference, identical share) of the best placement the
    copy search found for the master's face in this key, and
    `copy_box` is where that placement sits — a paste lives
    wherever it was put, while the key's own re-read box can sit a
    row off and blur the identity the copy gate exists to catch."""
    feats, mfeats = read["features"], master["features"]
    ordered = sorted(feats, key=lambda f: (round(f["cy"], 1), f["cx"]))
    mordered = sorted(mfeats, key=lambda f: (round(f["cy"], 1), f["cx"]))
    moves = []
    for f, mf in zip(ordered, mordered):
        moves.append(round(float(np.hypot(f["cx"] - mf["cx"], f["cy"] - mf["cy"])), 4))
    mean, identical = _thumb_stats(read["thumb"], master["thumb"])
    cmean, cidentical = copy_stats
    return {"feature_count": len(feats), "master_feature_count": len(mfeats),
            "feature_moves": moves,
            "max_feature_move": max(moves) if moves else 0.0,
            "palette_dist": _palette_dist(read["palette"], master["palette"]),
            "thumb_mean_diff": mean, "thumb_identical_share": identical,
            "copy_mean_diff": cmean, "copy_identical_share": cidentical,
            "copy_box": list(copy_box) if copy_box is not None else None,
            "copied": bool(cidentical >= COPY_MIN_IDENTICAL and cmean <= COPY_MAX_MEAN),
            "box_h_shift": round(abs(read["box_h_share"] - master["box_h_share"])
                                 / master["box_h_share"], 4) if master["box_h_share"] else 0.0}


def compare_read(read: dict, master: dict) -> tuple[dict, list[str]]:
    """One face read against the master's read, as (measures,
    departures): the drift reading of the check below — the same
    numbers and bands, without the copy gate (a copy of the master
    is not a departure from it) and without the key-set framing.
    For callers holding two reads already (the ref-pool drift check,
    issue #1017), not a second gate."""
    feats, mfeats = read["features"], master["features"]
    ordered = sorted(feats, key=lambda f: (round(f["cy"], 1), f["cx"]))
    mordered = sorted(mfeats, key=lambda f: (round(f["cy"], 1), f["cx"]))
    moves = [round(float(np.hypot(f["cx"] - mf["cx"], f["cy"] - mf["cy"])), 4)
             for f, mf in zip(ordered, mordered)]
    mean, _identical = _thumb_stats(read["thumb"], master["thumb"])
    shift = (round(abs(read["box_h_share"] - master["box_h_share"])
                   / master["box_h_share"], 4)
             if master["box_h_share"] else 0.0)
    measures = {"feature_count": len(feats),
                "master_feature_count": len(mfeats),
                "feature_moves": moves,
                "max_feature_move": max(moves) if moves else 0.0,
                "palette_dist": _palette_dist(read["palette"],
                                              master["palette"]),
                "thumb_mean_diff": mean, "box_h_shift": shift}
    out = []
    if len(feats) != len(mfeats):
        out.append(f"the face has {len(feats)} features where the "
                   f"master's has {len(mfeats)} — its layout has "
                   f"changed, not just moved")
    elif measures["max_feature_move"] > FEATURE_MAX_MOVE:
        out.append(f"a face feature sits "
                   f"{measures['max_feature_move']:.2f} of the face "
                   f"from the master's matching feature (the band is "
                   f"{FEATURE_MAX_MOVE:.2f})")
    if measures["palette_dist"] > PALETTE_MAX_DIST:
        out.append(f"the face colours have shifted: a palette "
                   f"distance of {measures['palette_dist']:.2f} "
                   f"against a band of {PALETTE_MAX_DIST:.2f}")
    if measures["thumb_mean_diff"] > THUMB_MAX_DIFF:
        out.append(f"the face is unlike the master's at the pixel "
                   f"level: a mean thumbnail difference of "
                   f"{measures['thumb_mean_diff']:.2f} against a band "
                   f"of {THUMB_MAX_DIFF:.2f}")
    if shift > FACE_BOX_MAX_SHIFT:
        out.append(f"the face is drawn at a different size: its box "
                   f"stands {read['box_h_share']:.2f} of the figure's "
                   f"height against the master's "
                   f"{master['box_h_share']:.2f} (a shift of "
                   f"{shift:.0%}; the band is {FACE_BOX_MAX_SHIFT:.0%})")
    return measures, out


def check_faces(frames, *, master=None, max_move: float | None = None,
                max_palette: float | None = None, max_thumb: float | None = None) -> dict:
    """The face-hold check over a set of key pictures: every key's
    face read and compared with the master's (the first key unless
    `master` says otherwise — an index or a picture). Two gates, both
    decisive:

    * **Drift** — a key whose features moved past the layout band,
      whose palette shifted past the palette band, whose thumbnail is
      unlike the master's past the likeness band, or whose face box
      changed size past its band, is not the master's face any more.
    * **Copy** — a key whose face is the master's pixel for pixel
      was pasted, not drawn: it is named as copied, because a copied
      face certifies nothing about the generation holding a face.

    Every read names its silhouette basis in the measurements; a
    key read on a different basis than the master's is marked
    `cross_basis` in its comparison, and the verdict's `note`
    names the crossing — flagged, never silent, and not a failure
    on its own: both bases are valid reads of the same face.

    Returns the per-check Verify piece {ok, measurements, problems,
    note}; a problem names its key and its numbers."""
    ims = keyreg._frames(frames)
    if isinstance(master, Image.Image):
        mread = face_read(master)
        if mread is None:
            raise ValueError("the master picture shows no face to hold against")
        midx = None
    else:
        midx = 0 if master is None else int(master)
        mread = face_read(ims[midx])
        if mread is None:
            raise ValueError(f"key {midx + 1} shows no face — it cannot be the master")
    band = {"move": FEATURE_MAX_MOVE if max_move is None else float(max_move),
            "palette": PALETTE_MAX_DIST if max_palette is None else float(max_palette),
            "thumb": THUMB_MAX_DIFF if max_thumb is None else float(max_thumb)}
    reads = measure(ims)
    master_basis = mread["basis"]
    mbox = tuple(mread["box"])
    mthumb = _thumb_array(ims[midx].convert("RGBA").crop(mbox)) if midx is not None \
        else _thumb_array(master.convert("RGBA").crop(mbox))
    problems: list[str] = []
    comparisons: list[dict] = []
    crossed: list[str] = []
    for read in reads:
        i = read["index"]
        if read.get("empty"):
            problems.append(f"key {i + 1} shows no face to measure — a pose key in this "
                            f"set must show the face it is meant to hold")
            comparisons.append({"index": i, "empty": True})
            continue
        if i == midx:
            comparisons.append({"index": i, "master": True})
            continue
        copy_stats, copy_box = _copy_search(ims[i], mthumb, mbox,
                                            tuple(read["box"]))
        cmp = _compare(read, mread, copy_stats, copy_box)
        cross_basis = read["basis"]["kind"] != master_basis["kind"]
        comparisons.append({"index": i, "basis": read["basis"]["kind"],
                            "cross_basis": cross_basis, **cmp})
        if cross_basis:
            crossed.append(f"key {i + 1} (a {read['basis']['kind']} silhouette)")
        if cmp["copied"]:
            problems.append(
                f"key {i + 1}'s face is the master's face copied pixel for pixel "
                f"({cmp['copy_identical_share']:.1%} of its pixels identical, a mean "
                f"difference of {cmp['copy_mean_diff']:.3f}) — a pasted face is not a "
                f"drawn one, and it certifies nothing about the generation holding "
                f"the face; the pose must be generated with the face drawn fresh")
            continue
        if cmp["feature_count"] != cmp["master_feature_count"]:
            problems.append(
                f"key {i + 1}'s face has {cmp['feature_count']} features where the "
                f"master's has {cmp['master_feature_count']} — the face's layout has "
                f"changed, not just moved")
        elif cmp["max_feature_move"] > band["move"]:
            worst = cmp["feature_moves"].index(cmp["max_feature_move"])
            problems.append(
                f"key {i + 1}'s face has drifted from the master's: a feature sits "
                f"{cmp['max_feature_move']:.2f} of the face away from where the "
                f"master's matching feature sits (feature {worst + 1} of "
                f"{cmp['feature_count']}; the band is {band['move']:.2f}) — in motion "
                f"the face changes shape between these keys")
        if cmp["palette_dist"] > band["palette"]:
            problems.append(
                f"key {i + 1}'s face colours have shifted from the master's: a "
                f"palette distance of {cmp['palette_dist']:.2f} against a band of "
                f"{band['palette']:.2f} — the face is painted in different colours")
        if cmp["thumb_mean_diff"] > band["thumb"]:
            problems.append(
                f"key {i + 1}'s face is unlike the master's at the pixel level: a "
                f"mean thumbnail difference of {cmp['thumb_mean_diff']:.2f} against "
                f"a band of {band['thumb']:.2f}")
        if cmp["box_h_shift"] > FACE_BOX_MAX_SHIFT:
            problems.append(
                f"key {i + 1}'s face is drawn at a different size: its face box "
                f"stands {read['box_h_share']:.2f} of the figure's height against "
                f"the master's {mread['box_h_share']:.2f} (a shift of "
                f"{cmp['box_h_shift']:.0%}; the band is {FACE_BOX_MAX_SHIFT:.0%})")
    note = None
    if crossed:
        note = ("This verdict crosses silhouette bases: "
                + ", ".join(crossed)
                + f" against the master's {master_basis['kind']} silhouette. "
                "Each read's basis is named in its measurements; a comparison "
                "across bases is flagged here rather than passed over silently.")
    return {"ok": not problems,
            "measurements": {"keys": reads, "comparisons": comparisons,
                             "band": band, "master_index": midx,
                             "master_basis": master_basis,
                             "master": {k: v for k, v in mread.items() if k != "thumb"}},
            "problems": problems,
            "note": note}


def faces_report(frames, *, master=None, max_move: float | None = None,
                 max_palette: float | None = None, max_thumb: float | None = None) -> dict:
    """The face-hold check as a standalone Verify result:
    {ok, fail, checked, message, keys, comparisons, notProven}."""
    check = check_faces(frames, master=master, max_move=max_move,
                        max_palette=max_palette, max_thumb=max_thumb)
    m = check["measurements"]
    n = len(m["keys"])
    if check["ok"]:
        message = (f"The {n} key(s) hold one face, drawn fresh in each: every key's "
                   f"features sit within {m['band']['move']:.2f} of the face of the "
                   f"master's matching features, no palette shifted past "
                   f"{m['band']['palette']:.2f}, and no face is a copy of the master's.")
    else:
        message = ("The keys do not hold one drawn face: "
                   + "; ".join(check["problems"]) + ".")
    if check["note"]:
        message += " " + check["note"]
    return {"ok": check["ok"], "fail": not check["ok"],
            "checked": ["each key's face read from its head band: feature layout, "
                        "palette signature, normalised thumbnail",
                        "feature layout, palette and likeness of every key's face "
                        "against the master's, each gated on its band",
                        "pixel identity of every key's face against the master's — "
                        "a copied face fails as a copy, not as a hold",
                        "the silhouette basis of the master's read and of every "
                        "key's — a comparison across bases is flagged in the "
                        "verdict, never silent"],
            "message": message, "keys": m["keys"], "comparisons": m["comparisons"],
            "band": m["band"], "master_index": m["master_index"],
            "master_basis": m["master_basis"], "note": check["note"],
            "notProven": not_proven(FACEREG_NOT_PROVEN)}
