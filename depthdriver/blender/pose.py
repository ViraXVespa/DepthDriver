"""Build a block mannequin with walk bones in an empty scene and save it as the posed blend the spec names.

Run by depthdriver.drivers.animate: blender --background [blend] --python <this> -- <spec.json>. Not imported by DepthDriver."""
import json
import sys
from pathlib import Path

import bmesh
import bpy

try:
    _here = Path(__file__).resolve().parent
except NameError:  # Blender's script namespace may not carry __file__; the --python path is in argv
    _here = Path(next(arg for arg in sys.argv if arg.endswith("pose.py"))).resolve().parent
sys.path.insert(0, str(_here))
import rig_math

spec = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
dest = Path(spec["dest"])
dest.parent.mkdir(parents=True, exist_ok=True)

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

bpy.ops.object.armature_add()
arm = bpy.context.active_object
arm.name = "Armature"
bpy.ops.object.mode_set(mode="EDIT")
arm.data.edit_bones.remove(arm.data.edit_bones[0])
made = {}
for row in spec["skeleton"]:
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

mesh = bpy.data.meshes.new(spec["mesh"])
obj = bpy.data.objects.new(spec["mesh"], mesh)
scene.collection.objects.link(obj)
bm = bmesh.new()
grouped = {}

def add_box(at, size, group):
    x, y, z = at
    sx, sy, sz = size[0] / 2.0, size[1] / 2.0, size[2] / 2.0
    coords = (
        (x - sx, y - sy, z - sz), (x + sx, y - sy, z - sz),
        (x + sx, y + sy, z - sz), (x - sx, y + sy, z - sz),
        (x - sx, y - sy, z + sz), (x + sx, y - sy, z + sz),
        (x + sx, y + sy, z + sz), (x - sx, y + sy, z + sz),
    )
    verts = [bm.verts.new(co) for co in coords]
    for face in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
        bm.faces.new([verts[i] for i in face])
    if group:
        grouped.setdefault(group, []).extend(verts)

for part in spec["parts"]:
    add_box(part["at"], part["size"], part.get("group") or "")
bm.verts.ensure_lookup_table()
bm.to_mesh(mesh)
for name, verts in grouped.items():
    group = obj.vertex_groups.new(name=name)
    group.add([vert.index for vert in verts], 1.0, "REPLACE")
bm.free()
mod = obj.modifiers.new("Armature", "ARMATURE")
mod.object = arm

mat = bpy.data.materials.new("Clay")
mat.use_nodes = True
nodes = mat.node_tree.nodes
links = mat.node_tree.links
nodes.clear()
bsdf = nodes.new("ShaderNodeBsdfPrincipled")
# The posed blend wears the lit clay from rig_math — the same values
# capture.py installs over every mesh's materials when it renders
# (issue #486, Variant A), so previewing the blend shows the clip's
# clay. The capture script records why that clay replaced flat emission.
bsdf.inputs["Base Color"].default_value = (*rig_math.CLAY_COLOR, 1.0)
bsdf.inputs["Roughness"].default_value = rig_math.CLAY_ROUGHNESS
socket = nodes.new("ShaderNodeOutputMaterial")
links.new(bsdf.outputs["BSDF"], socket.inputs["Surface"])
obj.data.materials.append(mat)

meshes = [item.name for item in bpy.data.objects if item.type == "MESH"]
bones = [bone.name for bone in arm.data.bones]
if meshes != [spec["mesh"]]:
    raise SystemExit("pose mesh is " + ",".join(meshes))
missing = [name for name in spec["bones"] if name not in bones]
if missing:
    raise SystemExit("missing bones: " + ",".join(missing))
if cam.data.type != "ORTHO":
    raise SystemExit("blend has no orthographic camera")
bpy.ops.wm.save_as_mainfile(filepath=str(dest))
print("POSE_RESULT " + json.dumps({"mesh": meshes, "bones": bones}))
