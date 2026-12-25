"""Layered frame-sequence assembly (issue #864, Gap 4).

The Video B production's animation builder was a layer painter:
plate, pose, held pieces and effects pasted in stack order onto
every frame, the pieces placed by hand-kept tables. This module is
that composition core, generalised — and it carries the
production's second lesson (audit addition A): attachment points
are layer data. A layer may declare named anchors, and may attach
one of its anchors to another layer's. An attachment with no
placement of its own places the layer — the piece follows its
partner every frame, as the chain should have followed the haft's
end. An attachment stated beside a placement is a check, and the
report names every frame where the two anchors sit further apart
than the tolerance: a mid-part attachment as a number, not a
ruined finale.
"""
import math
import tempfile
from bisect import bisect_right
from pathlib import Path

from PIL import Image

FITS = ("clip", "strict")
TOLERANCE = 1.0  # px; anchors within this of each other count as met
# The one-shot form holds every distinct layer picture and every
# assembled frame in memory at once; past this estimate of that hold
# the op refuses before the load begins (issue #2535) instead of
# dying under it, silently, server and all.
MAX_ONE_SHOT_BYTES = 1 << 30  # 1 GiB of decoded pictures, held at once


def spec_load(picture_sizes, frames: int, size) -> int:
    """The decoded bytes a one-shot assembly holds at once, estimated
    from the spec's own declarations: every distinct picture the spec
    names (a layer's single picture counts once, however many frames
    it spans) plus one canvas per assembled frame. `picture_sizes` is
    one (w, h) per distinct picture; `size` is the canvas (w, h)."""
    return (sum(w * h * 4 for w, h in picture_sizes)
            + frames * size[0] * size[1] * 4)


def _point(raw, what: str) -> tuple[float, float]:
    try:
        return (float(raw[0]), float(raw[1]))
    except (TypeError, ValueError, IndexError):
        raise ValueError(f"{what} must be an (x, y) point (got {raw!r})") from None


def _pictures(layer: dict, frames: int, name: str) -> list[Image.Image]:
    """The layer's picture at every frame (one picture for all
    frames, or a list of one per frame; all share one size)."""
    pic = layer.get("image")
    pics = list(pic) if isinstance(pic, (list, tuple)) else [pic]
    if not pics or any(not isinstance(p, Image.Image) for p in pics):
        raise ValueError(f"layer {name!r} has no picture — give an image, or a list of images, one per frame")
    if len(pics) not in (1, frames):
        raise ValueError(f"layer {name!r} has {len(pics)} pictures for {frames} frames — one picture, or one per frame")
    pics = [p.convert("RGBA") for p in pics]
    size = pics[0].size
    for i, p in enumerate(pics):
        if p.size != size:
            raise ValueError(f"layer {name!r} changes size at frame {i} "
                             f"({p.width}x{p.height}, was {size[0]}x{size[1]}) "
                             "— one layer keeps one size")
    return pics * frames if len(pics) == 1 else pics


def _placement(layer: dict, name: str):
    """The layer's stated place: frame -> point or None."""
    at = layer.get("at")
    if at is None:
        return lambda f: None
    if not isinstance(at, dict):
        point = _point(at, f"layer {name!r}'s placement")
        return lambda f: point
    table = {}
    for raw_f, raw_p in at.items():
        try:
            f = int(raw_f)
        except (TypeError, ValueError):
            f = -1
        if f < 0:
            raise ValueError(f"layer {name!r} has a placement keyed by {raw_f!r} — frames are whole numbers from 0")
        table[f] = _point(raw_p, f"layer {name!r}'s placement at frame {f}")
    if not table:
        raise ValueError(f"layer {name!r}'s placement table is empty")
    keys = sorted(table)
    return lambda f: table[keys[max(0, bisect_right(keys, f) - 1)]]


def assemble_frames(layers, frames: int, *, size=None, fit: str = "clip",
                    tolerance: float = TOLERANCE):
    """Composite `layers` (bottom first) into `frames` frames. A layer
    is a mapping: `name`; `image` (one picture, or one per frame);
    `at` (the canvas point its `anchor` stands at — one point, or a
    table keyed by frame); `anchor` (the layer point `at` places,
    default its top-left corner); `anchors` (named points, for
    attachments); `attach` ({to, mine, theirs}: this layer's anchor
    `mine` meets layer `to`'s anchor `theirs` — placing this layer
    when it states no place, checked against its place when it
    does). The canvas is `size`, else the bottom layer's size."""
    if fit not in FITS:
        raise ValueError(f"fit must be one of {', '.join(FITS)} (got {fit!r})")
    if frames < 1:
        raise ValueError("an assembly needs at least 1 frame")
    if tolerance < 0:
        raise ValueError("the attachment tolerance must be 0 or more pixels")
    layers = list(layers)
    if not layers:
        raise ValueError("the layer stack is empty — nothing to assemble")

    stack, seen = [], {}
    for layer in layers:
        name = str(layer.get("name") or "")
        if not name:
            raise ValueError("every layer needs a name")
        if name in seen:
            raise ValueError(f"two layers are named {name!r} — names must differ")
        pics = _pictures(layer, frames, name)
        anchors = {}
        for aname, raw in (layer.get("anchors") or {}).items():
            p = _point(raw, f"layer {name!r}'s anchor {aname!r}")
            if not (0 <= p[0] <= pics[0].width and 0 <= p[1] <= pics[0].height):
                raise ValueError(f"layer {name!r}'s anchor {aname!r} at {p} is outside the layer")
            anchors[str(aname)] = p
        seen[name] = len(stack)
        stack.append({"name": name, "pics": pics, "place": _placement(layer, name),
                      "anchor": _point(layer.get("anchor", (0, 0)),
                                       f"layer {name!r}'s anchor"),
                      "anchors": anchors, "attach": layer.get("attach")})
    if size is None:
        size = stack[0]["pics"][0].size
    size = (int(size[0]), int(size[1]))

    att_rows: list[dict] = []
    for i, e in enumerate(stack):
        att = e["attach"]
        if att is None:
            continue
        to, mine, theirs = att.get("to"), att.get("mine"), att.get("theirs")
        if not (to and mine and theirs):
            raise ValueError(f"layer {e['name']!r}'s attachment must name to, mine and theirs")
        if to not in seen or seen[to] >= i:
            raise ValueError(f"layer {e['name']!r} attaches to {to!r} — the target must be a layer lower in the stack")
        target = stack[seen[to]]
        for anchor_name, holder in ((theirs, target), (mine, e)):
            if anchor_name not in holder["anchors"]:
                raise ValueError(f"layer {holder['name']!r} does not declare the anchor {anchor_name!r}")
        e["attach"] = {"layer": e["name"], "to": to, "mine": mine,
                       "theirs": theirs, "target": target, "resolved": 0,
                       "checked": 0, "worst_gap": 0.0, "worst_frame": None}
        att_rows.append(e["attach"])

    problems: list[str] = []
    out_frames: list[Image.Image] = []
    for f in range(frames):
        canvas = Image.new("RGBA", size)
        fresh = True  # nothing drawn yet: the canvas is still clear
        tops: dict[str, tuple[float, float]] = {}
        for e in stack:
            pic, stated, att = e["pics"][f], e["place"](f), e["attach"]
            meet = mp = None
            if att is not None:
                tx, ty = tops[att["to"]]
                tp = att["target"]["anchors"][att["theirs"]]
                mp = e["anchors"][att["mine"]]
                meet = (tx + tp[0], ty + tp[1])
            if stated is not None:
                top = (stated[0] - e["anchor"][0], stated[1] - e["anchor"][1])
            elif att is not None:
                top = (meet[0] - mp[0], meet[1] - mp[1])
                att["resolved"] += 1
            else:
                top = (0.0, 0.0)
            if att is not None and stated is not None:
                gap = math.hypot(top[0] + mp[0] - meet[0],
                                 top[1] + mp[1] - meet[1])
                att["checked"] += 1
                if gap > att["worst_gap"]:
                    att["worst_gap"], att["worst_frame"] = round(gap, 2), f
                if gap > tolerance:
                    problems.append(f"frame {f}: the {e['name']}'s {att['mine']} sits {gap:.1f} px from the {att['to']}'s {att['theirs']} it attaches to (tolerance {tolerance:g}) — a mid-part attachment")
            tops[e["name"]] = top
            x, y = int(round(top[0])), int(round(top[1]))
            if fit == "strict" and not (0 <= x and 0 <= y and x + pic.width <= size[0] and y + pic.height <= size[1]):
                raise ValueError(f"layer {e['name']!r} at frame {f} reaches past the {size[0]}x{size[1]} canvas — fit strict refuses it")
            if pic.size == size and x == 0 and y == 0:
                # The picture covers the canvas at its corner, so the
                # stage and its composite are the picture itself: over
                # a still-clear canvas, its own copy; over what stands,
                # one composite. The native leg's ordinary case — one
                # full-frame layer — pays neither a stage buffer nor a
                # composite for an identity placement (issue #2767).
                canvas = pic.copy() if fresh else Image.alpha_composite(canvas, pic)
            else:
                stage = Image.new("RGBA", size)
                stage.paste(pic, (x, y))
                canvas = Image.alpha_composite(canvas, stage)
            fresh = False
        out_frames.append(canvas)

    for a in att_rows:
        a.pop("target")
    report = {"frames": frames, "size": list(size),
              "layers": [e["name"] for e in stack], "attachments": att_rows,
              "problems": problems, "ok": not problems,
              "message": f"assembled {frames} frames of {size[0]}x{size[1]} from {len(stack)} layers; "
                         + (f"{len(problems)} attachment problems" if problems else "every attachment holds")}
    return out_frames, report


def encode_clip(frames, out, *, fps: int = 12) -> dict:
    """Encode frames to an H.264 MP4 through the clip tools' own
    path (their codec settings and probe read). The frames stream
    to ffmpeg as raw pixels over its stdin — no PNG temp round-trip
    between the assembly and the encode (issue #2767)."""
    import subprocess

    from depthdriver.clip import ClipError, ffmpeg_path
    from depthdriver.clip.edit import H264, frame_count, info

    if not frames:
        raise ValueError("there are no frames to encode")
    if fps < 1:
        raise ValueError("fps must be at least 1")
    frames = [frame.convert("RGBA") for frame in frames]
    size = frames[0].size
    for i, frame in enumerate(frames):
        if frame.size != size:
            raise ValueError(f"frame {i} is {frame.width}x{frame.height}, not the "
                             f"{size[0]}x{size[1]} of the frames before it — one clip keeps one size")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    args = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", str(fps), "-f", "rawvideo", "-pix_fmt", "rgba",
            "-s", f"{size[0]}x{size[1]}", "-i", "-",
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", *H264, str(out)]
    with tempfile.TemporaryFile() as errlog:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=errlog)
        try:
            for frame in frames:
                proc.stdin.write(frame.tobytes())
        except BrokenPipeError:
            pass  # ffmpeg has already gone; its own message names why
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        if proc.wait() != 0:
            errlog.seek(0)
            lines = errlog.read().decode("utf-8", "replace").strip().splitlines()
            raise ClipError(f"ffmpeg failed: {(lines or ['no message'])[-1]}")
    inf, got = info(out), frame_count(out)
    if got != len(frames):
        raise ClipError(f"the encoded clip holds {got} frames, not the {len(frames)} that were assembled")
    return {"clip": str(out), "frames": got, "fps": fps,
            "size": [inf["w"], inf["h"]], "seconds": round(inf["sec"], 3)}
