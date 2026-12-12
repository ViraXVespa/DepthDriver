"""Material maps from a picture itself: no model, no workflow.

The companions of the model-free normal map (`imaging/normal.py`): from one
sprite, a height map, a roughness map and an emissive map, all derived
deterministically from the picture's own silhouette, shading and colours —
plus a lit preview that renders the sprite under a few point lights using
the derived maps, so a person can judge the set the way an engine's 2D
lights will use it before approving it.

The approach — a full 2D material set derived from a single sprite, judged
by a multi-light preview — follows GameAssetStudio's material_maps
(https://github.com/JaySpiffy/GameAssetStudio, MIT, Copyright (c) 2026
JaySpiffy), reimplemented here from scratch in DepthDriver's idiom.

Conventions match the normal map's: every map is pixel-exact at the
picture's own size and keeps the picture's alpha. Height is the same field
the normal map is built from. Roughness is a judgement the art supports:
bright, washed-out pixels read as polished highlights (smooth, dark in the
map) and the rest stays near the matte base. Emissive is black unless the
art glows: pixels near the person's chosen colour emit it, or — with no
colour chosen — the picture's own brightest pixels emit their own colour.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from . import normal

# The lit preview's panels: (words for the log, light colour, position,
# intensity). A position is (x, y, z) in picture space — x and y as
# fractions of the picture's size measured from its centre (y down the
# picture), z toward the viewer in units of the picture's larger side.
# The intensities are priced from the positions: each is set so a flat
# front-facing surface at the picture's centre receives the same light
# from every lamp, after the distance falloff and the grazing angle are
# paid. The fill and the low light stand far outside the frame, so at
# one shared intensity they arrived too weak to read — their panels sat
# at the backdrop's own brightness and the figure vanished into it
# (issue #1235) — so they burn brighter to arrive equal.
PREVIEW_LIGHTS = (
    ("warm key from the upper left", (1.0, 0.9, 0.78), (-0.35, -0.45, 0.9), 1.0),
    ("cool fill from the right", (0.75, 0.85, 1.0), (1.35, 0.1, 0.8), 2.8),
    ("low light from below", (0.95, 0.95, 1.0), (-0.2, 1.4, 0.55), 3.7),
)
PREVIEW_BACKDROP = (26, 26, 30)
PREVIEW_GAP = 4
AMBIENT = 0.18


def _rgba(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("RGBA")).astype(np.float64)


def _grey_image(values: np.ndarray, alpha: np.ndarray) -> Image.Image:
    """A 0..1 field as a grey RGBA picture with the given alpha channel."""
    out = np.empty(values.shape + (4,), dtype=np.uint8)
    grey = np.round(np.clip(values, 0.0, 1.0) * 255.0).astype(np.uint8)
    for i in range(3):
        out[..., i] = grey
    out[..., 3] = alpha.astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def height_map(im: Image.Image, pillow: float = 1.0, relief: float = 1.0,
               alpha_min: int = 16, bevel: float | None = normal.PILLOW_BEVEL) -> Image.Image:
    """The height field behind the normal map, as a grey picture (0 where clear).

    The field is the normal map's own, bevel and all (issue #1234): the
    pillow rises over `bevel` pixels from the silhouette's edge and tops
    out flat, so a broad flat region of the picture is a plateau here, not
    a dome peaking at its centreline; a shape narrower than the bevel
    still domes whole."""
    rgba = im.convert("RGBA")
    field = normal.height_field(rgba, pillow, relief, alpha_min, bevel)
    return _grey_image(field, np.asarray(rgba)[..., 3])


def roughness_map(im: Image.Image, base: float = 0.85, gloss: float = 1.0,
                  alpha_min: int = 16) -> Image.Image:
    """Roughness from the art: matte at `base`, polished where it shows highlights.

    A highlight is a bright, washed-out pixel (bright and low in saturation):
    `gloss` says how far such a pixel's roughness falls (1 = all the way to
    mirror-smooth). Grey value is roughness itself: white is rough, black is
    polished. Clear pixels carry the base value under their clear alpha."""
    if not 0.0 <= base <= 1.0:
        raise ValueError("base roughness must be between 0 and 1")
    if gloss < 0:
        raise ValueError("gloss cannot be under 0")
    arr = _rgba(im)
    rgb = arr[..., :3] / 255.0
    bright = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    top = rgb.max(axis=-1)
    sat = np.where(top > 0, (top - rgb.min(axis=-1)) / np.maximum(top, 1e-9), 0.0)
    highlight = bright * bright * (1.0 - sat)
    rough = base * (1.0 - gloss * highlight)
    return _grey_image(rough, arr[..., 3])


def emissive_map(im: Image.Image, color=None, strength: float = 1.0,
                 threshold: float = 0.75, tolerance: float = 0.25,
                 alpha_min: int = 16) -> Image.Image:
    """What glows, as a colour picture (black where nothing glows).

    With `color` (an (r, g, b) triple, 0-255), pixels whose colour is within
    `tolerance` of it emit that colour, the closer the stronger. With no
    colour, the picture's own pixels brighter than `threshold` emit their own
    colour, ramping up to full at white. `strength` scales the emission.
    Clear pixels never emit."""
    if strength < 0:
        raise ValueError("emissive strength cannot be under 0")
    if not 0.0 <= threshold < 1.0:
        raise ValueError("emissive threshold must be between 0 and 1")
    if tolerance <= 0:
        raise ValueError("emissive tolerance must be over 0")
    arr = _rgba(im)
    rgb = arr[..., :3]
    solid = arr[..., 3] >= alpha_min
    if color is not None:
        target = np.asarray(color, dtype=np.float64)
        dist = np.sqrt(((rgb - target) ** 2).sum(axis=-1)) / (255.0 * np.sqrt(3.0))
        emit = np.clip(1.0 - dist / tolerance, 0.0, 1.0)
        out = target[None, None, :] * emit[..., None] * strength
    else:
        bright = (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]) / 255.0
        emit = np.clip((bright - threshold) / (1.0 - threshold), 0.0, 1.0)
        out = rgb * emit[..., None] * strength
    out = np.where(solid[..., None], out, 0.0)
    img = np.empty(arr.shape, dtype=np.uint8)
    img[..., :3] = np.round(np.clip(out, 0.0, 255.0)).astype(np.uint8)
    img[..., 3] = arr[..., 3].astype(np.uint8)
    return Image.fromarray(img, "RGBA")


def material_maps(im: Image.Image, *, pillow: float = 1.0,
                  relief: float = 1.0, base: float = 0.85, gloss: float = 1.0,
                  emissive_color=None, emissive_strength: float = 1.0,
                  emissive_threshold: float = 0.75,
                  alpha_min: int = 16,
                  bevel: float | None = normal.PILLOW_BEVEL) -> dict[str, Image.Image]:
    """The companion set for one picture: height, roughness and emissive maps.

    The normal map itself stays the normal-map action's own product; the
    height here is the very field that action's normals are built from, so
    the set agrees with it."""
    rgba = im.convert("RGBA")
    return {
        "height": height_map(rgba, pillow, relief, alpha_min, bevel),
        "roughness": roughness_map(rgba, base, gloss, alpha_min),
        "emissive": emissive_map(rgba, emissive_color, emissive_strength,
                                 emissive_threshold, alpha_min=alpha_min),
    }


def _lit_panel(albedo_rgba: np.ndarray, normals: np.ndarray, rough: np.ndarray,
               emissive: np.ndarray, light_rgb, pos, intensity: float = 1.0) -> np.ndarray:
    """One panel of the preview: the sprite under a single point light.

    Diffuse from the normal map, a Blinn-Phong highlight whose width and
    strength come from the roughness map, and the emissive map added as-is
    (it glows the same under every light). Everything is computed in picture
    space: x right, y down, z toward the viewer — the frame the normal map's
    own slopes are read in."""
    h, w = albedo_rgba.shape[:2]
    span = float(max(w, h))
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
    lx, ly, lz = (w / 2.0 + pos[0] * w, h / 2.0 + pos[1] * h, pos[2] * span)
    vx, vy, vz = lx - xs, ly - ys, np.full_like(xs, lz)
    dist = np.sqrt(vx * vx + vy * vy + vz * vz)
    lx_u, ly_u, lz_u = vx / dist, vy / dist, vz / dist
    atten = 1.0 / (1.0 + (dist / (0.9 * span)) ** 2)
    nx, ny, nz = normals[..., 0], normals[..., 1], normals[..., 2]
    diffuse = np.clip(nx * lx_u + ny * ly_u + nz * lz_u, 0.0, None)
    # Halfway vector toward the viewer at (0, 0, 1).
    hx, hy, hz = lx_u, ly_u, lz_u + 1.0
    hnorm = np.sqrt(hx * hx + hy * hy + hz * hz)
    ndh = np.clip((nx * hx + ny * hy + nz * hz) / hnorm, 0.0, None)
    shininess = 8.0 + (1.0 - rough) * 120.0
    spec = np.power(ndh, shininess) * (1.0 - rough)
    light = np.asarray(light_rgb, dtype=np.float64)[None, None, :] * intensity
    colour = albedo_rgba[..., :3] * (AMBIENT + light * (diffuse * atten)[..., None]) \
        + light * (spec * atten)[..., None] + emissive
    alpha = albedo_rgba[..., 3:4]
    backdrop = np.asarray(PREVIEW_BACKDROP, dtype=np.float64)[None, None, :] / 255.0
    return colour * alpha + backdrop * (1.0 - alpha)


def lit_preview(im: Image.Image, *, strength: float = 2.0, pillow: float = 1.0,
                relief: float = 1.0, base: float = 0.85, gloss: float = 1.0,
                emissive_color=None, emissive_strength: float = 1.0,
                emissive_threshold: float = 0.75,
                alpha_min: int = 16,
                bevel: float | None = normal.PILLOW_BEVEL) -> Image.Image:
    """The sprite under a few point lights, in a row of panels on a dark backdrop.

    One panel per light in PREVIEW_LIGHTS, each lit with the full derived
    set (normal, roughness, emissive). The picture a person approves the
    maps by: if the set is wrong, it looks wrong here first."""
    rgba = im.convert("RGBA")
    arr = _rgba(rgba) / 255.0
    albedo = arr.copy()
    albedo[..., 3:4] = np.where(arr[..., 3:4] * 255.0 >= alpha_min, arr[..., 3:4], 0.0)
    nmap = normal.normal_map(rgba, strength, pillow, relief, alpha_min, bevel)
    normals = np.asarray(nmap).astype(np.float64)[..., :3] / 255.0 * 2.0 - 1.0
    nlen = np.sqrt((normals ** 2).sum(axis=-1, keepdims=True))
    normals = normals / np.maximum(nlen, 1e-9)
    maps = material_maps(rgba, pillow=pillow, relief=relief,
                         base=base, gloss=gloss, emissive_color=emissive_color,
                         emissive_strength=emissive_strength,
                         emissive_threshold=emissive_threshold, alpha_min=alpha_min,
                         bevel=bevel)
    rough = np.asarray(maps["roughness"]).astype(np.float64)[..., 0] / 255.0
    emissive = np.asarray(maps["emissive"]).astype(np.float64)[..., :3] / 255.0
    panels = [_lit_panel(albedo, normals, rough, emissive, rgb, pos, intensity)
              for _, rgb, pos, intensity in PREVIEW_LIGHTS]
    h, w = albedo.shape[:2]
    strip = np.zeros((h, w * len(panels) + PREVIEW_GAP * (len(panels) - 1), 3), dtype=np.float64)
    strip[:] = np.asarray(PREVIEW_BACKDROP, dtype=np.float64)[None, None, :] / 255.0
    for i, panel in enumerate(panels):
        x = i * (w + PREVIEW_GAP)
        strip[:, x:x + w] = panel
    return Image.fromarray(np.round(np.clip(strip, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")
