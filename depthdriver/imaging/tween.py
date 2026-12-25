"""Tweening for sprite layers (issue #864, Gap 2).

The Video B production hand-rolled this for its station moves and the
flail haft: positions lerped between keyed stations on a smoothstep
curve, the travelling layer arcing up between stations and landing on
each (the step-bob), the haft's lean following the swing's phase,
pre-rotated at one-degree steps, the strip push-in's scale eased
between two keys. This module is that machinery, generalised: one
layer sprite, a set of keyframes, and each property — position, scale,
lean — travels its own keys on its own named curve from the codebase's
easing vocabulary. A property keyed at least twice lerps between its
own keys and holds its end values outside their span; one never keyed
holds its rest value (position: the anchor's own place; scale 1; lean
0). The lean turns the layer about its anchor by PIL's rotation, the
production's own painter — a standalone rotate tool is a different gap
(#822); here rotation is only the lean's machinery.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

from .grow import EASINGS, ease

PROPERTIES = ("x", "y", "scale", "lean")
MAX_SCALE = 16.0
VISIBLE_FLOOR = 0.5  # a placement showing less than this is mostly outside
BOB_DEFAULT = 10.0  # the production's hammer-cycle bob, in pixels
MOVES = ("lerp", "bob")
_CURVES = ", ".join(EASINGS)
_PROPS = "(x, y, scale or lean)"


def _tracks(keys):
    """Validate the keyframes and split them into per-property tracks:
    {property: [(frame, value), ...]}, plus the first and last frames."""
    keys = list(keys)
    if len(keys) < 2:
        raise ValueError("a tween needs at least two keyframes — "
                         "one key is a still, not a travel")
    tracks, prev = {}, None
    for key in keys:
        raw_frame = key.get("frame")
        try:
            frame = int(raw_frame)
        except (TypeError, ValueError):
            frame = None
        if frame is None or frame != raw_frame:
            raise ValueError(f"a keyframe's frame must be a whole number "
                             f"(got {raw_frame!r})")
        props = {k: v for k, v in key.items() if k != "frame"}
        if not props:
            raise ValueError(f"the keyframe at frame {frame} names no property "
                             "— every key must move something")
        for name in props:
            if name not in PROPERTIES:
                raise ValueError(f"{name!r} is not a tween property {_PROPS}")
        if prev is not None and frame <= prev:
            if frame == prev:
                raise ValueError(f"frame {frame} is keyed twice")
            raise ValueError("keyframes must stand in frame order — "
                             f"frame {frame} comes after frame {prev}")
        prev = frame
        for name, raw in props.items():
            try:
                value = float(raw)
            except (TypeError, ValueError):
                raise ValueError(f"the {name} at frame {frame} must be a "
                                 f"number (got {raw!r})") from None
            if name == "scale" and not 0 < value <= MAX_SCALE:
                raise ValueError(f"the scale at frame {frame} is {value} — over "
                                 f"0 and at most {MAX_SCALE:g}, please")
            if name == "lean" and not -360 <= value <= 360:
                raise ValueError(f"the lean at frame {frame} is {value} degrees "
                                 "— within one full turn, -360 to 360, please")
            tracks.setdefault(name, []).append((frame, value))
    for name, track in tracks.items():
        if len(track) < 2:
            raise ValueError(f"{name} is keyed only once (frame {track[0][0]}) "
                             "— key it twice, or leave it out to hold its rest value")
    return tracks, keys[0]["frame"], keys[-1]["frame"]


def _curves(easing):
    """The easing vocabulary, resolved per property: one name for all,
    or a {property: name} mapping (unnamed properties travel smooth)."""
    if isinstance(easing, str):
        if easing not in EASINGS:
            raise ValueError(f"easing must be one of {_CURVES} (got {easing!r})")
        return {name: easing for name in PROPERTIES}
    curves = {name: "smooth" for name in PROPERTIES}
    for name, curve in dict(easing).items():
        if name not in PROPERTIES:
            raise ValueError(f"an easing names {name!r}, not a property {_PROPS}")
        if curve not in EASINGS:
            raise ValueError(f"the easing for {name} must be one of "
                             f"{_CURVES} (got {curve!r})")
        curves[name] = curve
    return curves


def _sample(track, frame, curve):
    """One property at `frame`: eased between its own keys, held outside."""
    if frame <= track[0][0]:
        return track[0][1]
    if frame >= track[-1][0]:
        return track[-1][1]
    for (f0, v0), (f1, v1) in zip(track, track[1:]):
        if f0 <= frame <= f1:
            return v0 + (v1 - v0) * ease(curve, (frame - f0) / (f1 - f0))
    return track[-1][1]  # the span checks above cover every frame


def _bob_lift(tracks, frame, bob):
    """The step-bob's lift at `frame`: -bob * sin(pi * progress) over
    each span between keyed positions, landing on every key."""
    marks = sorted({f for name in ("x", "y") for f, _v in tracks.get(name, [])})
    for f0, f1 in zip(marks, marks[1:]):
        if f0 < frame < f1:
            return -bob * math.sin(math.pi * (frame - f0) / (f1 - f0))
    return 0.0


class Tween:
    """A layer's travel, prepared once (issue #2767): the keyframes
    validated and split into tracks, the easing curves resolved, the
    layer converted and scanned for an opaque pixel. That work is a
    property of the layer and its keys — it cannot change between
    frames — so a run of frames pays it once, at the preparation,
    and each frame then only samples its properties and draws."""

    def __init__(self, layer: Image.Image, keys, *, anchor=None,
                 easing="smooth", move: str = "lerp", bob: float = BOB_DEFAULT):
        if move not in MOVES:
            raise ValueError(f"move must be one of {', '.join(MOVES)} (got {move!r})")
        if bob < 0:
            raise ValueError("the bob's height must be 0 or more pixels")
        self.tracks, _first, _last = _tracks(keys)
        self.curves = _curves(easing)
        layer = layer.convert("RGBA")
        arr = np.array(layer)
        arr[arr[..., 3] == 0] = 0  # clear pixels carry no colour
        if not (arr[..., 3] > 0).any():
            raise ValueError("the layer has no opaque pixels — nothing to tween")
        if anchor is None:
            anchor = (layer.width / 2, layer.height / 2)
        if not (0 <= anchor[0] <= layer.width and 0 <= anchor[1] <= layer.height):
            raise ValueError(f"the anchor {tuple(anchor)} is outside the layer "
                             f"({layer.width}x{layer.height})")
        self.layer = layer
        self.anchor = (float(anchor[0]), float(anchor[1]))
        self.move, self.bob = move, bob

    def frame(self, frame: int, *, base: Image.Image | None = None, size=None):
        """One frame of the prepared travel. The frame is drawn over
        `base` when one is given, else on a clear canvas of `size`;
        one of the two is required, so the frame has a stage.
        Returns (picture, report)."""
        if frame < 0:
            raise ValueError(f"frame must be 0 or later (got {frame})")
        tracks, curves, anchor = self.tracks, self.curves, self.anchor
        if base is not None:
            canvas = base.convert("RGBA")
        elif size is not None:
            canvas = Image.new("RGBA", (int(size[0]), int(size[1])))
        else:
            raise ValueError("give a base or a size, so the frame has a stage")

        def prop(name, rest):
            return _sample(tracks[name], frame, curves[name]) if name in tracks else rest

        x = prop("x", anchor[0])
        y = prop("y", anchor[1])
        scale, lean = prop("scale", 1.0), prop("lean", 0.0)
        if self.move == "bob":
            y += _bob_lift(tracks, frame, self.bob)

        img, ax, ay = self.layer, anchor[0], anchor[1]
        if scale != 1.0:
            img = img.resize((max(1, int(round(img.width * scale))),
                              max(1, int(round(img.height * scale)))),
                             Image.Resampling.NEAREST)
            ax, ay = ax * scale, ay * scale
        if lean != 0.0:
            pad = int(math.ceil(math.hypot(img.width, img.height)))
            padded = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad))
            padded.paste(img, (pad, pad))
            img = padded.rotate(lean, resample=Image.Resampling.NEAREST, expand=False,
                                center=(ax + pad, ay + pad))
            ax, ay = ax + pad, ay + pad
        stage = Image.new("RGBA", canvas.size)
        stage.paste(img, (int(round(x - ax)), int(round(y - ay))))
        canvas = Image.alpha_composite(canvas, stage)
        report = {"frame": int(frame), "at": [round(x, 1), round(y, 1)],
                  "scale": round(scale, 4), "lean": round(lean, 2),
                  "anchor": [anchor[0], anchor[1]],
                  "size": list(canvas.size)}
        return canvas, report


def prepare_tween(layer: Image.Image, keys, *, anchor=None, easing="smooth",
                  move: str = "lerp", bob: float = BOB_DEFAULT) -> Tween:
    """Prepare a layer's travel once, for a run of frames: the
    frame-invariant half of `tween_frame`, paid once instead of
    per frame (issue #2767). Draw the frames with the returned
    Tween's `frame`."""
    return Tween(layer, keys, anchor=anchor, easing=easing, move=move, bob=bob)


def placement_warnings(layer: Image.Image, keys, size, *, anchor=None,
                       easing="smooth", move: str = "lerp",
                       bob: float = BOB_DEFAULT):
    """The position keys whose placed layer falls mostly outside a
    frame of `size`: one warning per such key, naming the visible
    fraction and the placed box (issue #2559). The placement is the
    key's own: x and y sampled at the key's frame — the bob lands on
    its keys, so it moves none of them — the layer's box scaled by
    the key's scale and set down where the anchor lands, exactly as
    `Tween.frame` draws it; the lean is not unfolded into the box,
    the box being the layer's own, as the frame's edge cuts it. An
    authored off-frame placement is a legitimate shot: this names
    its consequence at the surface where it is authored, in the
    op's result — it changes no default and refuses nothing."""
    travel = prepare_tween(layer, keys, anchor=anchor, easing=easing,
                           move=move, bob=bob)
    tracks, curves = travel.tracks, travel.curves
    ax, ay = travel.anchor
    fw, fh = int(size[0]), int(size[1])

    def prop(name, rest, frame):
        return _sample(tracks[name], frame, curves[name]) if name in tracks else rest

    keyed = sorted({f for name in ("x", "y") for f, _v in tracks.get(name, [])})
    warnings = []
    for frame in keyed:
        scale = prop("scale", 1.0, frame)
        w = max(1, int(round(travel.layer.width * scale)))
        h = max(1, int(round(travel.layer.height * scale)))
        left = int(round(prop("x", ax, frame) - ax * scale))
        top = int(round(prop("y", ay, frame) - ay * scale))
        shown_w = max(0, min(left + w, fw) - max(left, 0))
        shown_h = max(0, min(top + h, fh) - max(top, 0))
        visible = (shown_w * shown_h) / (w * h)
        if visible < VISIBLE_FLOOR:
            warnings.append(
                f"frame {frame}: the position key shows {visible:.0%} of the "
                f"layer — its box stands at ({left}, {top}) to "
                f"({left + w}, {top + h}) against the {fw}x{fh} frame, so "
                f"most of it falls outside")
    return warnings


def tween_frame(layer: Image.Image, keys, frame: int, *, anchor=None,
                easing="smooth", move: str = "lerp", bob: float = BOB_DEFAULT,
                base: Image.Image | None = None, size=None):
    """One frame of `layer` travelling its keyframes. Each key is a
    mapping with a `frame` and any of x, y, scale, lean; x and y say
    where the layer's `anchor` (a point of the layer, default its
    centre) stands on the frame. In `bob` move the layer also arcs up
    between keyed positions, rising `bob` pixels at each span's middle
    and landing on every key. The frame is drawn over `base` when one
    is given, else on a clear canvas of `size`; one of the two is
    required, so the frame has a stage. Returns (picture, report).
    A run of frames prepares once instead — see `prepare_tween`."""
    travel = prepare_tween(layer, keys, anchor=anchor, easing=easing,
                           move=move, bob=bob)
    return travel.frame(frame, base=base, size=size)
