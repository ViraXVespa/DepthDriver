"""Pure rig maths for blender/rig_mesh.py: skeleton fit, proximity weights, coverage, motion verdict.

No Blender imports: rig_mesh.py loads this file inside Blender and the unit tests import it outside,
so the numbers a rig reports are the numbers the tests pin. Points are (x, y, z) triples in Blender
space (z up); bones are (name, head, tail) with head/tail points in the same space.
"""
from __future__ import annotations

import math

# Fallback when a spec carries no figure_height. The live value is the span of
# drivers/animate.py pose_spec's part boxes (feet bottom to head top, 0.0 to
# 1.68 today). pose_spec records that span; this constant must stay equal to
# it, which the rig-math test pins. The skeleton scales to the mesh by this
# height so rigging never re-proportions an approved body.
FIGURE_HEIGHT = 1.68


def figure_span(parts: list[dict]) -> float:
    """The figure's full height from its part boxes: highest top minus lowest bottom.

    A part's box is `at` (centre) and `size` (full extents). pose_spec's
    parts are the geometry; the height the skeleton is fitted by is this
    span, not a second copy of the numbers."""
    if not parts:
        raise ValueError("a figure with no parts has no height")
    bottom = min(float(part["at"][2]) - float(part["size"][2]) / 2.0 for part in parts)
    top = max(float(part["at"][2]) + float(part["size"][2]) / 2.0 for part in parts)
    height = top - bottom
    if height <= 0:
        raise ValueError("a figure's parts have no height")
    return height

# The lit clay (issue #486, Variant A): colour and roughness live here, the one source both Blender
# scripts read. capture.py replaces every mesh's materials with this clay before it renders, so its
# clay is the one a clip wears; pose.py dresses the posed blend in the same clay so previewing the
# blend shows the clip's material. Retune here and both move; neither script carries its own copy.
CLAY_COLOR = (0.72, 0.64, 0.55)
CLAY_ROUGHNESS = 0.92

# A vertex group weight at or below this is not a weight: automatic weights leave exact zeros and
# dust-level values on vertices the solver never reached, and dust must not read as coverage.
WEIGHT_EPS = 1e-4

# Motion floors, as fractions of the mesh's height. Issue #1005's frozen walk measured a mean frame
# difference of exactly 0.000 — a rig whose mesh does not follow the bones is that failure at the
# joint where it is made, so the proof demands visible travel, not mere non-zero dust: the furthest
# vertex must travel at least 2% of the figure's height (a swinging foot travels ~40% of a leg), and
# at least 2% of all vertices must move past 0.2% of the height (limbs are a minority of any body,
# but never as small as 2% of it).
MAX_DISP_FLOOR = 0.02
MOVED_FRACTION_FLOOR = 0.02
MOVED_EPS = 0.002


def fit_transform(bbox_min, bbox_max, figure_height: float = FIGURE_HEIGHT) -> dict:
    """How the pose_spec skeleton lands on a measured mesh: uniform scale by height, skeleton z 0
    (the figure's feet) on the mesh's base, skeleton x/y 0 on the mesh's centre. The mesh itself is
    never scaled or moved — the skeleton goes to the body, not the body to the skeleton."""
    height = float(bbox_max[2]) - float(bbox_min[2])
    if height <= 0:
        raise ValueError("the mesh has no height to fit a skeleton to")
    if figure_height <= 0:
        raise ValueError("figure height must be positive")
    return {
        "scale": height / figure_height,
        "mesh_height": height,
        "figure_height": float(figure_height),
        "offset": [
            (float(bbox_min[0]) + float(bbox_max[0])) / 2.0,
            (float(bbox_min[1]) + float(bbox_max[1])) / 2.0,
            float(bbox_min[2]),
        ],
        "bbox": [[float(v) for v in bbox_min], [float(v) for v in bbox_max]],
    }


def fit_point(point, fit: dict):
    s = fit["scale"]
    o = fit["offset"]
    return (point[0] * s + o[0], point[1] * s + o[1], point[2] * s + o[2])


def fit_skeleton(rows, fit: dict) -> list[dict]:
    """pose_spec skeleton rows with head/tail fitted. Names and parents pass through untouched."""
    return [{**row, "head": list(fit_point(row["head"], fit)), "tail": list(fit_point(row["tail"], fit))}
            for row in rows]


def segment_distance(point, head, tail) -> float:
    """Distance from a point to a bone's head-tail segment (the bone as a capsule axis)."""
    px, py, pz = (float(point[0]), float(point[1]), float(point[2]))
    ax, ay, az = (float(head[0]), float(head[1]), float(head[2]))
    dx, dy, dz = float(tail[0]) - ax, float(tail[1]) - ay, float(tail[2]) - az
    length_sq = dx * dx + dy * dy + dz * dz
    if length_sq <= 0.0:
        t = 0.0
    else:
        t = ((px - ax) * dx + (py - ay) * dy + (pz - az) * dz) / length_sq
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    cx, cy, cz = ax + t * dx - px, ay + t * dy - py, az + t * dz - pz
    return math.sqrt(cx * cx + cy * cy + cz * cz)


def proximity_weights(points, bones, *, softening: float, cutoff: float = 0.02) -> list[dict]:
    """Deterministic skin weights from distance alone: each bone pulls with 1 / (d^2 + softening^2),
    normalised to sum 1 per vertex, weights under `cutoff` dropped and the rest renormalised. Every
    vertex is weighted by construction — the method cannot half-fail the way a heat solver can; its
    failure mode is blunt deformation, which is visible, never silent absence. `softening` keeps the
    pull finite on the bone itself and blends the two bones that share a joint (equidistant there,
    so 50/50). Points and bones share one space (the fitted skeleton against the mesh's vertices)."""
    if softening <= 0:
        raise ValueError("softening must be positive")
    soft_sq = float(softening) * float(softening)
    out: list[dict] = []
    for point in points:
        raw = {}
        for name, head, tail in bones:
            d = segment_distance(point, head, tail)
            raw[name] = 1.0 / (d * d + soft_sq)
        total = sum(raw.values())
        weights = {name: w / total for name, w in raw.items() if w / total >= cutoff}
        kept = sum(weights.values())
        out.append({name: w / kept for name, w in weights.items()})
    return out


def coverage(weights, bone_names, eps: float = WEIGHT_EPS) -> dict:
    """The mandatory proof after any skinning method: every vertex weighted, every bone owning
    vertices. A bone owns a vertex when it is that vertex's strongest weight (above eps) — a bone
    that only ever contributes dust owns nothing, however many groups list it."""
    per_bone = {name: 0 for name in bone_names}
    unweighted = 0
    for weights_row in weights:
        if sum(weights_row.values()) <= eps:
            unweighted += 1
            continue
        strongest = max(weights_row.items(), key=lambda item: item[1])
        if strongest[1] > eps:
            per_bone[strongest[0]] = per_bone.get(strongest[0], 0) + 1
    empty = [name for name in bone_names if per_bone.get(name, 0) == 0]
    return {
        "verts": len(weights),
        "unweighted": unweighted,
        "per_bone": per_bone,
        "bones_without_verts": empty,
        "ok": unweighted == 0 and not empty and len(weights) > 0,
    }


def motion_stats(displacements, mesh_height: float) -> dict:
    """Rest-vs-posed vertex travel, measured in Blender on the evaluated mesh. `moved` counts the
    vertices past MOVED_EPS of the height — dust-level jitter is not motion."""
    if mesh_height <= 0:
        raise ValueError("mesh height must be positive")
    disp = [float(d) for d in displacements]
    if not disp:
        return {"verts": 0, "max": 0.0, "mean": 0.0, "moved_fraction": 0.0}
    moved = sum(1 for d in disp if d > MOVED_EPS * mesh_height)
    return {
        "verts": len(disp),
        "max": max(disp),
        "mean": sum(disp) / len(disp),
        "moved_fraction": moved / len(disp),
    }


def motion_verdict(stats: dict, mesh_height: float) -> dict:
    """Does the mesh follow the bones? Floors are fractions of height (see the constants): a frozen
    rig (#1005: frame difference exactly 0.000) fails on both legs, in plain words."""
    if stats.get("verts", 0) == 0:
        return {"ok": False, "reason": "the motion proof measured no vertices"}
    if stats["max"] <= MAX_DISP_FLOOR * mesh_height:
        return {"ok": False,
                "reason": f"the mesh barely moves with the bones (furthest vertex travels "
                          f"{stats['max']:.4f} of {mesh_height:.4f} height)"}
    if stats["moved_fraction"] <= MOVED_FRACTION_FLOOR:
        return {"ok": False,
                "reason": f"too little of the mesh moves with the bones "
                          f"({stats['moved_fraction']:.1%} of vertices past the motion dust level)"}
    return {"ok": True, "reason": ""}


__all__ = ["FIGURE_HEIGHT", "figure_span", "WEIGHT_EPS", "MAX_DISP_FLOOR", "MOVED_FRACTION_FLOOR", "MOVED_EPS",
           "fit_transform", "fit_point", "fit_skeleton", "segment_distance", "proximity_weights",
           "coverage", "motion_stats", "motion_verdict"]
