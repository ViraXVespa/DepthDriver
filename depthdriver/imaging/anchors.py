"""Sprite anchors: the named points a generated sprite carries for
staging, read from the picture itself.

Staging needs the same handful of points from every sprite — where
the figure's head tops out, where its feet land, where the hand
grips, where the held prop makes contact — and nothing in the
generation chain used to publish them. Production measured them by
hand, per sprite, and buried the constants in its builders (issue
#1114: PLACE tables, a strike contact point, a fist point re-measured
for one beat from a grip-skin centroid, sole lines, seat geometry —
every one an unverifiable number in a script). This module is the
missing read, in the guide checker's tradition: pure image work, no
model, no GPU, the points published as data with their basis.

* **The line anchors are keyreg's read, reused** — crown, shoulder,
  hip and sole come from `keyreg.landmarks` on the same silhouette,
  never re-derived here, so an anchor can never disagree with the
  proportion gate about where a figure's lines sit. Each line anchor
  is published as a point: the landmark's row, and the silhouette's
  centre across that row (the sole's centre is keyreg's own
  `sole_cx`). When the feature-aware reader (#1105) improves the
  shoulder and hip reads, these anchors inherit the improvement with
  no shape change — they are defined against keyreg's landmark
  table, not against a second derivation.
* **Grip and contact are colour reads, and the caller names the
  colours** — in the marker gate's colour idiom (a class name, a
  list of class names, or an HSV window). The colour masses are
  read on the silhouette itself — the same figure the line anchors
  and the span stand on, as the marker and colour gates read
  theirs — so a background mass wearing the hand or prop colour
  (a tan or silver plate behind the figure) is never measured as
  a figure point. The torso's span is the silhouette's width at
  the hip line. The **grip** is the centroid of the hand colour's
  largest connected mass on the silhouette lying outside that
  span — a hand holding something out from the body, not the face
  (the face's skin sits inside the span) and not a wash: a mass
  under the floor is a speck, not a hand. The **contact** is the
  centroid of the prop colour's largest mass on the silhouette
  outside the span on the grip's side of the body — the far end
  of what the hand holds, not the handle segments beside the
  hand and not the prop-coloured shading inside the body's
  outline. With no grip to take a side
  from, the largest outside-span mass on either side is the read.
* **Absent is a stated answer, never an invention** — an anchor the
  picture cannot support is reported as `{"absent": reason}` in
  plain words: no hand colour named, no mass of it outside the
  torso's span, no silhouette at all. A staging script reading the
  record can tell a measured point from a missing one without
  guessing, which is the whole difference from a hand-typed
  constant that might be either.
* **The anchors land in the picture registry** — `picture_entry`
  and `with_anchors` build and extend the entries of the subject's
  picture registry (the record's top-level `pictures` entries: a file,
  and whatever the caller keeps beside it — its state, provenance, a
  pose, a note). The entry gains an `anchors` object; no parallel
  store is created, and the registry's own validation already
  accepts the extra key, since an entry's fields beyond its file
  are the caller's to keep.
"""
from __future__ import annotations

from collections import deque

import numpy as np
from PIL import Image

from depthdriver.core.notproven import ANCHORS_NOT_PROVEN, not_proven

from . import keyreg
from .guidecheck import _mask
from .markergate import _colour_mask, _colour_name

# A colour mass smaller than this is a speck, not a hand or a prop
# end: 8 px is under any feature a staged sprite is read for, and a
# mass that small is as likely palette noise as anatomy.
_MIN_CLUSTER_PX = 8


def _clusters(mask: np.ndarray) -> list[dict]:
    """The 4-connected masses of a boolean mask, largest first: each
    {px, x, y} with the mass's centroid, coordinates rounded to a
    tenth so equal reads compare equal."""
    seen = np.zeros(mask.shape, dtype=bool)
    out: list[dict] = []
    height, width = mask.shape
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        queue = deque([(int(y0), int(x0))])
        seen[y0, x0] = True
        xs: list[int] = []
        ys: list[int] = []
        while queue:
            cy, cx = queue.popleft()
            xs.append(cx)
            ys.append(cy)
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < height and 0 <= nx < width \
                        and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    queue.append((ny, nx))
        out.append({"px": len(xs), "x": round(float(np.mean(xs)), 1),
                    "y": round(float(np.mean(ys)), 1)})
    out.sort(key=lambda c: -c["px"])
    return out


def _line_x(mask: np.ndarray, row: int) -> float:
    """The silhouette's centre across a landmark row: the mean of
    the silhouette's pixel centres over the row and its neighbours,
    so a one-row notch cannot drag the point off the figure."""
    lo = max(0, row - 2)
    hi = min(mask.shape[0], row + 3)
    xs = np.nonzero(mask[lo:hi])[1]
    return round(float(xs.mean()), 1) if len(xs) else 0.0


def _hsv(rgba: Image.Image) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    hsv = np.asarray(rgba.convert("RGB").convert("HSV")).astype(np.float32)
    return hsv[:, :, 0] * (360.0 / 255.0), hsv[:, :, 1] / 255.0, hsv[:, :, 2] / 255.0


def _absent(reason: str) -> dict:
    return {"absent": reason}


def sprite_anchors(im: Image.Image, *, skin=None, prop=None) -> dict:
    """One sprite's anchors: {size, landmarks, anchors}. The line
    anchors (crown, shoulder, hip, sole) are points on keyreg's
    landmark rows; `grip` and `contact` are read from the `skin` and
    `prop` colour specs (the marker gate's colour idiom: a class
    name, a list of names, or an HSV window dict) and are absent —
    with the reason in plain words — when the picture or the call
    cannot support them."""
    rgba = im.convert("RGBA")
    row = keyreg.landmarks(rgba)
    if row is None:
        reason = "the picture holds no silhouette to read anchors from"
        return {"size": list(rgba.size), "landmarks": None,
                "anchors": {name: _absent(reason) for name in
                            ("crown", "shoulder", "hip", "sole", "grip", "contact")}}
    mask = _mask(rgba)
    anchors: dict = {}
    for name in ("crown", "shoulder", "hip"):
        anchors[name] = {"x": _line_x(mask, row[name]), "y": row[name],
                         "basis": "the key-registration landmark read of this silhouette"}
    anchors["sole"] = {"x": row["sole_cx"], "y": row["sole"],
                       "basis": "the key-registration landmark read of this silhouette"}
    # The torso's span: the silhouette's width at the hip line. What
    # a hand or a held prop does, it does outside this span; the
    # face's skin and the body's own shading sit inside it.
    hip_xs = np.flatnonzero(mask[row["hip"]])
    span = (int(hip_xs.min()), int(hip_xs.max())) if len(hip_xs) else None
    h, s, v = _hsv(rgba)

    grip = None
    if skin is None:
        anchors["grip"] = _absent("no hand colour was named — a grip point is read "
                                  "from the figure's hand colour, and none was given")
    elif span is None:
        anchors["grip"] = _absent("the silhouette has no width at its hip line "
                                  "to measure a hand against")
    else:
        colour = _colour_mask(skin, h, s, v) & mask
        outside = np.zeros(colour.shape, dtype=bool)
        outside[:, :span[0]] = colour[:, :span[0]]
        outside[:, span[1] + 1:] = colour[:, span[1] + 1:]
        masses = [c for c in _clusters(outside) if c["px"] >= _MIN_CLUSTER_PX]
        if masses:
            grip = masses[0]
            anchors["grip"] = {"x": grip["x"], "y": grip["y"],
                                "basis": f"the largest mass of the hand colour "
                                         f"({_colour_name(skin)}) outside the torso's "
                                         f"span: {grip['px']} px"}
        else:
            anchors["grip"] = _absent(f"no mass of the hand colour "
                                      f"({_colour_name(skin)}) of {_MIN_CLUSTER_PX} px "
                                      f"or more lies outside the torso's span — the "
                                      f"hands read as inside the body's outline in "
                                      f"this picture")
    if prop is None:
        anchors["contact"] = _absent("no prop colour was named — a contact point is "
                                      "read from the held prop's colour, and none "
                                      "was given")
    elif span is None:
        anchors["contact"] = _absent("the silhouette has no width at its hip line "
                                     "to measure a prop against")
    else:
        colour = _colour_mask(prop, h, s, v) & mask
        outside = np.zeros(colour.shape, dtype=bool)
        if grip is not None and grip["x"] > span[1]:
            outside[:, span[1] + 1:] = colour[:, span[1] + 1:]
            side = "on the grip's side of the body"
        elif grip is not None and grip["x"] < span[0]:
            outside[:, :span[0]] = colour[:, :span[0]]
            side = "on the grip's side of the body"
        else:
            outside[:, :span[0]] = colour[:, :span[0]]
            outside[:, span[1] + 1:] = colour[:, span[1] + 1:]
            side = "outside the torso's span"
        masses = [c for c in _clusters(outside) if c["px"] >= _MIN_CLUSTER_PX]
        if masses:
            top = masses[0]
            anchors["contact"] = {"x": top["x"], "y": top["y"],
                                  "basis": f"the largest mass of the prop colour "
                                           f"({_colour_name(prop)}) {side}: "
                                           f"{top['px']} px"}
        else:
            anchors["contact"] = _absent(f"no mass of the prop colour "
                                         f"({_colour_name(prop)}) of "
                                         f"{_MIN_CLUSTER_PX} px or more lies {side} — "
                                         f"nothing the figure holds reads there in "
                                         f"this picture")
    return {"size": list(rgba.size), "landmarks": row, "anchors": anchors}


def anchors_report(frames, *, skin=None, prop=None) -> dict:
    """The anchor read over a set of sprite pictures, as a standalone
    Verify result: {ok, fail, checked, message, keys, notProven}.
    `ok` means every picture's line anchors were read from its
    silhouette; grip and contact are reported per key, present or
    absent with their reason — they are data, not a gate."""
    reads = [sprite_anchors(im, skin=skin, prop=prop) for im in frames]
    keys = [{"index": i, **read} for i, read in enumerate(reads)]
    missing = [k["index"] + 1 for k in keys if k["landmarks"] is None]
    grips = sum(1 for k in keys if "absent" not in k["anchors"]["grip"])
    contacts = sum(1 for k in keys if "absent" not in k["anchors"]["contact"])
    if missing:
        message = (f"No anchors could be read for key(s) "
                   f"{', '.join(str(i) for i in missing)}: the picture holds no "
                   f"silhouette to read anchors from.")
    else:
        message = (f"Anchors read for {len(keys)} sprite(s): every key's crown, "
                   f"shoulder, hip and sole lines from its key-registration "
                   f"landmarks; a grip point on {grips} and a contact point on "
                   f"{contacts} (each absent anchor names its reason in its entry).")
    return {"ok": not missing, "fail": bool(missing),
            "checked": ["the crown, shoulder, hip and sole line anchors, from "
                        "each key's key-registration landmarks",
                        "the grip point: the hand colour's largest mass outside "
                        "the torso's span at the hip line",
                        "the contact point: the prop colour's largest mass "
                        "outside the torso's span, on the grip's side"],
            "message": message, "keys": keys,
            "notProven": not_proven(ANCHORS_NOT_PROVEN)}


def picture_entry(file: str, im: Image.Image, *, skin=None, prop=None, **keep) -> dict:
    """A picture-registry entry for one sprite, carrying its anchors:
    {file, **keep, anchors} — the registry row's own shape (its file,
    then whatever the caller keeps beside it: its state, provenance, a
    pose, a note), with the anchor read added under `anchors`."""
    entry = {"file": file, **keep}
    entry["anchors"] = sprite_anchors(im, skin=skin, prop=prop)["anchors"]
    return entry


def with_anchors(entry: dict, im: Image.Image, *, skin=None, prop=None) -> dict:
    """An existing picture-registry entry with its anchors read and
    set: every field the entry already carries is preserved, and its
    `anchors` object is replaced by this picture's read."""
    out = dict(entry)
    out["anchors"] = sprite_anchors(im, skin=skin, prop=prop)["anchors"]
    return out
