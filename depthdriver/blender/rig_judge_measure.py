"""Measure one rigged blend directly, for the rig seat (DD #2709).

Run inside Blender:
  blender --background --python rig_judge_measure.py -- <blend> <cycle.json> <out.json>

<cycle.json> is {"rows": [...]} — the animate stage's authored walk
rows (drivers.animate.cycle), the same rows the line ships from.
The measurement is this script's own arithmetic over the artefact:
counts, weight reads per vertex and per region (a vertex's region is
its nearest bone segment's, rig_judge.REGION_BONES), posed travel on
the evaluated mesh across the cycle's rows, the bones' own travel
across the same rows as the demand read, grounding reads, and the
head band's width share. It prints RIG_JUDGE_MEASURE {json} and
writes the same record to <out.json>. No build-time proof verdict
(rig_math.coverage's ok, rig_math.motion_verdict) is read or computed
here — the rig seat's independence from the proofs it stands beside
is the point of the seat, so its reads are its own.
"""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion

try:
    _here = Path(__file__).resolve().parent
except NameError:  # Blender's script namespace may not carry __file__
    _here = Path(next(arg for arg in sys.argv if arg.endswith("rig_judge_measure.py"))).resolve().parent
sys.path.insert(0, str(_here))
import rig_judge
import rig_math

argv = sys.argv[sys.argv.index("--") + 1:]
blend_path, cycle_path, out_path = Path(argv[0]), Path(argv[1]), Path(argv[2])
rows = json.loads(cycle_path.read_text(encoding="utf-8"))["rows"]

ROW_TO_BONE = (("thigh_l", "thigh.L"), ("thigh_r", "thigh.R"), ("shin_l", "shin.L"),
               ("shin_r", "shin.R"), ("foot_l", "foot.L"), ("foot_r", "foot.R"),
               ("arm_l", "upper_arm.L"), ("arm_r", "upper_arm.R"))
BONE_REGION = {bone: region for region, bones in rig_judge.REGION_BONES.items()
               for bone in bones}
EPS = rig_judge.WEIGHT_EPS

bpy.ops.wm.open_mainfile(filepath=str(blend_path))

# The rig: the vertex-heaviest mesh, and the armature its modifier or
# parent names, else the scene's only armature.
meshes = [obj for obj in bpy.data.objects if obj.type == "MESH"]
if not meshes:
    raise ValueError("the blend holds no mesh object")
mesh = max(meshes, key=lambda obj: len(obj.data.vertices))
arm = None
for mod in mesh.modifiers:
    if mod.type == "ARMATURE" and mod.object is not None:
        arm = mod.object
if arm is None and mesh.parent is not None and mesh.parent.type == "ARMATURE":
    arm = mesh.parent
if arm is None:
    arms = [obj for obj in bpy.data.objects if obj.type == "ARMATURE"]
    arm = arms[0] if len(arms) == 1 else None
if arm is None:
    raise ValueError("the blend holds no readable armature for its mesh")

segments = {bone.name: (tuple(arm.matrix_world @ bone.head_local),
                        tuple(arm.matrix_world @ bone.tail_local))
            for bone in arm.data.bones}
bones = sorted(segments)
points = [tuple(mesh.matrix_world @ vert.co) for vert in mesh.data.vertices]

group_names = {group.index: group.name for group in mesh.vertex_groups}
weights = []
for vert in mesh.data.vertices:
    row = {}
    for assign in vert.groups:
        name = group_names.get(assign.group)
        if name in segments:
            row[name] = assign.weight
    weights.append(row)

region_of = []
for point in points:
    best, best_d = None, None
    for name, (head, tail) in segments.items():
        if name not in BONE_REGION:
            continue
        d = rig_math.segment_distance(point, head, tail)
        if best_d is None or d < best_d:
            best, best_d = name, d
    region_of.append(BONE_REGION.get(best) if best else None)

verts = len(points)
totals = [sum(row.values()) for row in weights]
weighted = sum(1 for total in totals if total > EPS)
per_bone_strongest = {name: 0 for name in bones}
for row in weights:
    if row:
        strongest = max(row.items(), key=lambda item: item[1])
        if strongest[1] > EPS:
            per_bone_strongest[strongest[0]] += 1

region_reads = {}
for region in rig_judge.REGIONS:
    idx = [i for i, r in enumerate(region_of) if r == region]
    bone_weight = {name: 0.0 for name in bones}
    for i in idx:
        for name, w in weights[i].items():
            bone_weight[name] += w
    region_reads[region] = {
        "verts": len(idx),
        "unweighted": sum(1 for i in idx if totals[i] <= EPS),
        "mean_total": round(sum(totals[i] for i in idx) / len(idx), 4) if idx else 0.0,
        "bone_weight": {name: round(w, 2) for name, w in bone_weight.items() if w > 0.005},
    }

zs = [p[2] for p in points]
height = (max(zs) - min(zs)) if zs else 0.0

# Pieces: connected components over the mesh's faces. The grounding
# reads take the feet from the largest piece — a stray joined under
# a body is its own piece, and the feet are the body's.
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
    root = _find(i)
    piece_size[root] = piece_size.get(root, 0) + 1
largest = max(piece_size.items(), key=lambda item: item[1])[0] if piece_size else None
nearest = [None] * verts
for i, point in enumerate(points):
    best, best_d = None, None
    for name, (head, tail) in segments.items():
        if name not in BONE_REGION:
            continue
        d = rig_math.segment_distance(point, head, tail)
        if best_d is None or d < best_d:
            best, best_d = name, d
    nearest[i] = best
foot_idx = [i for i, name in enumerate(nearest)
            if name in ("foot.L", "foot.R") and _find(i) == largest]
# The head band is the mesh line's proportion construction's
# definition (tools/meshset's proportion_break): the vertices
# standing in the top 22% of the body's height. Its width share is
# that band's X extent over the body's whole X extent.
band = [p for p in points if height > 0 and p[2] >= min(zs) + 0.78 * height]
body_width = (max(p[0] for p in points) - min(p[0] for p in points)) if points else 0.0
if band and body_width > 0:
    head_band_width_share = (max(p[0] for p in band) - min(p[0] for p in band)) / body_width
else:
    head_band_width_share = 0.0
# The body's own band, over the largest piece alone: a proportion is
# a property of the body, and a stray piece standing under a body
# (the grounding claim's ground) must not re-denominate the band by
# stretching the artefact's height. On a single-piece artefact the
# two reads are the same read.
body_points = [points[i] for i in range(verts) if _find(i) == largest]
if body_points:
    body_zs = [p[2] for p in body_points]
    body_height = max(body_zs) - min(body_zs)
    body_band = [p for p in body_points
                 if body_height > 0 and p[2] >= min(body_zs) + 0.78 * body_height]
    body_span = max(p[0] for p in body_points) - min(p[0] for p in body_points)
    if body_band and body_span > 0:
        body_head_band_width_share = (max(p[0] for p in body_band)
                                      - min(p[0] for p in body_band)) / body_span
    else:
        body_head_band_width_share = 0.0
else:
    body_head_band_width_share = 0.0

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
    for key, name in ROW_TO_BONE:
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
    "body_head_band_width_share": round(body_head_band_width_share, 4),
}
out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
print("RIG_JUDGE_MEASURE " + json.dumps(record))
