"""Render a walk (or rest) clip from a posed blend copy: orthographic camera orbit per facing, flat clay, transparent film. The blend is not saved.

Run by depthdriver.drivers.animate: blender --background [blend] --python <this> -- <spec.json>. Not imported by DepthDriver."""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector

spec = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
out = Path(spec["out"])
out.mkdir(parents=True, exist_ok=True)
arms = [obj for obj in bpy.data.objects if obj.type == "ARMATURE"]
named = spec.get("armature")
arm = None
if named:
    arm = bpy.data.objects.get(str(named))
    if arm is None or arm.type != "ARMATURE":
        raise SystemExit("blend has no armature " + str(named))
elif len(arms) == 1:
    arm = arms[0]
elif arms and not spec.get("rest"):
    raise SystemExit("blend has more than one armature")
cam = bpy.data.objects.get("Camera")
if cam is None or cam.data.type != "ORTHO":
    raise SystemExit("blend has no orthographic camera")
needed = spec.get("bones")
if not isinstance(needed, list) or not needed:
    raise SystemExit("walk bones are missing")
missing = needed if arm is None else [name for name in needed if name not in arm.pose.bones]
if missing and not spec.get("rest"):
    if arm is None:
        raise SystemExit("blend has no armature")
    raise SystemExit("missing bones: " + ",".join(missing))
base = {}
if arm is not None and not missing:
    for name in needed:
        base[name] = arm.pose.bones[name].rotation_quaternion.copy()
scene = bpy.context.scene
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.resolution_x = int(spec["size"])
scene.render.resolution_y = int(spec["size"])
scene.render.resolution_percentage = 100
piece = spec.get("piece")
if piece:
    found = False
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        show = obj.name == piece
        obj.hide_render = not show
        if show:
            found = True
    if not found:
        raise SystemExit("missing piece " + str(piece))

def uses_emission(mat):
    if mat is None or mat.node_tree is None:
        return False
    return any(node.type == "EMISSION" for node in mat.node_tree.nodes)

def capture_clay():
    mat = bpy.data.materials.new("Clay")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (0.72, 0.64, 0.55, 1.0)
    emission.inputs["Strength"].default_value = 1.0
    socket = nodes.new("ShaderNodeOutputMaterial")
    links.new(emission.outputs["Emission"], socket.inputs["Surface"])
    return mat

clay = None
for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue
    slots = list(obj.material_slots)
    if slots and all(uses_emission(slot.material) for slot in slots):
        continue
    if clay is None:
        clay = capture_clay()
    obj.data.materials.clear()
    obj.data.materials.append(clay)
target_z = float(spec.get("target_z", 0.983))
distance = float(spec.get("distance", 6.0))

def place(yaw_deg):
    yaw = yaw_deg * 3.141592653589793 / 180.0
    loc = Vector((__import__("math").sin(yaw) * distance, __import__("math").cos(yaw) * distance, target_z))
    cam.location = loc
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = (Vector((0.0, 0.0, target_z)) - loc).to_track_quat("-Z", "Y")

def apply(row):
    if not base:
        return
    for name, quat in base.items():
        arm.pose.bones[name].rotation_mode = "QUATERNION"
        arm.pose.bones[name].rotation_quaternion = quat.copy()
    def add(name, angle):
        bone = arm.pose.bones[name]
        bone.rotation_quaternion = bone.rotation_quaternion @ Quaternion((1.0, 0.0, 0.0), angle)
    add("thigh.L", row["thigh_l"])
    add("thigh.R", row["thigh_r"])
    add("shin.L", row["shin_l"])
    add("shin.R", row["shin_r"])
    add("upper_arm.L", row["arm_l"])
    add("upper_arm.R", row["arm_r"])
    add("foot.L", row["foot_l"])
    add("foot.R", row["foot_r"])
    bpy.context.view_layer.update()

written = []
for facing in spec["cameras"]:
    place(int(spec["yaws"][facing]))
    for row in spec["cycle"]:
        apply(row)
        dest = out / f"{facing}-{int(row['frame']):02d}.png"
        scene.render.filepath = str(dest)
        bpy.ops.render.render(write_still=True)
        written.append(dest.name)
print("WALK_RESULT " + json.dumps({"frames": written}))
