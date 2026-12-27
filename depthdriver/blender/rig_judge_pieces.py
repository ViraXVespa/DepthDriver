"""Pieces and feet for the rig seat's measurement (DD #2709),
split out of rig_judge_measure.py (DD #2023): connected components
over the mesh's faces, and the grounding read's feet — the
vertices nearest a foot bone standing in the largest piece. Pure
reads over plain data (vertex indices, world points, bone
segments); rig_judge_measure runs this inside Blender the same
way it runs rig_judge and rig_math."""


def measure_pieces(verts, polygons, points, segments, bone_region, segment_distance):
    # Pieces: connected components over the mesh's faces. The grounding
    # reads take the feet from the largest piece — a stray joined under
    # a body is its own piece, and the feet are the body's.
    parent = list(range(verts))


    def _find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x


    for poly in polygons:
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
            if name not in bone_region:
                continue
            d = segment_distance(point, head, tail)
            if best_d is None or d < best_d:
                best, best_d = name, d
        nearest[i] = best
    foot_idx = [i for i, name in enumerate(nearest)
                if name in ("foot.L", "foot.R") and _find(i) == largest]
    return piece_size, foot_idx
