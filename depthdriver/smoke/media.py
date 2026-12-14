"""The pictures the VL review step makes of results that are not pictures.

The review model sees pictures and only pictures, so a result in another
medium reaches it as a picture this module draws of the result — never as
a claim that the picture is the result:

- A mesh becomes clay renders: the body drawn in plain grey clay from
  the front three-quarter and from five sides (front, left, right,
  back, above), flat-shaded from its own geometry. Shape is what they show;
  texture, colour and surface detail are not in them and the review is
  told so (the case scenarios in cases.py carry the words).
- A video becomes sampled frames, picked by the frame-diff sampler
  below: sequential frames are compared against the last kept frame and
  near-duplicates dropped (a frame that shows nothing new carries no
  information), then the survivors are thinned evenly to the sample
  count, so the set spans the clip's movement instead of clustering on
  a still stretch. Fine motion between the sampled moments is exactly
  what this cannot show, and the review is told so.
- A sound becomes one drawn picture: its waveform (loudness over time)
  over its spectrogram (pitch content over time). Gross faults are
  visible in it — silence, a clipped flat block, a stub — and nothing
  else is claimed: the picture cannot say whether the sound matches
  what was asked, and the review is told so.

The mesh and sound pictures are drawn with the libraries the package
already carries (numpy, Pillow). The video sampler needs ffmpeg, the
clip tools' optional program (depthdriver/clip): without it the
sampling raises NeedsFFmpeg, which the review step records as a review
that could not run — the case stays owed, never silently passed.

ffmpeg never writes into this module's own folders: it writes into a
fresh system temp folder, and Python moves (or reads) the results from
there. On the reference PC the review's scratch tree is where ffmpeg's
writes failed at open time — "No such file or directory" for the sound
conversion, an image2 I/O error for the frames — while Python's own
writes to the same tree worked, so the boundary is deliberate: ffmpeg
gets a plain temp path of its own, Python does the filing.
"""
from __future__ import annotations

import math
import shutil
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---- a mesh, drawn in clay -------------------------------------------------------------

# The drawings a mesh is judged from: (caption words, direction from
# the body to the viewer, world-up hint for that view). The front
# three-quarter comes first — one drawing a reviewer can take in as a
# whole body before the five flat sides corroborate it (issue #709:
# judged from the flat sides alone, the reviewer read the four panels
# as four separate results and faulted single views for what their
# side cannot show). Both profiles are in the set (issue #2012): the
# reference pose is asymmetric — one arm raised, one lowered — so the
# left profile is not evidence for the right, and a defect only a
# right profile shows was judged from angles the scenario itself says
# cannot show it. glTF bodies stand on Y and face +Z; the top
# view's hint keeps the body's front pointing up the picture.
_VIEWS = (
    ("the mesh from the front three-quarter", (0.65, 0.5, 1.0), (0.0, 1.0, 0.0)),
    ("the mesh from the front", (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    ("the mesh from the left", (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    ("the mesh from the right", (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    ("the mesh from the back", (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    ("the mesh from above", (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
)

# The clay drawings are made at 768 and the review sheet keeps them
# at that size (review.py passes the matching cell for mesh sheets):
# at 512 the thin structures a side view is made of — a leg in
# profile, an arm lying along the torso — reached the reviewer a few
# pixels wide and read as paper-thin or merged (issue #709).
_CLAY_SIZE = 768
_CLAY_BG = (238, 238, 238)


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # an older Pillow: the default font at its own size
        return ImageFont.load_default()


def _view_axes(to_viewer: np.ndarray, up_hint: np.ndarray):
    """One view's projection axes: (right, up), the picture's two
    directions in world space for a viewer standing at to_viewer."""
    forward = -to_viewer
    right = np.cross(forward, up_hint)
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    return right, up


def _clay_frame(points: np.ndarray) -> tuple[np.ndarray, float]:
    """The frame every clay view of one body is drawn in (issue
    #2009): the body's own centre, and the one scale that fits the
    body's furthest reach from that centre in any view of the set.
    Framed per view, each drawing was centred and scaled on its own
    span — the front and the side of one body drawn at different
    scales, a part's size in one panel no evidence about its size in
    another. One centre and one scale make the set a single
    comparable drawing, and the case scenarios say so."""
    centre = (points.min(axis=0) + points.max(axis=0)) / 2.0
    centred = points - centre
    reach = 1e-9
    for _words, viewer, hint in _VIEWS:
        right, up = _view_axes(np.array(viewer, dtype=float), np.array(hint, dtype=float))
        u = centred @ right
        v = centred @ up
        reach = max(reach, float(-u.min()), float(u.max()), float(-v.min()), float(v.max()))
    return centre, (_CLAY_SIZE * 0.88) / (2.0 * reach)


def _clay_render(points: np.ndarray, faces: np.ndarray, to_viewer: np.ndarray,
                 up_hint: np.ndarray, centre: np.ndarray, scale: float) -> Image.Image:
    """One clay view: the faces flat-shaded and painted far-to-near,
    drawn in the set's shared frame (centre, scale — see _clay_frame).
    A painter's sort misorders intersecting faces now and then; for a
    shape read that is an acceptable price for a renderer with no
    dependencies beyond numpy and Pillow."""
    right, up = _view_axes(to_viewer, up_hint)
    centred = points - centre
    u = centred @ right
    v = centred @ up
    depth = centred @ to_viewer
    px = u * scale + _CLAY_SIZE / 2.0
    py = _CLAY_SIZE / 2.0 - v * scale
    tris = np.stack([px[faces], py[faces]], axis=-1)          # (n, 3, 2)
    tri_depth = depth[faces].mean(axis=1)
    a, b, c = points[faces[:, 0]], points[faces[:, 1]], points[faces[:, 2]]
    normals = np.cross(b - a, c - a)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, norms, out=np.zeros_like(normals), where=norms > 0)
    light = to_viewer * 0.65 + up * 0.55 + right * 0.35
    light /= np.linalg.norm(light)
    shade = 0.30 + 0.70 * np.abs(normals @ light)
    img = Image.new("RGB", (_CLAY_SIZE, _CLAY_SIZE), _CLAY_BG)
    draw = ImageDraw.Draw(img)
    for i in np.argsort(tri_depth):
        g = int(60 + 165 * float(shade[i]))
        # The edge is drawn a step darker than the face: on a boxy or
        # coplanar stretch the flat shade alone reads as one slab, and
        # the reviewing model needs the faces told apart to read form.
        draw.polygon([tuple(p) for p in tris[i]], fill=(g, g, g),
                     outline=(max(0, g - 45),) * 3)
    return img


def mesh_views(path: Path, out_dir: Path) -> list[tuple[Path, str]]:
    """Draw a kept mesh (.glb) in clay — a front three-quarter first,
    then the five sides, every view in the one shared frame of
    _clay_frame; returns (file, caption words) pairs. A mesh
    that does not load renders nothing — its machine judge has already
    failed it on exactly that, so the review step simply has nothing
    to show."""
    from depthdriver.mesh import glb

    try:
        points, faces = glb.load(Path(path))
    except Exception:
        return []
    if not len(points) or not len(faces):
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    centre, scale = _clay_frame(points)
    out: list[tuple[Path, str]] = []
    for words, viewer, hint in _VIEWS:
        name = "view-" + words.rsplit(" ", 1)[-1] + ".png"
        target = out_dir / name
        _clay_render(points, faces, np.array(viewer, dtype=float),
                     np.array(hint, dtype=float), centre, scale).save(target)
        out.append((target, words))
    return out


# ---- a video, sampled by frame difference ------------------------------------------------

# A sampled frame joins the set only when it differs from the last kept
# frame by at least this much (mean absolute pixel difference on a
# 48x48 greyscale read, 0-255): below it, the frame shows nothing the
# set does not already show.
DIFF_FLOOR = 3.0
# Frames are pulled at most this often while sampling; a longer clip is
# pulled less often, so the extraction stays bounded.
MAX_EXTRACTED = 120
SAMPLE_FPS_CAP = 4.0


def pick_frames(signatures: list[np.ndarray], *, max_frames: int = 6,
                diff_floor: float = DIFF_FLOOR) -> list[int]:
    """Choose which extracted frames the review sees, by difference:
    walk in order, keep a frame only when it differs from the last kept
    one by at least `diff_floor` (near-duplicates carry no new
    information), then thin the survivors evenly to at most
    `max_frames`, first and last always among them — so the set spans
    the movement rather than clustering where the motion was."""
    if not signatures:
        return []
    survivors = [0]
    for i in range(1, len(signatures)):
        if float(np.abs(signatures[i] - signatures[survivors[-1]]).mean()) >= diff_floor:
            survivors.append(i)
    if len(survivors) <= max_frames:
        return survivors
    picks = np.linspace(0, len(survivors) - 1, max_frames).round().astype(int)
    return sorted({survivors[int(j)] for j in picks})


def _signature(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        small = im.convert("L").resize((48, 48))
    return np.asarray(small, dtype=np.float32)


def video_frames(path: Path, out_dir: Path, *, max_frames: int = 6) -> list[tuple[Path, str]]:
    """Sample a kept video's frames by difference (see pick_frames);
    returns (file, caption words) pairs, the words naming each frame's
    place in the clip. Raises the clip tools' NeedsFFmpeg when ffmpeg
    is not installed, and ClipError when the file cannot be read —
    the review step records either as a review that could not run."""
    from depthdriver.clip import edit, probe

    info = probe(path)
    duration = float((info.get("format") or {}).get("duration") or 0.0)
    every = max(duration / MAX_EXTRACTED, 1.0 / SAMPLE_FPS_CAP) if duration > 0 else 1.0 / SAMPLE_FPS_CAP
    out_dir.mkdir(parents=True, exist_ok=True)
    # ffmpeg extracts into a system temp folder (see the module
    # docstring); the picked frames are then copied into out_dir by
    # Python, so what the review keeps never depended on an ffmpeg
    # write into the review's own tree.
    with tempfile.TemporaryDirectory(prefix="dd-smoke-frames-") as td:
        stage = Path(td)
        names = edit.frames(path, stage, every=every)
        if not names:
            return []
        files = [stage / n for n in names]
        picked = pick_frames([_signature(f) for f in files], max_frames=max_frames)
        out: list[tuple[Path, str]] = []
        for i in picked:
            dest = out_dir / files[i].name
            shutil.copyfile(files[i], dest)
            out.append((dest, f"a frame sampled at about {i * every:.1f} seconds into the clip"))
        return out


# ---- a sound, drawn ------------------------------------------------------------------------

def decode_audio(path: Path) -> tuple[np.ndarray, int]:
    """A sound file as (mono samples in -1..1, sample rate). When
    ffmpeg (the clip tools' optional program) is installed it does the
    decoding — it reads every format the workflows save, float WAV
    included, which the standard library's WAV reader would misread as
    integer samples. Without ffmpeg, a plain integer WAV is read with
    the standard library, and anything else raises a plain-words
    refusal the review step records. The conversion lands in a system
    temp folder (see the module docstring), never beside the kept
    sound and never in the review's own scratch tree."""
    path = Path(path)
    from depthdriver.clip import have_ffmpeg, run

    stage = None
    if have_ffmpeg():
        stage = tempfile.TemporaryDirectory(prefix="dd-smoke-sound-")
        target = Path(stage.name) / "sound.wav"
        run(["-i", str(path), "-ac", "1", "-ar", "44100", "-sample_fmt", "s16",
             "-f", "wav", str(target)])
        path = target
    elif path.suffix.lower() != ".wav":
        raise RuntimeError(f"the sound {path.name} is not a WAV file, and reading it "
                           "needs ffmpeg, which is not installed")
    try:
        return _read_wav(path)
    finally:
        if stage is not None:
            stage.cleanup()


def _read_wav(path: Path) -> tuple[np.ndarray, int]:
    """A WAV file's samples, in the shapes the workflows save (8/16/24/
    32-bit integer; ffmpeg's conversion output is 16-bit)."""
    with wave.open(str(path), "rb") as w:
        channels, width, rate, count = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(count)
    if width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 3:
        triplets = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        value = triplets[:, 0] | (triplets[:, 1] << 8) | (triplets[:, 2] << 16)
        data = np.where(value >= 1 << 23, value - (1 << 24), value).astype(np.float32) / 8388608.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise RuntimeError(f"the sound {path.name} uses an unsupported sample width ({width} bytes)")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def _spectrogram(samples: np.ndarray, rate: int, width: int, height: int) -> Image.Image:
    """Log-magnitude STFT as a greyscale picture, low pitches at the
    bottom, loud drawn dark. The dynamic range is clipped to the top
    60 dB so a quiet sound still shows its shape."""
    win = 1024
    hop = 256
    if len(samples) < win:
        samples = np.pad(samples, (0, win - len(samples)))
    window = np.hanning(win).astype(np.float32)
    frames = 1 + (len(samples) - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(frames)[:, None]
    mag = np.abs(np.fft.rfft(samples[idx] * window, axis=1)).T   # (freq, time)
    # Levels are absolute, against the magnitude a full-scale tone
    # reads (about win/4 through a Hann window): silence must draw
    # white, not — as a peak-relative scale would paint it — black.
    db = 20.0 * np.log10(mag / (win / 4.0) + 1e-9)
    level = np.clip((db + 60.0) / 60.0, 0.0, 1.0)
    # The FFT's rows run low-to-high pitch top to bottom; the picture
    # promises low pitches at the bottom, so the rows are flipped.
    grey = Image.fromarray((255 * (1.0 - level))[::-1].astype(np.uint8), mode="L")
    return grey.resize((width, height), Image.BILINEAR).convert("RGB")


# The waveform's loudness floor, in decibels below full scale. The
# same 60 dB window the spectrogram below it already draws on, so the
# two halves of the picture read loudness the same way.
_WAVEFORM_FLOOR_DB = 60.0


def _waveform_frac(amplitude: float) -> float:
    """One sample's excursion as a signed fraction of the waveform
    band's half height, on a decibel scale against full scale: a
    full-scale sample reaches the band's edge (0 dB), one at the
    −60 dB floor sits on the centre line, and silence sits exactly on
    it. The scale is absolute — never normalised to the file's own
    peak — so a quiet file draws quiet, only visibly: on a linear
    scale a sustained −30 dB pad moves the pen a thirtieth of the
    half height and reads as silence, which failed good audio twice
    (issue #636); on this scale it stands at half height, while true
    silence still draws flat and a clipped block still pins to the
    rails, the gross faults the picture exists to show."""
    if amplitude == 0.0:
        return 0.0
    db = 20.0 * math.log10(abs(amplitude))
    frac = (db + _WAVEFORM_FLOOR_DB) / _WAVEFORM_FLOOR_DB
    return math.copysign(min(1.0, max(0.0, frac)), amplitude)


def audio_picture(path: Path, out: Path) -> Path:
    """Draw a kept sound as one picture: its waveform (loudness over
    time, on the decibel scale of _waveform_frac, with the scale
    written on the picture) over its spectrogram (pitch content over
    time), with the sound's plain facts written on it — length, rate,
    peak level — because the reviewing model can only judge what the
    picture says. Gross faults are what this can show: silence draws
    as two flat fields, clipping as a waveform pinned to its rails, a
    stub as a sliver at the left edge."""
    samples, rate = decode_audio(path)
    if not len(samples):
        raise RuntimeError(f"the sound {Path(path).name} holds no samples to draw")
    seconds = len(samples) / float(rate)
    peak = float(np.abs(samples).max())
    width, height = 1024, 640
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    title = _font(24)
    small = _font(20)
    draw.text((16, 10), f"A sound {seconds:.1f} seconds long, {rate} Hz, "
                        f"peak level {peak * 100:.0f}% of full scale", fill=(20, 20, 20), font=title)
    # Waveform: the per-column loudest excursion, around a centre line,
    # on the decibel scale — with faint lines at the −20 and −40 dB
    # heights so the scale can be read off the picture, not just
    # believed from its caption.
    top, bottom = 52, 300
    mid = (top + bottom) / 2.0
    half = mid - top
    for frac in (1.0 / 3.0, 2.0 / 3.0):
        for y in (mid - frac * half, mid + frac * half):
            draw.line([(16, y), (width - 16, y)], fill=(228, 228, 228))
    cols = np.array_split(samples, width - 32)
    for x, col in enumerate(cols):
        if not len(col):
            continue
        hi, lo = float(col.max()), float(col.min())
        draw.line([(16 + x, mid - _waveform_frac(hi) * half),
                   (16 + x, mid - _waveform_frac(lo) * half)],
                  fill=(30, 60, 140))
    draw.line([(16, mid), (width - 16, mid)], fill=(190, 190, 190))
    draw.text((16, bottom + 4), "Waveform: loudness over time, decibel scale "
                                "(faint lines -20, -40 dB)", fill=(20, 20, 20), font=small)
    draw.text((width - 16, bottom + 4), f"{seconds:.1f} s", fill=(20, 20, 20), font=small, anchor="ra")
    # Spectrogram under it, sharing the time axis.
    spec_top = 348
    img.paste(_spectrogram(samples, rate, width - 32, height - spec_top - 28), (16, spec_top))
    draw.text((16, height - 24), "Spectrogram: pitch content over time, low pitches at the bottom, "
                                 "loud drawn dark", fill=(20, 20, 20), font=small)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out
