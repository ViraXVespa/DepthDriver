"""Shared reads for the rig set's Blender-side scripts (DD #2708).

Run inside Blender, imported by measure_blend.py and manufacture.py —
never imported by DepthDriver. Everything here is direct measurement
of the artefact: vertex weights read from the groups, regions assigned
by a vertex's nearest bone segment, posed travel measured on the
evaluated mesh under the animate stage's authored walk rows. None of
it calls the rig stage's build-time proofs (rig_math.coverage,
rig_math.motion_verdict): those verdicts are part of the line this
corpus exists to judge instruments against, so a corpus read that
rested on them would be circular.
"""
import math

# The rig stage's skeleton (depthdriver/blender/rig_mesh.py's BONE_NAMES
# form): the walk bones plus the jaw.
BONES = ("thigh.L", "thigh.R", "shin.L", "shin.R", "foot.L", "foot.R",
         "upper_arm.L", "upper_arm.R", "jaw")

# A vertex group weight at or below this is not a weight — the standing
# definition (automatic weights leave dust-level values on vertices the
# solver never reached, and dust must not read as coverage).
WEIGHT_EPS = 1e-4

# A region is the set of vertices whose nearest bone segment is one of
# the region's bones, distances measured on the rest artefact.
REGION_BONES = {
    "head": ("jaw",),
    "arm_l": ("upper_arm.L",),
    "arm_r": ("upper_arm.R",),
    "leg_l": ("thigh.L", "shin.L", "foot.L"),
    "leg_r": ("thigh.R", "shin.R", "foot.R"),
}
BONE_REGION = {bone: region for region, bones in REGION_BONES.items() for bone in bones}

# The animate stage's walk-row keys against the bones they turn
# (rig_mesh.py's ROW_TO_BONE).
ROW_TO_BONE = (("thigh_l", "thigh.L"), ("thigh_r", "thigh.R"), ("shin_l", "shin.L"),
               ("shin_r", "shin.R"), ("foot_l", "foot.L"), ("foot_r", "foot.R"),
               ("arm_l", "upper_arm.L"), ("arm_r", "upper_arm.R"))


def segment_distance(point, head, tail):
    """Distance from a point to a bone's head-tail segment."""
    px, py, pz = point
    ax, ay, az = head
    dx, dy, dz = tail[0] - ax, tail[1] - ay, tail[2] - az
    length_sq = dx * dx + dy * dy + dz * dz
    if length_sq <= 0.0:
        t = 0.0
    else:
        t = ((px - ax) * dx + (py - ay) * dy + (pz - az) * dz) / length_sq
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    cx, cy, cz = ax + t * dx - px, ay + t * dy - py, az + t * dz - pz
    return math.sqrt(cx * cx + cy * cy + cz * cz)


def find_rig(bpy):
    """The blend's rig: (mesh object, armature object). The mesh is the
    vertex-heaviest MESH object; the armature the one its modifier or
    parent names, else the scene's only armature."""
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
    return mesh, arm


def bone_segments(arm):
    """{bone name: (head, tail)} in world space, rest pose."""
    out = {}
    for bone in arm.data.bones:
        out[bone.name] = (tuple(arm.matrix_world @ bone.head_local),
                          tuple(arm.matrix_world @ bone.tail_local))
    return out


def rest_points(mesh):
    """The mesh's vertices in world space, rest pose."""
    return [tuple(mesh.matrix_world @ vert.co) for vert in mesh.data.vertices]


def read_weights(mesh, bone_names):
    """Per-vertex {bone: weight} over the named bones only."""
    group_names = {group.index: group.name for group in mesh.vertex_groups}
    rows = []
    for vert in mesh.data.vertices:
        row = {}
        for assign in vert.groups:
            name = group_names.get(assign.group)
            if name in bone_names:
                row[name] = assign.weight
        rows.append(row)
    return rows


def nearest_bones(points, segments):
    """Each point's nearest bone segment's name, over the bones the
    segments carry that belong to a region."""
    bones = [(name, head, tail) for name, (head, tail) in segments.items()
             if name in BONE_REGION]
    out = []
    for point in points:
        best, best_d = None, None
        for name, head, tail in bones:
            d = segment_distance(point, head, tail)
            if best_d is None or d < best_d:
                best, best_d = name, d
        out.append(best)
    return out


def regions_for(points, segments):
    """Each point's region: the region of its nearest bone segment.
    A point whose nearest bone has no region (a bone outside the rig
    stage's nine) reads None."""
    return [BONE_REGION.get(name) if name else None
            for name in nearest_bones(points, segments)]
