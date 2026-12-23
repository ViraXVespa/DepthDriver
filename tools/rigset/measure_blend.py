"""Measure one rigged blend directly, for the rig set's enrolment and
verification (DD #2708).

Run inside Blender:
  blender --background --python measure_blend.py -- <blend> <cycle.json> <out.json>

<cycle.json> is {"rows": [...]} — the animate stage's authored walk
rows (drivers.animate.cycle), the same rows the line ships from.
The measurement is this tool's own arithmetic over the artefact (see
blender_common.py): counts, weight reads per vertex and per region,
posed travel on the evaluated mesh across the cycle's rows, the bones'
own travel across the same rows, grounding reads, and the head
band's width share. It prints RIGSET_MEASURE {json} and writes the same
record to <out.json>. No build-time proof verdict is read or computed.
"""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion

try:
    _here = Path(__file__).resolve().parent
except NameError:  # Blender's script namespace may not carry __file__
    _here = Path(next(arg for arg in sys.argv if arg.endswith("measure_blend.py"))).resolve().parent
sys.path.insert(0, str(_here))
import blender_common as bc

argv = sys.argv[sys.argv.index("--") + 1:]
blend_path, cycle_path, out_path = Path(argv[0]), Path(argv[1]), Path(argv[2])
rows = json.loads(cycle_path.read_text(encoding="utf-8"))["rows"]

bpy.ops.wm.open_mainfile(filepath=str(blend_path))
mesh, arm = bc.find_rig(bpy)
segments = bc.bone_segments(arm)
bones = sorted(segments)
points = bc.rest_points(mesh)
weights = bc.read_weights(mesh, set(bones))
regions = bc.regions_for(points, segments)

verts = len(points)
totals = [sum(row.values()) for row in weights]
weighted = sum(1 for total in totals if total > bc.WEIGHT_EPS)
per_bone_strongest = {name: 0 for name in bones}
for row in weights:
    if row:
        strongest = max(row.items(), key=lambda item: item[1])
        if strongest[1] > bc.WEIGHT_EPS:
            per_bone_strongest[strongest[0]] += 1

region_reads = {}
for region in bc.REGION_BONES:
    idx = [i for i, r in enumerate(regions) if r == region]
    bone_weight = {name: 0.0 for name in bones}
    for i in idx:
        for name, w in weights[i].items():
            bone_weight[name] += w
    region_reads[region] = {
        "verts": len(idx),
        "unweighted": sum(1 for i in idx if totals[i] <= bc.WEIGHT_EPS),
        "mean_total": round(sum(totals[i] for i in idx) / len(idx), 4) if idx else 0.0,
        "bone_weight": {name: round(w, 2) for name, w in bone_weight.items() if w > 0.005},
    }

zs = [p[2] for p in points]
height = (max(zs) - min(zs)) if zs else 0.0
nearest = bc.nearest_bones(points, segments)

# Pieces: connected components over the mesh's faces. The grounding
# reads take the feet from the largest piece — a manufactured stray
# joined under a body is its own piece, and the feet are the body's.
parent = list(range(verts))


def _find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


for poly in mesh.data.polygons:
    idx = list(poly.vertices)
    for other in idx[1:]:
        ra, rb = _find(idx[0]), _find(other)
        if ra != rb:
            parent[ra] = rb
piece_size = {}
for i in range(verts):
    piece_size[_find(i)] = piece_size.get(_find(i), 0) + 1
largest = max(piece_size.items(), key=lambda item: item[1])[0] if piece_size else None
foot_idx = [i for i, name in enumerate(nearest)
            if name in ("foot.L", "foot.R") and _find(i) == largest]
# The head band is the mesh line's own proportion construction's
# definition (tools/meshset/construct.py's proportion_break): the
# vertices standing in the top 22% of the body's height. Its width
# share is that band's X extent over the body's whole X extent.
band = [p for p in points if height > 0 and p[2] >= min(zs) + 0.78 * height]
body_width = (max(p[0] for p in points) - min(p[0] for p in points)) if points else 0.0
if band and body_width > 0:
    head_band_width_share = (max(p[0] for p in band) - min(p[0] for p in band)) / body_width
else:
    head_band_width_share = 0.0

# --- Posed travel: the walk rows over the evaluated mesh ---------------
base_quats = {}
for name in bones:
    pbone = arm.pose.bones.get(name)
    if pbone is not None:
        base_quats[name] = pbone.rotation_quaternion.copy()
# The demand read: a pose bone turns about its own head, so the head
# does not travel — the tail is what the pose swings.
rest_bone_tails = {name: tuple(arm.pose.bones[name].tail) for name in base_quats}


def apply_row(row):
    for name, quat in base_quats.items():
        pbone = arm.pose.bones[name]
        pbone.rotation_mode = "QUATERNION"
        pbone.rotation_quaternion = quat.copy()
    for key, name in bc.ROW_TO_BONE:
        pbone = arm.pose.bones.get(name)
        if pbone is not None and key in row:
            pbone.rotation_quaternion = pbone.rotation_quaternion @ Quaternion((1.0, 0.0, 0.0), float(row[key]))
    bpy.context.view_layer.update()


displacements = [0.0] * verts
bone_travel = {name: 0.0 for name in base_quats}
for row in rows:
    apply_row(row)
    for name in base_quats:
        tail = arm.pose.bones[name].tail
        rest = rest_bone_tails[name]
        d = sum((float(tail[i]) - rest[i]) ** 2 for i in range(3)) ** 0.5
        bone_travel[name] = max(bone_travel[name], d)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = mesh.evaluated_get(depsgraph)
    posed = evaluated.to_mesh()
    world = mesh.matrix_world
    for i, vert in enumerate(posed.vertices):
        p = world @ vert.co
        d = sum((float(p[j]) - points[i][j]) ** 2 for j in range(3)) ** 0.5
        if d > displacements[i]:
            displacements[i] = d
    evaluated.to_mesh_clear()
for name, quat in base_quats.items():
    arm.pose.bones[name].rotation_quaternion = quat.copy()
bpy.context.view_layer.update()

moved_eps = 0.002 * height if height > 0 else 0.0
record = {
    "blend": str(blend_path),
    "mesh_object": mesh.name,
    "verts": verts,
    "faces": len(mesh.data.polygons),
    "pieces": len(piece_size),
    "bones": bones,
    "height": round(height, 4),
    "weighted_verts": weighted,
    "unweighted_verts": verts - weighted,
    "per_bone_strongest": per_bone_strongest,
    "regions": region_reads,
    "travel_max": round(max(displacements) if displacements else 0.0, 4),
    "travel_mean": round(sum(displacements) / verts, 4) if verts else 0.0,
    "moved_fraction": round(sum(1 for d in displacements if d > moved_eps) / verts, 4) if verts else 0.0,
    "bone_travel_max": round(max(bone_travel.values()) if bone_travel else 0.0, 4),
    "min_z": round(min(zs), 4) if zs else 0.0,
    "max_z": round(max(zs), 4) if zs else 0.0,
    "foot_min_z": round(min((points[i][2] for i in foot_idx), default=min(zs) if zs else 0.0), 4),
    "head_band_width_share": round(head_band_width_share, 4),
}
out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
print("RIGSET_MEASURE " + json.dumps(record))
