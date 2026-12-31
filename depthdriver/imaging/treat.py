"""Deterministic treatments: the post half of the treatment system
(issue #2550), applied exactly.

A treatment of post nature is a pure function of (picture, kind,
strength, seed): the same frame treated twice under the same
treatment is byte-identical, and nothing outside the treatment's own
terms moves — the alpha channel is carried untouched, and a strength
of zero returns the picture unchanged. That purity is the point of
the split (style/treatments.py): what can be computed exactly is
never asked of a model.

The kinds and their terms:

- ``blur`` — a Gaussian blur whose radius grows with strength.
- ``chromatic-aberration`` — the red channel scaled a breath outward
  from the centre and the blue a breath inward, the offset growing
  with strength: colour fringing at the edges, the centre steady.
- ``glitch`` — seeded horizontal slice displacement: a number of
  bands growing with strength, each rolled sideways by a seeded
  amount, some bands rolling the red channel further.
- ``block-glitch`` — seeded block corruption (issue #2718): the
  frame is cut into blocks, and a seeded share of them — growing
  with strength — is destroyed, each either displaced (another
  block's content takes its place) or flattened (its own mean
  takes its place). The corruption works on whole blocks, never
  per channel, so a monochrome frame stays monochrome; what a
  block held is unrecoverable, which is the grammar the slice
  form cannot speak.
- ``posterise`` — each channel quantised to a count of levels
  that shrinks as strength grows, down to two at full strength.
- ``sketch`` — the pencil register (issue #3084): the picture's
  luminance colour-dodged against its own inverted, blurred
  luminance, so line work darkens where the tones turn and flat
  fields stand as paper; mixed in by strength and multiplied by
  the paper tint its look names (the monochrome form — unnamed
  is untinted paper).
- ``negative`` — the frame inverted, mixed in by strength: at
  full strength every value stands at its complement.
- ``rotate`` — the finished frame turned by the row's `degrees`,
  clockwise (the imaging suite's own convention, performed by
  imaging.crop.rotate, the file-level op's primitive): the one
  kind that reads no strength, because a turn has no mix — a
  strength of zero's analogue is a turn of zero degrees, which
  likewise returns the picture unchanged. The frame's canvas is
  held at non-right angles, the corners the turn exposes standing
  transparent (black where the picture is flattened); a right
  angle is the primitive's exact transpose, no pixel blended or
  invented, and the frame's sides swap. It
  stands last in the vocabulary's order (style/treatments.py):
  the turn is of the finished frame, after every kind that
  treats the picture's content.
- ``vignette`` — a radial darkening that starts past the frame's
  middle and deepens with strength; the centre is untouched.
- ``color-grade`` — a tint multiplied over the whole frame, mixed in
  by strength (the kit's night-is-a-grade shape: a tone over
  everything, never a repaint). The tint is named from
  style/treatments.py's GRADE_TINTS; unnamed is `cool`.
- ``monochrome`` — the frame's luminance, mixed in by strength,
  tinted when a tint is named.
- ``grain`` — seeded monochrome noise, its amplitude growing with
  strength.

Seeded kinds take their seed from the caller: the `treat` op's
--seed for a still (default 0, so a repeated call repeats exactly),
and the film leg's per-treatment seed plus the frame's index for a
clip — so a clip's grain and glitch *move* from frame to frame while
every static kind holds identical, and re-treating the same clip
reproduces the same treated clip.

``treat_clip`` is the film leg's form: a clip's frames are decoded
in order (passthrough sync, so a frame's index is the decoder's own
count — the seqextract lesson in clip/edit.py), treated in order,
and re-encoded in the clip tools' standing H.264 form at the
source's own frame rate, its soundtrack stream-copied across. The
frame count is verified against the decode before the treated file
takes the take's place; a clip that cannot be treated raises, in
plain words, rather than standing untreated under a treated name.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from depthdriver.style.treatments import DEFAULT_TINT, GRADE_TINTS

POST_KINDS = ("blur", "chromatic-aberration", "glitch", "block-glitch",
              "vignette", "color-grade", "monochrome", "posterise",
              "sketch", "negative", "grain", "rotate")


def _check(kind: str, strength: float) -> None:
    if kind not in POST_KINDS:
        raise ValueError(f"there is no post treatment called {kind!r} — "
                         f"the post kinds are: {', '.join(POST_KINDS)}")
    if kind == "rotate":
        return
    if not 0.0 <= float(strength) <= 1.0:
        raise ValueError(f"a treatment's strength is 0 to 1, not {strength!r}")


def _tint(look: str) -> tuple[float, float, float]:
    name = str(look or "").strip().lower() or DEFAULT_TINT
    if name not in GRADE_TINTS:
        raise ValueError(f"there is no grade tint called {name!r} — "
                         f"the tints are: {', '.join(GRADE_TINTS)}")
    return GRADE_TINTS[name]


def _aberration(rgb: Image.Image, strength: float) -> Image.Image:
    w, h = rgb.size
    e = strength * 0.03
    if e <= 0:
        return rgb

    def scaled(channel: Image.Image, factor: float) -> Image.Image:
        nw, nh = max(1, round(w * factor)), max(1, round(h * factor))
        resized = channel.resize((nw, nh), Image.BICUBIC)
        if factor >= 1:
            x, y = (nw - w) // 2, (nh - h) // 2
            return resized.crop((x, y, x + w, y + h))
        canvas = Image.new("L", (w, h), 0)
        canvas.paste(resized, ((w - nw) // 2, (h - nh) // 2))
        return canvas

    r, g, b = rgb.split()
    return Image.merge("RGB", (scaled(r, 1 + e), g, scaled(b, 1 - e)))


def _glitch(arr: np.ndarray, strength: float, seed: int) -> np.ndarray:
    h, w, _ = arr.shape
    rng = np.random.default_rng(seed)
    out = arr.copy()
    bands = 1 + int(strength * 10)
    max_dx = max(1, int(w * 0.08 * strength))
    for _ in range(bands):
        y = int(rng.integers(0, h))
        bh = int(rng.integers(1, max(2, int(h * 0.06)) + 1))
        dx = int(rng.integers(-max_dx, max_dx + 1))
        if dx == 0:
            continue
        out[y:y + bh] = np.roll(out[y:y + bh], dx, axis=1)
        if rng.random() < 0.5:
            out[y:y + bh, :, 0] = np.roll(out[y:y + bh, :, 0], dx, axis=1)
    return out


def _block_glitch(arr: np.ndarray, strength: float, seed: int) -> np.ndarray:
    h, w, _ = arr.shape
    rng = np.random.default_rng(seed)
    out = arr.copy()
    bs = max(4, min(h, w) // 8)
    blocks = [(y, x) for y in range(0, h, bs) for x in range(0, w, bs)]
    for y, x in blocks:
        if rng.random() >= strength:
            continue
        hh, ww = min(bs, h - y), min(bs, w - x)
        if rng.random() < 0.5:
            # Displaced: another block's content takes this block's
            # place — the block's own content is gone, not shifted.
            sy, sx = blocks[int(rng.integers(0, len(blocks)))]
            src = arr[sy:sy + hh, sx:sx + ww]
            out[y:y + src.shape[0], x:x + src.shape[1]] = src
        else:
            # Flattened: the block's own mean takes its place.
            out[y:y + hh, x:x + ww] = arr[y:y + hh, x:x + ww].mean(axis=(0, 1))
    return out


def _sketch(rgb: Image.Image, strength: float, look: str) -> np.ndarray:
    grey = rgb.convert("L")
    w, h = grey.size
    blurred = Image.eval(grey, lambda v: 255 - v).filter(
        ImageFilter.GaussianBlur(radius=max(1.0, min(w, h) / 64.0)))
    tone = np.asarray(grey).astype(np.float32)
    shade = np.asarray(blurred).astype(np.float32)
    paper = np.clip(tone * 255.0 / np.maximum(255.0 - shade, 1.0), 0.0, 255.0)
    tint = np.array(_tint(look) if str(look or "").strip() else (1.0, 1.0, 1.0),
                    dtype=np.float32)
    out = np.asarray(rgb).astype(np.float32)
    return out * (1.0 - strength) + (paper[..., None] * tint) * strength


def _posterise(arr: np.ndarray, strength: float) -> np.ndarray:
    levels = max(2, int(round(256 * (1.0 - strength) ** 2)))
    return np.floor(arr / 255.0 * (levels - 1) + 0.5) / (levels - 1) * 255.0


def _vignette(arr: np.ndarray, strength: float) -> np.ndarray:
    h, w, _ = arr.shape
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.sqrt(((xx - (w - 1) / 2) / (w / 2)) ** 2 +
                ((yy - (h - 1) / 2) / (h / 2)) ** 2)
    fall = np.clip((d - 0.55) / 0.85, 0.0, 1.0) ** 1.5
    return arr * (1.0 - strength * 0.8 * fall)[..., None]


def treat_rgb(arr: np.ndarray, kind: str, strength: float = 1.0, *,
              seed: int = 0, look: str = "", degrees: float = 0.0) -> np.ndarray:
    """One RGB frame (float or uint8 array) under one post treatment.
    A rotate reads `degrees` in strength's place (see the module
    note): its strength is not consulted."""
    _check(kind, strength)
    if kind == "rotate":
        if float(degrees) % 360.0 == 0.0:
            return arr
        from depthdriver.imaging import crop as crop_mod

        im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        turned = crop_mod.rotate(im, float(degrees), method="bicubic",
                                 canvas="keep", bg=(0, 0, 0))
        return np.asarray(turned.convert("RGB")).astype(np.float32)
    strength = float(strength)
    if strength == 0.0:
        return arr
    if kind in ("blur", "chromatic-aberration", "sketch"):
        im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        if kind == "blur":
            im = im.filter(ImageFilter.GaussianBlur(radius=strength * 6.0))
        elif kind == "chromatic-aberration":
            im = _aberration(im, strength)
        else:
            return _sketch(im, strength, look)
        return np.asarray(im).astype(np.float32)
    out = arr.astype(np.float32)
    if kind == "glitch":
        out = _glitch(out, strength, seed)
    elif kind == "block-glitch":
        out = _block_glitch(out, strength, seed)
    elif kind == "posterise":
        out = _posterise(out, strength)
    elif kind == "negative":
        out = out * (1.0 - strength) + (255.0 - out) * strength
    elif kind == "vignette":
        out = _vignette(out, strength)
    elif kind == "color-grade":
        tint = np.array(_tint(look), dtype=np.float32)
        out = out * (1.0 - strength) + (out * tint) * strength
    elif kind == "monochrome":
        lum = out @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        tint = np.array(_tint(look) if str(look or "").strip() else (1.0, 1.0, 1.0),
                        dtype=np.float32)
        out = out * (1.0 - strength) + (lum[..., None] * tint) * strength
    elif kind == "grain":
        rng = np.random.default_rng(seed)
        noise = rng.normal(0.0, strength * 30.0, out.shape[:2])[..., None]
        out = out + noise
    return out


def treat_image(im: Image.Image, kind: str, strength: float = 1.0, *,
                seed: int = 0, look: str = "", degrees: float = 0.0) -> Image.Image:
    """One picture under one post treatment: RGB treated, alpha
    carried untouched, the picture's own mode restored. A rotate
    reads `degrees` in strength's place, and is the one kind whose
    geometry moves the alpha with the picture — a turn that left
    the alpha standing would tear the picture from its own
    outline."""
    _check(kind, strength)
    if kind == "rotate":
        if float(degrees) % 360.0 == 0.0:
            return im
        from depthdriver.imaging import crop as crop_mod

        turned = crop_mod.rotate(im.convert("RGBA"), float(degrees),
                                 method="bicubic", canvas="keep")
        return turned.convert("RGB") if im.mode == "RGB" else turned
    rgba = im.convert("RGBA")
    arr = np.asarray(rgba).astype(np.float32)
    treated = treat_rgb(arr[..., :3], kind, strength, seed=seed, look=look,
                        degrees=degrees)
    out = np.dstack([np.clip(treated, 0, 255), arr[..., 3]]).astype(np.uint8)
    treated_im = Image.fromarray(out, "RGBA")
    return treated_im.convert("RGB") if im.mode == "RGB" else treated_im


def apply_treatments(im: Image.Image, treatments: list[dict],
                     frame_index: int = 0) -> Image.Image:
    """One picture under a resolved treatment list, in the list's
    order (style/treatments.py's fixed application order): each
    treatment's seed advanced by the frame's index, so a sequence's
    seeded kinds move and its static kinds hold."""
    out = im
    for t in treatments:
        if str(t["kind"]) == "rotate":
            out = treat_image(out, "rotate",
                              seed=int(t.get("seed") or 0) + frame_index,
                              degrees=float(t.get("degrees") or 0.0))
        else:
            out = treat_image(out, str(t["kind"]), float(t["strength"]),
                              seed=int(t.get("seed") or 0) + frame_index,
                              look=str(t.get("look") or ""))
    return out


def treat_clip(path, treatments: list[dict]) -> dict:
    """One clip file under a resolved treatment list, treated in
    place: the treated encode takes the file's place only after its
    frame count reads back equal to the decode's. Returns the facts
    {frames, fps, treatments}."""
    from depthdriver.clip import ClipError, ffmpeg_path, probe, run
    from depthdriver.clip.edit import H264, frame_count

    src = Path(path)
    facts = probe(src)
    video = next((s for s in facts.get("streams", []) if s.get("codec_type") == "video"), None)
    if video is None:
        raise ClipError(f"{src.name} holds no video stream to treat")
    num, _, den = str(video.get("r_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    if fps <= 0:
        raise ClipError(f"{src.name} reports no frame rate to treat at")
    has_audio = any(s.get("codec_type") == "audio" for s in facts.get("streams", []))
    # The work stands beside the take: the treated encode takes the
    # file's place by rename, which only holds on one device — and a
    # clip's frames have no business on a small temp volume besides.
    with tempfile.TemporaryDirectory(dir=src.parent, prefix=".treat-") as td:
        work = Path(td)
        # The decode names passthrough frame sync in the spelling the
        # standing ffmpeg takes — the sync option's old name is gone
        # from ffmpeg 8 on, and a read that names it decodes nothing — and
        # the decode keeps ffmpeg's own last word: a source that stands
        # on disk but will not decode raises with the decode's ground,
        # never as frames that simply are not there (issue #2838's
        # form, carried from the clip family).
        decode = subprocess.run(
            [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
             "-i", str(src), "-fps_mode", "passthrough",
             str(work / "frame-%04d.png")],
            capture_output=True, text=True)
        frames = sorted(work.glob("frame-*.png"))
        if decode.returncode != 0 or not frames:
            ground = (decode.stderr.strip().splitlines()
                      or ["ffmpeg decoded no frames"])[-1]
            raise ClipError(f"cannot decode {src.name}: {ground}")
        for i, frame_path in enumerate(frames):
            with Image.open(frame_path) as im:
                treated = apply_treatments(im.convert("RGBA"), treatments, frame_index=i)
            treated.convert("RGB").save(frame_path)
        out = work / "treated.mp4"
        args = ["-framerate", f"{fps:.5f}".rstrip("0").rstrip("."), "-i",
                str(work / "frame-%04d.png")]
        if has_audio:
            args += ["-i", str(src), "-map", "0:v", "-map", "1:a", "-c:a", "copy"]
        args += ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", *H264, str(out)]
        run(args)
        got = frame_count(out)
        if got != len(frames):
            raise ClipError(f"the treated clip holds {got} frames, not the "
                            f"{len(frames)} that were decoded from {src.name}")
        out.replace(src)
    return {"frames": len(frames), "fps": fps,
            "treatments": [str(t.get("id") or t["kind"]) for t in treatments]}
