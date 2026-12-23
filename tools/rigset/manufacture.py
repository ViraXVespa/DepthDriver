"""Manufacture a rig-set specimen by a named, deterministic edit
(DD #2708).

Run inside Blender:
  blender --background --python manufacture.py -- <mode> <in> <out> [key=value ...]

Modes over an enrolled rig (the edit IS the entry's ground; the counts
it prints are the construction record):
  strip_all                    every vertex-group assignment removed —
                               the frozen body in DD #1005's shape:
                               bones swing, nothing follows
  strip_region region=<r>      assignments removed for one region's
                               vertices (nearest-bone regions, as
                               blender_common assigns them)
  scale_region region=<r> factor=<f>
                               one region's weights multiplied by f
  dilute_static factor=<f>     every vertex keeps f of its weights;
                               the removed share moves onto the jaw —
                               a bone the walk rows never turn — so
                               coverage by count stands while the
                               surface's travel falls to f of its
                               standing read. (A uniform scaling of
                               every weight would change nothing:
                               Blender's armature evaluation normalizes
                               each vertex's influence, so the shortfall
                               is manufactured by moving influence to a
                               still bone, not by shrinking it.)
  swap_legs                    the legs' assignments crossed at the
                               midline: leg_l's vertices take the right
                               leg's bones, leg_r's the left's
  sink dz=<f>                  the mesh object lowered by f × its
                               height — the body stands below the
                               armature it was fit with; the set reads
                               it against its enrolled base

And one mode over a GLB, before rigging:
  add_stray drop=<f> size=<f>  a small detached cube joined under the
                               body, its top f × height below the
                               body's lowest point — the rig fit
                               grounds the cube, and the body floats

Prints MANUFACTURE_RESULT {json}; the output file is written only on
success.
"""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

try:
    _here = Path(__file__).resolve().parent
except NameError:
    _here = Path(next(arg for arg in sys.argv if arg.endswith("manufacture.py"))).resolve().parent
sys.path.insert(0, str(_here))
import blender_common as bc

argv = sys.argv[sys.argv.index("--") + 1:]
mode, src, dest = argv[0], Path(argv[1]), Path(argv[2])
params = dict(pair.split("=", 1) for pair in argv[3:])
result = {"ok": False, "mode": mode, "src": str(src), "dest": str(dest)}


def fail(reason):
    result["reason"] = reason
    print("MANUFACTURE_RESULT " + json.dumps(result))
    raise SystemExit(reason)


def set_weights(mesh, rows):
    """Write per-vertex {bone: weight} rows in 128 batched levels, the
    rig stage's own batching (group.add per (bone, level), not per
    vertex)."""
    groups = {group.name: group for group in mesh.vertex_groups}
    levels = 128
    batched = {}
    for index, row in enumerate(rows):
        for name, weight in row.items():
            level = int(round(weight * (levels - 1)))
            if level > 0:
                batched.setdefault((name, level), []).append(index)
    for group in groups.values():
        group.remove(list(range(len(rows))))
    for (name, level), indices in batched.items():
        groups[name].add(indices, level / (levels - 1), "REPLACE")


if mode == "add_stray":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        bpy.ops.import_scene.gltf(filepath=str(src))
    except Exception as exc:
        fail(f"Blender could not import the GLB: {exc}")
    meshes = [obj for obj in bpy.data.objects if obj.type == "MESH"]
    if not meshes:
        fail("the GLB brought no mesh into the scene")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    body = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    corners = [body.matrix_world @ Vector(c) for c in body.bound_box]
    height = max(c[2] for c in corners) - min(c[2] for c in corners)
    drop = float(params["drop"]) * height
    size = float(params["size"]) * height
    cx = (min(c[0] for c in corners) + max(c[0] for c in corners)) / 2.0
    cy = (min(c[1] for c in corners) + max(c[1] for c in corners)) / 2.0
    top = min(c[2] for c in corners) - drop
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, top - size / 2.0))
    cube = bpy.context.view_layer.objects.active
    cube.scale = (size, size, size)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bpy.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    cube.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    dest.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(dest), export_format="GLB")
    result.update({"ok": True, "height": round(height, 4), "drop": round(drop, 4),
                   "verts": len(body.data.vertices)})
    print("MANUFACTURE_RESULT " + json.dumps(result))
    raise SystemExit(0)

bpy.ops.wm.open_mainfile(filepath=str(src))
mesh, arm = bc.find_rig(bpy)
segments = bc.bone_segments(arm)
points = bc.rest_points(mesh)
bones = sorted(segments)
weights = bc.read_weights(mesh, set(bones))
regions = bc.regions_for(points, segments)
touched = 0

if mode == "strip_all":
    set_weights(mesh, [{} for _ in weights])
    touched = sum(1 for row in weights if row)
elif mode == "strip_region":
    region = params["region"]
    rows = []
    for i, row in enumerate(weights):
        if regions[i] == region:
            rows.append({})
            touched += 1 if row else 0
        else:
            rows.append(row)
    set_weights(mesh, rows)
    result["region"] = region
elif mode == "scale_region":
    region, factor = params["region"], float(params["factor"])
    rows = []
    for i, row in enumerate(weights):
        if regions[i] == region:
            rows.append({name: w * factor for name, w in row.items()})
            touched += 1 if row else 0
        else:
            rows.append(row)
    set_weights(mesh, rows)
    result.update({"region": region, "factor": factor})
elif mode == "dilute_static":
    factor = float(params["factor"])
    if mesh.vertex_groups.get("jaw") is None:
        fail("the base carries no jaw vertex group to move the removed share onto")
    rows = []
    for row in weights:
        total = sum(row.values())
        if total <= 0:
            rows.append(row)
            continue
        new = {name: w * factor for name, w in row.items()}
        new["jaw"] = new.get("jaw", 0.0) + total * (1.0 - factor)
        rows.append(new)
        touched += 1
    set_weights(mesh, rows)
    result["factor"] = factor
elif mode == "swap_legs":
    cross = {"thigh.L": "thigh.R", "shin.L": "shin.R", "foot.L": "foot.R",
             "thigh.R": "thigh.L", "shin.R": "shin.L", "foot.R": "foot.L"}
    rows = []
    for i, row in enumerate(weights):
        if regions[i] in ("leg_l", "leg_r"):
            rows.append({cross.get(name, name): w for name, w in row.items()})
            touched += 1 if row else 0
        else:
            rows.append(row)
    set_weights(mesh, rows)
elif mode == "sink":
    zs = [p[2] for p in points]
    dz = float(params["dz"]) * (max(zs) - min(zs))
    mesh.location.z -= dz
    result["dz"] = round(dz, 4)
    touched = len(points)
else:
    fail(f"unknown mode {mode!r}")

result["touched"] = touched
dest.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(dest))
result["ok"] = True
print("MANUFACTURE_RESULT " + json.dumps(result))
