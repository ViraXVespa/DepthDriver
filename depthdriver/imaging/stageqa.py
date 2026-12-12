"""Staged-frame measures: staging claims about a composited frame.

The animation QA (`imaging/animqa`) reads a sprite SET — whether its
frames agree with each other. It says nothing about a finished composite:
whether the staged figures stand on one floor line, whether a figure
holds its station and its share of the frame, or whether an object the
staging sends travelling actually traced the path the staging claims.
Those claims stood, in production, on hand measures over composited
frames; this module is those measures, ported in the animation checker's
tradition: pure image work, no model, no GPU, and a result in the Verify
shape ({ok, fail, checked, message, ...}) whose `notProven` says what a
pass did not establish.

The reads, over an ordered set of same-size composited frames:

* **Staging** — per frame, from the silhouette's alpha geometry: the
  sole line (the silhouette's lowest row), the feet centroid (the mean x
  of the silhouette's lowest band — the figure's bottom 8% of its own
  height, the share form of the production read, which took the band
  over the sprite's rows), the crown, the figure's height in px and as a
  share of the frame's height. The gate is the floor line: the frames'
  soles must agree with each other (or with a declared floor) — figures
  staged on one floor whose soles wander are floating or sunk, whatever
  each frame looks like alone. A declared station (feet-centroid x) and
  a declared height share gate the same way; undeclared, they are
  measured and reported, not gated.
* **Path** — a designated object tracked by its colour class (the
  production read: pixels near an ingot gold, |R-240| under 40, |G-150|
  under 60, B under 90, more than 30 of them in a frame): the centroid
  per sampled frame, the path's extents (x/y ranges, rx, ry) and the
  ry/rx ratio — the shape claim in one number, a tight oblong reading
  well under a circle's 1.0. Dwell counts ride along: how many sampled
  frames the object spent at the path's apex (its topmost reach) and at
  its base, within a stated tolerance — the port of the production
  schedule's apex-dwell count, read off the path itself. The ratio gates
  only against a declared cap; the extents and dwells are reported
  either way.

Ported from the Video B production measures (the spine builder's leg
measures over staged frames and the finale builder's gold-centroid spin
read, 2026-12), at the direction of issue #1086. The geometry is the
production geometry; the interface is DepthDriver's.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import STAGE_QA_NOT_PROVEN, not_proven

from .animqa import _frames, _mask_of

# The feet band: the figure's lowest rows, as a share of its own height
# (the production read took the sprite's rows under 92% of its height).
FEET_BAND_SHARE = 0.08
# Soles of figures staged on one floor agree within this many px before
# the staging reads as floating or sunk.
SOLE_TOL_PX = 2.0
# A declared station or height share is a claim with its own tolerance:
# the feet centroid may sit this many px from its declared station, the
# height share this far from its declared share.
STATION_TOL_PX = 4.0
HEIGHT_SHARE_TOL = 0.02
# The tracked object's colour class, the production ingot gold: a pixel
# belongs when every channel sits within the tolerance of the target
# (the production read: |R-240| < 40, |G-150| < 60, B < 90 — the target's
# blue is 0, so its tolerance is the cap).
TRACK_TARGET = (240, 150, 0)
TRACK_TOL = (40, 60, 90)
# A frame's tracked read counts only when the colour class covers more
# than this many px — under it, the object is not measurably there.
TRACK_MIN_PX = 30
# Dwell: a sampled frame counts as spent at a path extreme when its
# centroid sits within this many px of the extreme's row.
DWELL_TOL_PX = 2.0


# ---------------------------------------------------------------- staging

def measure_frame(frame) -> dict:
    """One composited frame's staging geometry, from its silhouette:
    crown and sole rows, figure height in px and as a share of the
    frame, and the feet centroid (the mean x of the silhouette's lowest
    band). A frame with no silhouette measures as all-None — unmeasured,
    never a zero."""
    arr = _frames([frame])[0]
    mask = _mask_of(arr)
    height = arr.shape[0]
    if not mask.any():
        return {"crown_y": None, "sole_y": None, "figure_height_px": None,
                "height_share": None, "feet_centroid_x": None}
    ys, _xs = np.nonzero(mask)
    crown, sole = int(ys.min()), int(ys.max())
    fig_h = sole - crown + 1
    band_rows = max(1, round(FEET_BAND_SHARE * fig_h))
    band = mask[sole - band_rows + 1:sole + 1]
    _by, bx = np.nonzero(band)
    return {"crown_y": crown, "sole_y": sole, "figure_height_px": fig_h,
            "height_share": round(fig_h / height, 4),
            "feet_centroid_x": round(float(bx.mean()), 1) if len(bx) else None}


def check_staging(frames, *, floor_y: float | None = None,
                  sole_tol: float = SOLE_TOL_PX,
                  station_x: float | None = None,
                  station_tol: float = STATION_TOL_PX,
                  height_share: float | None = None,
                  height_tol: float = HEIGHT_SHARE_TOL) -> dict:
    """The staged frames against the floor-line claim. With no declared
    floor, the claim is the frames' own agreement: every sole within
    `sole_tol` of the set's median sole. A declared floor replaces the
    median as the line every sole is read against. Station and height
    share gate only when declared — a pose set legitimately stations its
    poses differently and grows or shrinks a figure on purpose; declared,
    those are the staging's claims and are read as such. Frames with no
    silhouette are unmeasured, named in the note, never failed."""
    arrs = _frames(frames)
    per_frame = [measure_frame(a) for a in arrs]
    soles = [m["sole_y"] for m in per_frame if m["sole_y"] is not None]
    problems: list[str] = []
    line = float(floor_y) if floor_y is not None else (
        float(np.median(soles)) if soles else None)
    if line is not None:
        for i, m in enumerate(per_frame):
            if m["sole_y"] is None:
                continue
            off = m["sole_y"] - line
            if abs(off) > sole_tol:
                problems.append(
                    f"frame {i + 1}'s soles sit at y={m['sole_y']}, "
                    f"{abs(off):.0f}px {'below' if off > 0 else 'above'} the floor "
                    f"line at y={line:.0f} — the staged figures do not share a "
                    f"floor; this one floats or is sunk")
    if station_x is not None:
        for i, m in enumerate(per_frame):
            if m["feet_centroid_x"] is None:
                continue
            off = m["feet_centroid_x"] - station_x
            if abs(off) > station_tol:
                problems.append(
                    f"frame {i + 1}'s feet centroid sits at x="
                    f"{m['feet_centroid_x']}, {abs(off):.0f}px from its declared "
                    f"station at x={station_x:.0f} — the figure is off its mark")
    if height_share is not None:
        for i, m in enumerate(per_frame):
            if m["height_share"] is None:
                continue
            off = m["height_share"] - height_share
            if abs(off) > height_tol:
                problems.append(
                    f"frame {i + 1}'s figure stands {m['height_share']:.0%} of "
                    f"the frame's height, {abs(off):.0%} off the declared "
                    f"{height_share:.0%} — the figure is staged at the wrong scale")
    centroids = [m["feet_centroid_x"] for m in per_frame
                 if m["feet_centroid_x"] is not None]
    shares = [m["height_share"] for m in per_frame if m["height_share"] is not None]
    unmeasured = [i + 1 for i, m in enumerate(per_frame) if m["sole_y"] is None]
    notes: list[str] = []
    if unmeasured:
        notes.append(f"frame(s) {', '.join(str(i) for i in unmeasured)} carry no "
                     f"silhouette to measure — unmeasured, not failed")
    if station_x is None and len(centroids) > 1:
        notes.append("no station declared: the feet centroids are measured, not "
                     "gated — poses may be stationed differently on purpose")
    if height_share is None and len(shares) > 1:
        notes.append("no height share declared: the figures' shares of the frame "
                     "are measured, not gated")
    return {"ok": not problems,
            "measurements": {"frames": per_frame,
                             "floor_line_y": line,
                             "sole_spread_px": (max(soles) - min(soles)) if len(soles) > 1 else 0,
                             "feet_centroid_spread_px": (
                                 round(max(centroids) - min(centroids), 1)
                                 if len(centroids) > 1 else 0.0),
                             "height_shares": shares,
                             "sole_tol_px": sole_tol},
            "problems": problems,
            "note": "; ".join(notes) if notes else None}


# ---------------------------------------------------------------- path

def _colour_mask(arr: np.ndarray, target, tol) -> np.ndarray:
    """The pixels of one frame wearing the tracked colour class: every
    channel within its tolerance of the target."""
    rgb = arr[..., :3].astype(np.int32)
    t = np.array(target, dtype=np.int32)
    tv = np.array(tol, dtype=np.int32)
    return (np.abs(rgb - t) <= tv).all(axis=-1)


def track_path(frames, *, colour=TRACK_TARGET, tolerance=TRACK_TOL,
               min_px: int = TRACK_MIN_PX, top_share: float | None = None,
               sample_step: int = 1, ratio_max: float | None = None,
               dwell_tol: float = DWELL_TOL_PX) -> dict:
    """Track one object by its colour class across the sampled frames:
    the centroid of the class in each sampled frame where it covers more
    than `min_px` px, the path's extents and its ry/rx ratio, and the
    dwell counts at the path's apex and base. `top_share` restricts the
    search to the frame's top share of rows (the production read
    searched the spin's region only). The ratio gates only against a
    declared `ratio_max`; a path with fewer than two measured samples is
    unmeasured, named in the note, never failed."""
    if sample_step < 1:
        raise ValueError("sample_step must be at least 1")
    arrs = _frames(frames)
    samples: list[dict] = []
    for i in range(0, len(arrs), sample_step):
        arr = arrs[i]
        mask = _colour_mask(arr, colour, tolerance)
        if top_share is not None:
            mask[int(top_share * arr.shape[0]):] = False
        ys, xs = np.nonzero(mask)
        if len(xs) > min_px:
            samples.append({"frame": i + 1, "x": round(float(xs.mean()), 1),
                            "y": round(float(ys.mean()), 1), "px": int(len(xs))})
    problems: list[str] = []
    meas: dict = {"samples": samples, "sampled_frames": len(samples),
                  "target_colour": list(colour)}
    note = None
    if len(samples) >= 2:
        xs = np.array([s["x"] for s in samples])
        ys = np.array([s["y"] for s in samples])
        x_range = [float(xs.min()), float(xs.max())]
        y_range = [float(ys.min()), float(ys.max())]
        ratio = float((ys.max() - ys.min()) / max(1.0, xs.max() - xs.min()))
        meas.update({
            "x_range": x_range, "y_range": y_range,
            "centre": [round(float((xs.min() + xs.max()) / 2), 1),
                       round(float((ys.min() + ys.max()) / 2), 1)],
            "rx": round(float((xs.max() - xs.min()) / 2), 1),
            "ry": round(float((ys.max() - ys.min()) / 2), 1),
            "ry_over_rx": round(ratio, 4),
            "apex_dwell_samples": int((ys <= ys.min() + dwell_tol).sum()),
            "base_dwell_samples": int((ys >= ys.max() - dwell_tol).sum()),
            "dwell_tol_px": dwell_tol})
        if ratio_max is not None and ratio > ratio_max:
            problems.append(
                f"the tracked object's path is rounder than the staging "
                f"claims: ry/rx = {ratio:.3f} across {len(samples)} sampled "
                f"frames, against a cap of {ratio_max} — the path the frames "
                f"trace is not the path that was staged")
    else:
        note = (f"the tracked colour class was measured in only "
                f"{len(samples)} sampled frame(s) — no path to read")
    return {"ok": not problems, "measurements": meas, "problems": problems,
            "note": note}


# ---------------------------------------------------------------- the whole check

CHECKED = ["staged soles on a shared floor line", "feet-centroid station",
           "figure height as a share of the frame"]


def check_stage(frames, *, floor_y: float | None = None,
                sole_tol: float = SOLE_TOL_PX,
                station_x: float | None = None,
                station_tol: float = STATION_TOL_PX,
                height_share: float | None = None,
                height_tol: float = HEIGHT_SHARE_TOL,
                track_colour=None, track_tolerance=TRACK_TOL,
                ratio_max: float | None = None,
                sample_step: int = 1,
                top_share: float | None = None) -> dict:
    """Run the staged-frame measures over an ordered set of composited
    frames (PIL images or RGBA arrays). The staging read always runs;
    the path read joins when `track_colour` names the object's colour
    class (the production ingot gold by default when tracking is asked
    for via the CLI). Returns the Verify shape: {ok, fail, checked,
    message, checks, notProven}."""
    arrs = _frames(frames)
    checks = {"staging": check_staging(arrs, floor_y=floor_y, sole_tol=sole_tol,
                                       station_x=station_x, station_tol=station_tol,
                                       height_share=height_share,
                                       height_tol=height_tol)}
    checked = list(CHECKED)
    if track_colour is not None:
        checks["path"] = track_path(arrs, colour=track_colour,
                                    tolerance=track_tolerance,
                                    top_share=top_share, sample_step=sample_step,
                                    ratio_max=ratio_max)
        checked.append("a tracked object's path shape (extents, ry/rx ratio, "
                       "dwell at the extremes)")
    problems = [p for c in checks.values() for p in c["problems"]]
    ok = not problems
    n = len(arrs)
    if ok:
        st = checks["staging"]["measurements"]
        line = st["floor_line_y"]
        message = (f"The {n} staged frame(s) stand on one floor: soles at "
                   f"y={line:.0f} in every measured frame, figure height "
                   f"{', '.join(f'{s:.0%}' for s in st['height_shares'])} of "
                   f"the frame.")
        if "path" in checks:
            path = checks["path"]["measurements"]
            if path["sampled_frames"] >= 2:
                message += (f" The tracked object's path spans x "
                            f"{path['x_range'][0]:.0f}–{path['x_range'][1]:.0f}, "
                            f"y {path['y_range'][0]:.0f}–{path['y_range'][1]:.0f} "
                            f"— ry/rx = {path['ry_over_rx']:.3f} across "
                            f"{path['sampled_frames']} sampled frames, dwelling "
                            f"{path['apex_dwell_samples']} at its apex.")
            else:
                message += " The tracked object's path was unmeasured: " \
                           + (checks["path"]["note"] or "")
    else:
        message = "The staging does not hold: " + "; ".join(problems) + "."
    return {"ok": ok, "fail": not ok, "checked": checked, "message": message,
            "frames": n, "checks": checks,
            "notProven": not_proven(list(STAGE_QA_NOT_PROVEN))}
