"""Rig a kept body GLB into the posed blend animate renders from: import, fit the walk skeleton to the mesh, skin, prove motion, save.

Run inside Blender: blender --background --python <this> -- <spec.json>. Not imported by DepthDriver.
The spec is pose_spec's shape plus {glb, cycle}: the skeleton rows and stage camera animate already
defines, the kept GLB to import, and one walk cycle's rows for the motion proof.

Skinning is two attempts with one mandatory proof, because Blender's automatic (Bone Heat) weights
fail partially and quietly on fused image-to-3D meshes — bones get no solution, their vertices stay
unweighted, and everything still reports pass (issue #1005's frozen walk). So: automatic weights
first, then the coverage check ALWAYS (every vertex weighted, every walk bone owning vertices),
and on any gap a procedural proximity-weight fallback (depthdriver/blender/rig_math.py) that
assigns every vertex by construction. Before the blend is saved, the armature is posed through the
spec's walk cycle and the evaluated mesh's travel is measured; a mesh that does not follow its
bones fails here, in plain words, and no blend is written. The verdict prints as RIG_RESULT {json}.
"""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector

try:
    _here = Path(__file__).resolve().parent
except NameError:  # Blender's script namespace may not carry __file__; the --python path is in argv
    _here = Path(next(arg for arg in sys.argv if arg.endswith("rig_mesh.py"))).resolve().parent
sys.path.insert(0, str(_here))
import rig_math

spec = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
dest = Path(spec["dest"])
BONE_NAMES = list(spec["bones"])
ROW_TO_BONE = (("thigh_l", "thigh.L"), ("thigh_r", "thigh.R"), ("shin_l", "shin.L"), ("shin_r", "shin.R"),
               ("foot_l", "foot.L"), ("foot_r", "foot.R"), ("arm_l", "upper_arm.L"), ("arm_r", "upper_arm.R"))

result = {"ok": False, "dest": str(dest), "glb": str(spec["glb"]), "mesh": spec["mesh"], "reason": ""}


def fail(reason):
    result["ok"] = False
    result["reason"] = reason
    print("RIG_RESULT " + json.dumps(result))
    raise SystemExit(reason)


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        scene.render.engine = engine
        break
    except TypeError:
        continue
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"

cam_data = bpy.data.cameras.new("Camera")
cam_data.type = "ORTHO"
cam_data.ortho_scale = float(spec["ortho_scale"])
cam = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam.location = (float(spec["cam_x"]), float(spec["cam_y"]), float(spec["cam_z"]))
cam.rotation_mode = "XYZ"
cam.rotation_euler = (float(spec["cam_rx"]), 0.0, 0.0)

# --- Import the kept GLB -------------------------------------------------
before = set(bpy.data.objects)
try:
    bpy.ops.import_scene.gltf(filepath=str(spec["glb"]))
except Exception as exc:  # a GLB Blender cannot read is a failed rig, named as one
    fail(f"Blender could not import the kept GLB: {exc}")
imported = [obj for obj in bpy.data.objects if obj not in before]
meshes_in = [obj for obj in imported if obj.type == "MESH"]
if not meshes_in:
    fail("the kept GLB brought no mesh into the scene")
dropped = 0
for obj in meshes_in:  # unparent first: a GLB-borne armature or empty must not take the mesh with it
    world = obj.matrix_world.copy()
    obj.parent = None
    obj.matrix_world = world
for obj in imported:
    if obj.type != "MESH":
        bpy.data.objects.remove(obj, do_unlink=True)
        dropped += 1
result["dropped_objects"] = dropped
result["joined_meshes"] = len(meshes_in)

bpy.ops.object.select_all(action="DESELECT")
for obj in meshes_in:
    obj.select_set(True)
bpy.context.view_layer.objects.active = meshes_in[0]
if len(meshes_in) > 1:
    bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
obj.name = spec["mesh"]
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
bbox_min = [min(c[i] for c in corners) for i in range(3)]
bbox_max = [max(c[i] for c in corners) for i in range(3)]
try:
    fit = rig_math.fit_transform(bbox_min, bbox_max, float(spec.get("figure_height") or rig_math.FIGURE_HEIGHT))
except ValueError as exc:
    fail(str(exc))
result["fit"] = {"scale": round(fit["scale"], 4), "mesh_height": round(fit["mesh_height"], 4),
                 "figure_height": fit["figure_height"], "bbox": fit["bbox"]}
result["verts"] = len(obj.data.vertices)

# --- Armature, fitted to the mesh ----------------------------------------
bpy.ops.object.armature_add()
arm = bpy.context.active_object
arm.name = "Armature"
bpy.ops.object.mode_set(mode="EDIT")
arm.data.edit_bones.remove(arm.data.edit_bones[0])
made = {}
for row in rig_math.fit_skeleton(spec["skeleton"], fit):
    bone = arm.data.edit_bones.new(row["name"])
    bone.head = row["head"]
    bone.tail = row["tail"]
    bone.roll = 0.0
    made[row["name"]] = bone
for row in spec["skeleton"]:
    parent = row.get("parent") or ""
    if parent:
        made[row["name"]].parent = made[parent]
        made[row["name"]].use_connect = False
bpy.ops.object.mode_set(mode="OBJECT")
bones = [(row["name"], tuple(rig_math.fit_point(row["head"], fit)), tuple(rig_math.fit_point(row["tail"], fit)))
         for row in spec["skeleton"]]


def read_weights():
    """Per-vertex {bone: weight} over the walk bones only — the coverage check's input."""
    group_names = {group.index: group.name for group in obj.vertex_groups}
    rows = []
    for vert in obj.data.vertices:
        row = {}
        for assign in vert.groups:
            name = group_names.get(assign.group)
            if name in BONE_NAMES:
                row[name] = assign.weight
        rows.append(row)
    return rows


# --- Skinning: attempt 1, automatic weights -------------------------------
for group in list(obj.vertex_groups):
    obj.vertex_groups.remove(group)
bpy.ops.object.select_all(action="DESELECT")
obj.select_set(True)
arm.select_set(True)
bpy.context.view_layer.objects.active = arm
auto_error = ""
try:
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
except Exception as exc:  # Bone Heat reports some failures as console text, some as errors; both land here or in coverage
    auto_error = str(exc)
result["weights_method"] = "automatic"
auto_coverage = rig_math.coverage(read_weights(), BONE_NAMES)
result["auto_coverage"] = auto_coverage
coverage_now = auto_coverage

# --- Skinning: attempt 2, procedural proximity weights --------------------
if not auto_coverage["ok"]:
    for group in list(obj.vertex_groups):
        obj.vertex_groups.remove(group)
    groups = {name: obj.vertex_groups.new(name=name) for name in BONE_NAMES}
    points = [(v.co.x, v.co.y, v.co.z) for v in obj.data.vertices]
    # Softening at 5% of the mesh's height: wide enough that the two bones sharing a joint blend
    # evenly there, narrow enough that a far bone's pull stays a whisper beside the nearest one's.
    weights = rig_math.proximity_weights(points, bones, softening=0.05 * fit["mesh_height"])
    levels = 128  # weights batch into 128 steps so group.add runs per (bone, step), not per vertex
    batched = {}
    for index, row in enumerate(weights):
        for name, weight in row.items():
            level = int(round(weight * (levels - 1)))
            if level > 0:
                batched.setdefault((name, level), []).append(index)
    for (name, level), indices in batched.items():
        groups[name].add(indices, level / (levels - 1), "REPLACE")
    if not any(mod.type == "ARMATURE" and mod.object == arm for mod in obj.modifiers):
        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
    if obj.parent != arm:
        world = obj.matrix_world.copy()
        obj.parent = arm
        obj.matrix_world = world
    result["weights_method"] = "proximity"
    if auto_error:
        result["auto_error"] = auto_error
    coverage_now = rig_math.coverage(read_weights(), BONE_NAMES)
result["coverage"] = coverage_now
if not coverage_now["ok"]:
    gaps = []
    if coverage_now["unweighted"]:
        gaps.append(f"{coverage_now['unweighted']} of {coverage_now['verts']} vertices carry no weight")
    if coverage_now["bones_without_verts"]:
        gaps.append("bones owning no vertices: " + ", ".join(coverage_now["bones_without_verts"]))
    fail("the rig's weights do not cover the mesh (" + "; ".join(gaps) + ")")

# --- Motion proof: pose the walk, measure the mesh following --------------
base = {name: arm.pose.bones[name].rotation_quaternion.copy() for name in BONE_NAMES}
rest = [(v.co.x, v.co.y, v.co.z) for v in obj.data.vertices]


def apply_row(row):
    for name, quat in base.items():
        bone = arm.pose.bones[name]
        bone.rotation_mode = "QUATERNION"
        bone.rotation_quaternion = quat.copy()
    for key, name in ROW_TO_BONE:
        bone = arm.pose.bones[name]
        bone.rotation_quaternion = bone.rotation_quaternion @ Quaternion((1.0, 0.0, 0.0), float(row[key]))
    bpy.context.view_layer.update()


displacements = [0.0] * len(rest)
for row in spec["cycle"]:
    apply_row(row)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    posed_mesh = evaluated.to_mesh()
    for index, vert in enumerate(posed_mesh.vertices):
        dx = vert.co.x - rest[index][0]
        dy = vert.co.y - rest[index][1]
        dz = vert.co.z - rest[index][2]
        travel = (dx * dx + dy * dy + dz * dz) ** 0.5
        if travel > displacements[index]:
            displacements[index] = travel
    evaluated.to_mesh_clear()
for name, quat in base.items():
    arm.pose.bones[name].rotation_quaternion = quat.copy()
bpy.context.view_layer.update()
stats = rig_math.motion_stats(displacements, fit["mesh_height"])
result["motion"] = {"max": round(stats["max"], 4), "mean": round(stats["mean"], 4),
                    "moved_fraction": round(stats["moved_fraction"], 4)}
verdict = rig_math.motion_verdict(stats, fit["mesh_height"])
if not verdict["ok"]:
    fail(verdict["reason"])

# --- Self-checks, then save (pose.py's discipline: a blend that fails its
# own checks is never saved as good) ---------------------------------------
mesh_names = [item.name for item in bpy.data.objects if item.type == "MESH"]
if mesh_names != [spec["mesh"]]:
    fail("rig mesh is " + ",".join(mesh_names))
armatures = [item.name for item in bpy.data.objects if item.type == "ARMATURE"]
if len(armatures) != 1:
    fail("rig has " + str(len(armatures)) + " armatures")
bone_names = [bone.name for bone in arm.data.bones]
missing = [name for name in BONE_NAMES if name not in bone_names]
if missing:
    fail("missing bones: " + ",".join(missing))
if cam.data.type != "ORTHO":
    fail("blend has no orthographic camera")

dest.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(dest))
result["ok"] = True
print("RIG_RESULT " + json.dumps(result))
