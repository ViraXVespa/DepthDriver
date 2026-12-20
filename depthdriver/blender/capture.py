"""Render a walk (or rest) clip from a posed blend copy: orthographic camera orbit per facing, lit clay, transparent film. The blend is not saved.

Run by depthdriver.drivers.animate: blender --background [blend] --python <this> -- <spec.json>. Not imported by DepthDriver."""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector

try:
    _here = Path(__file__).resolve().parent
except NameError:  # Blender's script namespace may not carry __file__; the --python path is in argv
    _here = Path(next(arg for arg in sys.argv if arg.endswith("capture.py"))).resolve().parent
sys.path.insert(0, str(_here))
import rig_math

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
# The jaw is an optional channel, not one of the needed bones: a talk
# clip's rows carry a `mouth` openness the jaw bone follows (issue
# #2545), and a blend with no jaw simply leaves the channel unfed —
# the result line says which, so the caller names it in its report.
jaw = arm.pose.bones.get("jaw") if arm is not None else None
jaw_base = jaw.rotation_quaternion.copy() if jaw is not None else None
jaw_drop = float(spec.get("jaw_drop") or 0.5)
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

def capture_clay():
    # Lit clay (issue #486, Variant A): a Principled clay in the old emission
    # clay's colour, lit by the key sun below, so surfaces separate by
    # brightness and depth stays legible in the render. The flat emission
    # clay it replaced left front-facing motion unreadable (~0.17% finished
    # frame difference; the lit render measures ~2.70% at peak). The colour
    # and roughness are rig_math's, shared with pose.py's blend clay.
    mat = bpy.data.materials.new("Clay")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*rig_math.CLAY_COLOR, 1.0)
    bsdf.inputs["Roughness"].default_value = rig_math.CLAY_ROUGHNESS
    socket = nodes.new("ShaderNodeOutputMaterial")
    links.new(bsdf.outputs["BSDF"], socket.inputs["Surface"])
    return mat

clay = None
for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue
    if clay is None:
        clay = capture_clay()
    obj.data.materials.clear()
    obj.data.materials.append(clay)
# Raking key light from the front-top-side + soft world ambient (issue #486,
# Variant A, parameters as prototyped): limbs read by brightness as they
# rotate toward and away from the light, not by silhouette alone.
world = scene.world
if world is None:
    world = bpy.data.worlds.new("World")
    scene.world = world
world.use_nodes = True
_bg = world.node_tree.nodes.get("Background")
if _bg is not None:
    _bg.inputs[0].default_value = (0.45, 0.45, 0.48, 1.0)
    _bg.inputs[1].default_value = 0.35
_sun_data = bpy.data.lights.new("KeySun", "SUN")
_sun_data.energy = 3.0
try:
    _sun_data.use_shadow = True
except Exception:
    pass
_sun = bpy.data.objects.new("KeySun", _sun_data)
scene.collection.objects.link(_sun)
_sun.rotation_mode = "QUATERNION"
_sun.rotation_quaternion = Vector((-0.30, 0.72, -0.62)).normalized().to_track_quat("-Z", "Y")
target_z = float(spec.get("target_z", 0.983))
distance = float(spec.get("distance", 6.0))

def place(yaw_deg):
    yaw = yaw_deg * 3.141592653589793 / 180.0
    loc = Vector((__import__("math").sin(yaw) * distance, __import__("math").cos(yaw) * distance, target_z))
    cam.location = loc
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = (Vector((0.0, 0.0, target_z)) - loc).to_track_quat("-Z", "Y")

def apply(row):
    if jaw is not None and "mouth" in row:
        jaw.rotation_mode = "QUATERNION"
        jaw.rotation_quaternion = jaw_base.copy() @ Quaternion((1.0, 0.0, 0.0), float(row["mouth"]) * jaw_drop)
    if not base:
        bpy.context.view_layer.update()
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
print("WALK_RESULT " + json.dumps({"frames": written, "jaw": jaw is not None}))
