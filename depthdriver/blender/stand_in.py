"""Shoot three parented blocks (body, eyes, coat) in an empty scene: the stack and each piece alone, same camera. No blend file is opened or written.

Run by depthdriver.drivers.animate: blender --background [blend] --python <this> -- <spec.json>. Not imported by DepthDriver."""
import json
import sys
from pathlib import Path

import bpy

spec = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
out = Path(spec["out"])
out.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.color_type = "OBJECT"
scene.display.shading.show_object_outline = False
scene.render.resolution_x = int(spec["size"])
scene.render.resolution_y = int(spec["size"])
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.color_depth = "8"
scene.render.dither_intensity = 0.0
scene.render.use_compositing = False
scene.render.use_sequencer = False

cam_data = bpy.data.cameras.new("Camera")
cam_data.type = "ORTHO"
cam_data.ortho_scale = float(spec["ortho_scale"])
cam = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam.location = (float(spec["cam_x"]), float(spec["cam_y"]), float(spec["cam_z"]))
cam.rotation_mode = "XYZ"
cam.rotation_euler = (float(spec["cam_rx"]), 0.0, 0.0)
scene.display.shading.light = spec["light"]
scene.render.film_transparent = spec["alpha"] == "straight"
scene.display.render_aa = "OFF" if spec["filter"] == "nearest" else "FXAA"

COLORS = {
    "body": (0.85, 0.15, 0.15, 1.0),
    "eyes": (0.15, 0.75, 0.20, 1.0),
    "coat": (0.15, 0.25, 0.85, 1.0),
}

def add_cube(name, location, scale):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.color = COLORS[name]
    mat = bpy.data.materials.new(name + "Mat")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = COLORS[name]
    emission.inputs["Strength"].default_value = 1.0
    socket = nodes.new("ShaderNodeOutputMaterial")
    links.new(emission.outputs["Emission"], socket.inputs["Surface"])
    obj.data.materials.append(mat)
    return obj

body = add_cube("body", (0.0, 0.0, 0.5), (0.8, 0.4, 1.0))
eyes = add_cube("eyes", (0.0, -0.35, 1.35), (0.28, 0.12, 0.22))
coat = add_cube("coat", (0.95, -0.1, 0.45), (0.36, 0.2, 0.55))

def parent_keep(child, parent):
    bpy.context.view_layer.update()
    world = child.matrix_world.copy()
    child.parent = parent
    child.matrix_parent_inverse = parent.matrix_world.inverted()
    child.matrix_world = world

parent_keep(eyes, body)
parent_keep(coat, body)

def set_visible(piece):
    found = False
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        show = piece is None or obj.name == piece
        obj.hide_render = not show
        if piece and obj.name == piece:
            found = True
    if piece and not found:
        raise SystemExit("missing piece " + str(piece))

def use_eevee():
    chosen = None
    for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = engine
            chosen = engine
            break
        except TypeError:
            continue
    if chosen is None:
        raise SystemExit("render background is not transparent")
    if hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = 1
        if hasattr(scene.eevee, "taa_samples"):
            scene.eevee.taa_samples = 1

def clear_enough(path):
    image = bpy.data.images.load(str(path))
    try:
        total = image.size[0] * image.size[1]
        clear = sum(1 for value in list(image.pixels)[3::4] if value < 0.01)
        return clear >= total // 10
    finally:
        image.user_clear()
        bpy.data.images.remove(image)

try:
    set_visible(spec["probe"])
except SystemExit as exc:
    print("MISSING_PIECE " + str(exc))
for obj in bpy.data.objects:
    if obj.type == "MESH":
        obj.hide_render = False

def render_to(path):
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)

written = []
base_z = 0.5
checked = False
for frame in range(int(spec["frames"])):
    body.location.z = base_z + frame * float(spec["lift"])
    bpy.context.view_layer.update()
    set_visible(None)
    dest = out / f"stack-{frame:02d}.png"
    render_to(dest)
    if not checked:
        checked = True
        if not clear_enough(dest):
            use_eevee()
            render_to(dest)
            if not clear_enough(dest):
                raise SystemExit("render background is not transparent")
    written.append(dest.name)
    for name in ("body", "eyes", "coat"):
        set_visible(name)
        dest = out / f"{name}-{frame:02d}.png"
        render_to(dest)
        written.append(dest.name)
print("STAND_RESULT " + json.dumps({"frames": written}))
