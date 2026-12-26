"""The clip tools. Every function takes paths (str or Path), writes an H.264 MP4 (or a GIF, or PNG frames) and returns
the output path; ``info`` and ``frames`` report facts. Filter graphs are built here and ffmpeg does the work.

Sizes: ``SIZES`` names a few common ones (``x`` 1280x720, ``x-square``, ``x-portrait``); any ``WxH`` also works.
Targets for ``export`` live in ``TARGETS``; add one there (or pass your own limits) rather than hard-coding numbers.
"""
from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from depthdriver.audio_measures import measure_audio
from depthdriver.imaging.grow import EASINGS, ease

from . import ClipError, ffmpeg_path, ffprobe_path, probe, run

H264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]

TRANSITIONS = ("fade", "dissolve", "fadeblack", "fadewhite", "wipeleft", "wiperight", "wipeup", "wipedown", "slideleft",
               "slideright", "slideup", "slidedown", "smoothleft", "smoothright", "circleopen", "circleclose", "radial", "pixelize")

# The authored transitions a scene's panel rows name (issue #2544),
# as this leg executes them: each kind's xfade name — None for a
# splice — and whether the kind takes a length. The kinds are the
# panel vocabulary's (style/panels.py PANEL_TRANSITIONS); a match
# cut executes as a plain splice here — what makes it a match is
# the panels' own composition (the same shape standing in both),
# which the stills carry, not a blend the join can apply.
AUTHORED_TRANSITIONS = {
    "cut": (None, False),
    "dissolve": ("dissolve", True),
    "fade": ("fadeblack", True),
    "match": (None, False),
}


def _boundary_fades(boundaries: list, count: int) -> list[tuple[str, str | None, float]]:
    """The per-boundary account a `boundaries` argument names for a
    join of `count` clips (issue #2544): [(kind, xfade name or None,
    fade seconds)] — one entry per splice, in order. Refusals in
    plain words: the wrong count of boundaries, a kind the authored
    vocabulary does not hold, a length standing on a kind that takes
    none, and a dissolve or fade with no length to run."""
    if len(boundaries) != count - 1:
        raise ValueError(f"a join of {count} clips has {count - 1} "
                         f"boundaries, but {len(boundaries)} transitions "
                         f"were named — name one transition per boundary, "
                         f"in order")
    spec = []
    for i, entry in enumerate(boundaries):
        kind = (entry or {}).get("kind")
        if kind not in AUTHORED_TRANSITIONS:
            raise ValueError(f"boundary {i + 1} names transition "
                             f"{kind!r}, which the authored vocabulary "
                             f"does not hold — its kinds are: "
                             f"{', '.join(AUTHORED_TRANSITIONS)}")
        xfade, takes = AUTHORED_TRANSITIONS[kind]
        raw = (entry or {}).get("seconds")
        if takes:
            seconds = None
            if raw is not None and not isinstance(raw, bool):
                try:
                    seconds = float(raw)
                except (TypeError, ValueError):
                    seconds = None
            if seconds is None or seconds <= 0:
                raise ValueError(f"boundary {i + 1}: transition {kind!r} "
                                 f"takes a length in seconds, and "
                                 f"{raw!r} is not one — name the length "
                                 f"the {kind} runs")
            spec.append((kind, xfade, seconds))
        else:
            if raw is not None and raw != 0:
                raise ValueError(f"boundary {i + 1}: transition {kind!r} "
                                 f"takes no length, but a length of "
                                 f"{raw!r} was named — a {kind} is a "
                                 f"splice; name a dissolve or a fade "
                                 f"for a transition that runs")
            spec.append((kind, xfade, 0.0))
    return spec
SIZES = {"x": (1280, 720), "x-square": (720, 720), "x-portrait": (720, 1280)}

# Limits of an export target. A target that is not video-sized (gif) names its own size cap in MB.
TARGETS = {
    "x": {"kind": "mp4", "max_w": 1280, "max_h": 720, "max_sec": 140.0, "max_mb": 512.0, "max_fps": 60},
    "gif": {"kind": "gif", "max_w": 640, "max_h": 0, "max_sec": 0.0, "max_mb": 15.0, "max_fps": 15},
}


def size_of(spec: str) -> tuple[int, int]:
    """A size name from SIZES, or ``WxH`` (made even: H.264 needs it)."""
    if spec in SIZES:
        return SIZES[spec]
    try:
        w, h = spec.lower().split("x")
        w, h = int(w) // 2 * 2, int(h) // 2 * 2
    except ValueError:
        raise ValueError(f"size is a name ({', '.join(SIZES)}) or WIDTHxHEIGHT, not {spec!r}") from None
    if w < 2 or h < 2:
        raise ValueError("size must be at least 2x2")
    return w, h


def parse_box(spec, w: int, h: int) -> tuple[float, float, float, float]:
    """X,Y,W,H in pixels, or in fractions of the frame when every value is 1 or less."""
    v = [float(x) for x in (spec.split(",") if isinstance(spec, str) else spec)]
    if len(v) != 4 or v[2] <= 0 or v[3] <= 0:
        raise ValueError("a box is X,Y,W,H with a width and height above zero")
    if all(x <= 1.0 for x in v):
        v = [v[0] * w, v[1] * h, v[2] * w, v[3] * h]
    return v[0], v[1], v[2], v[3]


# ---------------------------------------------------------------- facts

def info(path) -> dict:
    """{w, h, fps, sec, mb, codec, audio} of the first video stream."""
    d = probe(path)
    streams = d.get("streams", [])
    vid = next((s for s in streams if s.get("codec_type") == "video"), None)
    if vid is None:
        raise ClipError(f"{path} has no video stream")
    num, den = (vid.get("r_frame_rate") or "0/1").split("/")
    fmt = d.get("format", {})
    return {"w": int(vid["width"]), "h": int(vid["height"]), "fps": round(int(num) / max(1, int(den)), 2),
            "sec": round(float(fmt.get("duration") or 0), 2), "mb": round(int(fmt.get("size") or 0) / 1048576, 2),
            "codec": vid.get("codec_name", ""), "audio": any(s.get("codec_type") == "audio" for s in streams)}


def frame_count(path) -> int:
    """Decoded video frames in a clip, counted frame by frame (ffprobe ``-count_frames``) — never the
    container's own frame claim, which is exactly what misleads on joined files."""
    p = subprocess.run([ffprobe_path(), "-v", "error", "-count_frames", "-select_streams", "v:0",
                        "-show_entries", "stream=nb_read_frames", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise ClipError(f"cannot count frames in {path}: {(p.stderr.strip().splitlines() or ['?'])[-1]}")
    n = (json.loads(p.stdout).get("streams") or [{}])[0].get("nb_read_frames")
    if n is None:
        raise ClipError(f"cannot count frames in {path}: ffprobe reported no frame count")
    return int(n)


# ---------------------------------------------------------------- audio
# Every op that produces a file carries the source's soundtrack (issue #1083: the tools used to encode with
# -an throughout, so exporting a finished film silently dropped its audio). The carry is a stream copy where
# the MP4 container takes the codec as-is — the route the Video B export proved by hand — and an AAC
# re-encode where it does not. A source with no audio is reported as silent, never quietly turned into one.

AUDIO_COPY_CODECS = {"aac", "mp3", "ac3", "eac3", "alac"}  # audio codecs an MP4 takes as a stream copy
AUDIO_RATE = 48000  # a join normalises every part's audio to this rate and a stereo layout before mixing


def audio_info(path) -> dict:
    """{present, codec, sec} of the first audio stream (present False when the clip has none)."""
    d = probe(path)
    aud = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    if aud is None:
        return {"present": False, "codec": "", "sec": 0.0}
    sec = aud.get("duration") or d.get("format", {}).get("duration") or 0
    return {"present": True, "codec": aud.get("codec_name", ""), "sec": round(float(sec), 3)}


def _carry(src, amap: str | None = None) -> list[str]:
    """What an op puts where `-an` used to be: the audio map (filter ops name their stream) and the codec
    args that carry src's soundtrack into the output — or `-an` itself when src has no audio to carry."""
    a = audio_info(src)
    if not a["present"]:
        return ["-an"]
    args = ["-map", amap] if amap else []
    return args + (["-c:a", "copy"] if a["codec"] in AUDIO_COPY_CODECS else ["-c:a", "aac", "-b:a", "160k"])


def audio_report(src, out) -> dict:
    """The soundtrack account of an op, for its result: what the source carried, what the output holds."""
    s, o = audio_info(src), audio_info(out)
    word = lambda a: f"present ({a['codec']})" if a["present"] else "absent"  # noqa: E731
    return {"source": word(s), "output": word(o)}


def _frame_rate(stream) -> float:
    """A probed stream's frame rate (avg first, then the nominal rate), 0.0 when neither parses."""
    for key in ("avg_frame_rate", "r_frame_rate"):
        num, _, den = str(stream.get(key) or "0/1").partition("/")
        try:
            rate = int(num) / max(1, int(den))
        except ValueError:
            rate = 0.0
        if rate:
            return rate
    return 0.0


def _decoded_sec(path, stream) -> float | None:
    """How long one stream is, measured from its own decode — never the container's duration claim,
    which is exactly what misleads on joined files. Video counts its decoded frames over the stream's
    frame rate (frame_count's discipline); audio sums its decoded samples over the sample rate; any
    other stream sums its decoded frames' durations. None when nothing measurable decodes."""
    idx, kind = stream.get("index"), stream.get("codec_type")
    if kind == "video":
        p = subprocess.run([ffprobe_path(), "-v", "error", "-count_frames", "-select_streams", str(idx),
                            "-show_entries", "stream=nb_read_frames,avg_frame_rate,r_frame_rate",
                            "-of", "json", str(path)], capture_output=True, text=True)
        if p.returncode != 0:
            return None
        got = (json.loads(p.stdout).get("streams") or [{}])[0]
        frames, rate = got.get("nb_read_frames"), _frame_rate(got)
        return round(int(frames) / rate, 3) if frames and rate else None
    p = subprocess.run([ffprobe_path(), "-v", "error", "-select_streams", str(idx),
                        "-show_entries", "stream=sample_rate:frame=nb_samples,duration_time",
                        "-of", "json", str(path)], capture_output=True, text=True)
    if p.returncode != 0:
        return None
    got = json.loads(p.stdout)
    frames = got.get("frames") or []
    if kind == "audio":
        rate = int((got.get("streams") or [{}])[0].get("sample_rate") or 0)
        samples = sum(int(f.get("nb_samples") or 0) for f in frames)
        return round(samples / rate, 3) if samples and rate else None
    secs = 0.0
    for f in frames:
        try:
            secs += float(f.get("duration_time"))
        except (TypeError, ValueError):
            continue
    return round(secs, 3) if secs else None


def decode_check(path) -> dict:
    """Decode every stream of a clip end to end — the sequential-decode verification the Video B export was
    proved with — and report each stream's length as its decode measures it (see _decoded_sec), never the
    container's own duration claim. Every stream is decoded (`-map 0`: ffmpeg's default selection decodes
    only the best stream of each type, so a second soundtrack would never be decoded at all) and every
    stream is reported in `streams`; `sec` is the first video stream's decoded length, `audio_sec` the
    first audio stream's. `ok` is False when ffmpeg reports any decode error, or a video or audio
    stream's length cannot be measured from its decode."""
    path = Path(path)
    d = probe(path)
    streams = d.get("streams", [])
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-v", "error", "-i", str(path),
                        "-map", "0", "-f", "null", "-"], capture_output=True, text=True)
    problems = []
    if p.returncode != 0 or p.stderr.strip():
        problems.append(f"decoding reported: {(p.stderr.strip().splitlines() or ['ffmpeg failed'])[0]}")
    report = []
    for s in streams:
        sec = _decoded_sec(path, s)
        report.append({"index": s.get("index"), "type": s.get("codec_type", ""),
                       "codec": s.get("codec_name", ""), "sec": sec})
        if sec is None and s.get("codec_type") in ("video", "audio"):
            problems.append(f"stream {s.get('index')} ({s.get('codec_type')}) "
                            "has no length its decode can measure")
    vid = next((r for r in report if r["type"] == "video"), None)
    aud = next((r for r in report if r["type"] == "audio"), None)
    return {"ok": not problems, "path": str(path),
            "sec": vid["sec"] if vid and vid["sec"] is not None else 0.0,
            "audio": aud is not None,
            "audio_sec": aud["sec"] if aud and aud["sec"] is not None else 0.0,
            "streams": report, "problems": problems}


# ---------------------------------------------------------------- audio coincidence
# A muxed file's soundtrack can sit somewhere other than where its picture says it must — an export
# that re-muxes, a join that pads a silent part, a soundtrack laid a few frames off — and nothing in
# the file's metadata says so; the build's intention is not evidence about the delivered file. The
# read below is the Video B production's audiocheck (issue #1089), the verifier that certified both
# finals' strike coincidence on the delivered files: the delivered audio is measured against the
# source it was laid from, four ways. A window of the source (the template) is found in the delivered
# audio by locally normalised cross-correlation — the correlation the template earns at each
# candidate start, divided by the energy of the delivered audio under it, so a loud stretch cannot
# win by loudness alone — and the best start against the expected one is the offset, in milliseconds
# and in frames. The attack peak — the loudest sample around the claimed coincidence frame — must
# land inside that frame. The soundtrack's RMS is read in half-second windows across the whole file:
# a silent window with sounding windows on both sides is a dropout, a hole in the track. And where a
# closing fade is claimed, the last stretch must actually fall: its final tenth-second window
# quieter than its first. Each measure is reported with its numbers; `ok` is False and `problems`
# names every measure that failed. A file with no audio stream is refused by name — there is no
# soundtrack whose coincidence could be checked (the world of issue #1083, where exports carried no
# soundtrack at all). It is an audio measure, with an audio measure's limits: the template must be
# distinctive enough to find (a match under the NCC floor is reported as not found, never as an
# offset), and a dropout is a hole in sounding audio — a track that is sparse by design, hits in
# silence, reads its gaps as dropouts and says so here rather than hiding it.

AUDIOCHECK_RATE = 44100  # both sides are decoded mono at this rate for the correlation: the source method's rate
AUDIOCHECK_NCC_FLOOR = 0.5  # a best match under this is not the template, so no offset is claimed from it
AUDIOCHECK_SILENCE = 0.001  # an RMS window under this (about -60 dB) counts as silent
AUDIOCHECK_RMS_WIN = 0.5  # the continuity windows' length, seconds (the source method's windows)
AUDIOCHECK_FADE_WIN = 0.1  # the fade windows' length, seconds (the source method's windows)


def _decode_audio(path) -> np.ndarray:
    """The first audio stream of `path`, decoded mono at AUDIOCHECK_RATE as float samples."""
    p = subprocess.run([ffmpeg_path(), "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1",
                        "-ar", str(AUDIOCHECK_RATE), "-f", "f32le", "-"],
                       capture_output=True)
    if p.returncode != 0:
        last = (p.stderr.decode("utf-8", "replace").strip().splitlines() or ["no message"])[-1]
        raise ClipError(f"cannot decode the audio of {path}: {last}")
    return np.frombuffer(p.stdout, dtype=np.float32)


def audiocheck(path, source, template: tuple[float, float], *, expect: float | None = None,
               search: float = 0.3, frame: int | None = None, at: float | None = None,
               tol: float | None = None, fade: float = 0.0) -> dict:
    """Prove a muxed file's soundtrack sits where its picture says it must, on the delivered file.

    `template` is (start, end) seconds: the window of `source` to find in `path`'s audio. The
    template's start is also where it belongs in the delivered file, unless `expect` says otherwise
    (a delivered timeline that starts partway into the source); candidate starts are searched
    `search` seconds either side of the expected one. The offset passes when it is within `tol`
    seconds (default: one frame at the clip's rate) and the match reaches the NCC floor. `frame`
    (or `at`, a time in seconds) claims the coincidence: the attack peak around it must land inside
    that frame. `fade` claims a closing fade of that many seconds, whose slope must fall. RMS
    continuity is always read. Returns a report dict; `ok` is False and `problems` names every
    failed measure. A delivered file (or source) with no audio stream is refused by name."""
    t0, t1 = float(template[0]), float(template[1])
    if t0 < 0 or t1 <= t0:
        raise ValueError("template is (start, end) seconds in the source, with end after start")
    if search < 0:
        raise ValueError("search must be 0 or more")
    if frame is not None and at is not None:
        raise ValueError("claim the coincidence by frame or by at (a time in seconds), not both")
    if fade < 0:
        raise ValueError("fade must be 0 (no fade claimed) or more")
    path, source = Path(path), Path(source)
    if not audio_info(path)["present"]:
        raise ClipError(f"{path} has no audio stream — there is no soundtrack whose coincidence can be checked")
    if not audio_info(source)["present"]:
        raise ClipError(f"the source {source} has no audio stream — no template can be taken from it")
    got = info(path)
    fps = float(got["fps"])
    if (frame is not None or at is not None) and fps <= 0:
        raise ClipError(f"the frame rate of {path} cannot be read, so a frame claim cannot be checked")
    frame_sec = 1.0 / fps if fps > 0 else 0.0
    if tol is None:
        tol = frame_sec
    sr = AUDIOCHECK_RATE
    fin = _decode_audio(path).astype(np.float64)
    src = _decode_audio(source).astype(np.float64)
    dur = len(fin) / sr
    problems: list[str] = []

    # The template, found by locally normalised cross-correlation (the source method's own math:
    # an FFT correlation of the delivered audio against the reversed template, each candidate
    # start's raw correlation divided by the energy of the delivered audio beneath the template).
    tpl = src[int(t0 * sr):int(t1 * sr)]
    expect = t0 if expect is None else float(expect)
    offset: dict = {"expected_start": round(expect, 5), "tol_ms": round(tol * 1000, 2)}
    if not len(tpl):
        problems.append(f"the template window ({t0:g}–{t1:g} s) names no samples in the source, "
                        f"which decodes to {len(src) / sr:.2f} s of audio")
        offset.update({"measured_start": None, "ms": None, "frames": None, "ncc": None})
    else:
        n = len(fin) + len(tpl)
        corr = np.fft.irfft(np.fft.rfft(fin, n) * np.fft.rfft(tpl[::-1], n))
        cs = np.concatenate([[0.0], np.cumsum(fin ** 2)])
        lo = max(0, int(np.ceil((expect - search) * sr)))
        hi = min(int(np.floor((expect + search) * sr)), len(fin) - len(tpl))
        if hi < lo:
            problems.append(f"the template's expected start ({expect:g} s ± {search:g} s) falls outside "
                            f"the delivered audio ({dur:.2f} s) — the coincidence cannot be measured")
            offset.update({"measured_start": None, "ms": None, "frames": None, "ncc": None})
        else:
            energy = float(tpl @ tpl)
            vals = []
            for s in range(lo, hi + 1):
                e = cs[s + len(tpl)] - cs[s]
                vals.append(corr[s + len(tpl) - 1] / np.sqrt(e * energy) if e > 0 and energy > 0 else 0.0)
            vals = np.array(vals)
            best = lo + int(np.argmax(vals))
            ncc = float(vals.max())
            off_sec = best / sr - expect
            offset.update({"measured_start": round(best / sr, 5), "ms": round(off_sec * 1000, 2),
                           "frames": round(off_sec * fps, 2) if fps > 0 else None, "ncc": round(ncc, 5)})
            if ncc < AUDIOCHECK_NCC_FLOOR:
                problems.append(f"the template was not found in the delivered audio: the best match in the "
                                f"search window scores NCC {ncc:.3f}, under the {AUDIOCHECK_NCC_FLOOR} a "
                                f"match must reach — no offset is claimed")
            elif abs(off_sec) > tol:
                problems.append(f"the soundtrack sits {off_sec * 1000:+.2f} ms"
                                f"{f' ({off_sec * fps:+.2f} frames)' if fps > 0 else ''} from where the "
                                f"template says it belongs — outside the {tol * 1000:g} ms it may differ by")

    # The attack peak around the claimed coincidence frame: the loudest sample within a frame
    # either side of the claim must land inside the claimed frame itself.
    if frame is None and at is None:
        attack: dict = {"state": "unclaimed",
                        "note": "no coincidence frame was claimed, so the attack peak is unmeasured"}
    else:
        claimed = int(frame) if frame is not None else int(float(at) * fps)
        lo = max(0, int((claimed - 1) * frame_sec * sr))
        hi = min(len(fin), int((claimed + 2) * frame_sec * sr))
        if lo >= len(fin):
            problems.append(f"the claimed frame {claimed} sits at {claimed * frame_sec:.3f} s, past the end "
                            f"of the soundtrack ({dur:.2f} s) — its attack cannot be measured")
            attack = {"claimed_frame": claimed, "peak_sec": None, "peak_frame": None}
        else:
            peak = lo + int(np.argmax(np.abs(fin[lo:hi])))
            peak_sec = peak / sr
            peak_frame = int(peak_sec * fps)
            attack = {"claimed_frame": claimed, "peak_sec": round(peak_sec, 5), "peak_frame": peak_frame}
            if not claimed * frame_sec <= peak_sec < (claimed + 1) * frame_sec:
                problems.append(f"the attack peak lands at {peak_sec:.5f} s, in frame {peak_frame} — not the "
                                f"claimed frame {claimed} ({claimed * frame_sec:.5f}–"
                                f"{(claimed + 1) * frame_sec:.5f} s)")

    # RMS continuity: half-second windows across the whole soundtrack; a run of silent windows
    # with sounding windows on both sides is a dropout, a hole in the track.
    win = AUDIOCHECK_RMS_WIN
    nwin = int(len(fin) // (win * sr))
    levels = [float(np.sqrt(np.mean(fin[int(k * win * sr):int((k + 1) * win * sr)] ** 2)))
              for k in range(nwin)]
    silent = [k for k, r in enumerate(levels) if r < AUDIOCHECK_SILENCE]
    dropouts = []
    for k in silent:
        if 0 < k < nwin - 1 and levels[k - 1] >= AUDIOCHECK_SILENCE and levels[k + 1] >= AUDIOCHECK_SILENCE:
            dropouts.append(round(k * win, 2))
    for t in dropouts:
        problems.append(f"the soundtrack falls silent at {t:g} s for {win:g} s between sounding "
                        f"windows — a dropout in the track")
    rms = {"win": win, "windows": nwin,
           "min": round(min(levels), 4) if levels else 0.0, "max": round(max(levels), 4) if levels else 0.0,
           "silent": [round(k * win, 2) for k in silent], "dropouts": dropouts}

    # The closing fade, where one is claimed: tenth-second windows over its span; the last must be
    # quieter than the first, and the slope says how fast it falls.
    if fade <= 0:
        fade_res: dict = {"state": "unclaimed",
                          "note": "no closing fade was claimed, so the fade slope is unmeasured"}
    elif fade > dur:
        problems.append(f"the claimed closing fade ({fade:g} s) is longer than the soundtrack ({dur:.2f} s)")
        fade_res = {"sec": fade, "first": None, "last": None, "slope_per_sec": None}
    else:
        fwin = AUDIOCHECK_FADE_WIN
        nfw = max(1, int(fade // fwin))
        base = len(fin) - int(fade * sr)
        flevels = [float(np.sqrt(np.mean(fin[base + int(k * fwin * sr):base + int((k + 1) * fwin * sr)] ** 2)))
                   for k in range(nfw)]
        first, last = flevels[0], flevels[-1]
        slope = (last - first) / fade
        fade_res = {"sec": fade, "first": round(first, 4), "last": round(last, 4),
                    "slope_per_sec": round(slope, 5)}
        if not last < first:
            problems.append(f"the closing {fade:g} s do not fade: the last {fwin:g} s window (RMS {last:.4f}) "
                            f"is not quieter than the first (RMS {first:.4f})")

    parts = []
    if offset.get("ms") is not None:
        frames_txt = f" ({offset['frames']:+.2f} frames)" if offset.get("frames") is not None else ""
        parts.append(f"offset {offset['ms']:+.2f} ms{frames_txt} at NCC {offset['ncc']:.3f}")
    if attack.get("peak_sec") is not None:
        parts.append(f"the attack peak at {attack['peak_sec']:.5f} s, in frame {attack['peak_frame']} "
                     f"(claimed {attack['claimed_frame']})")
    parts.append(f"no dropout in {nwin} RMS windows" if not dropouts
                 else f"{len(dropouts)} dropout(s) in {nwin} RMS windows")
    if fade_res.get("slope_per_sec") is not None:
        parts.append(f"the closing fade falls at {fade_res['slope_per_sec']:+.5f} RMS/s")
    note = ("audio coincidence holds: " if not problems else "audio coincidence fails: ") + "; ".join(parts)
    return {"ok": not problems, "clip": str(path), "source": str(source), "fps": got["fps"],
            "sec": round(dur, 3), "offset": offset, "attack": attack, "rms": rms, "fade": fade_res,
            "note": note, "problems": problems}


# ---------------------------------------------------------------- mixing a soundtrack
# The ad soundtrack shape (issue #2077): a voice forward, a music bed under it, the bed ducking
# where the voice speaks and taking a hit where the picture cuts. Nothing in the family laid one
# track under another — `dd audio` is dialogue-shaped and join concatenates soundtracks end to
# end — so tonight's ad bed was assembled outside the tools. The mix is measured, not
# approximated: both tracks are decoded and the bed's gain is a curve computed from the voice's
# own envelope, block by block, so the levels the tool names (the duck, the hits) are the levels
# the delivered file measurably has — and audiocheck, which reads a delivered file's offset,
# attack peak and RMS, can prove the result like any other soundtrack. The voice clip's picture
# is stream-copied: a mix changes the soundtrack, not a frame. The bed loops or is trimmed to
# the voice clip's length; a voice soundtrack shorter than its picture is padded with silence,
# and both treatments are named in the returned facts, never done quietly. A track whose whole
# RMS sits under the house silence floor (AUDIOCHECK_SILENCE) is reported silent in the facts —
# the mix still runs, since silence is a legitimate bed or a legitimate pause-filled voice, but
# it is never normalised away. A mix that would clip is scaled whole to fit under 0 dBFS and
# the scaling is named in the facts (`scaled_db`).

MIX_BLOCK = 0.01  # the gain curve's block, seconds: the voice is judged speaking block by block


def _decode_stereo(path) -> np.ndarray:
    """The first audio stream of `path`, decoded stereo at AUDIO_RATE as float samples, (n, 2)."""
    p = subprocess.run([ffmpeg_path(), "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "2",
                        "-ar", str(AUDIO_RATE), "-f", "f32le", "-"],
                       capture_output=True)
    if p.returncode != 0:
        last = (p.stderr.decode("utf-8", "replace").strip().splitlines() or ["no message"])[-1]
        raise ClipError(f"cannot decode the audio of {path}: {last}")
    return np.frombuffer(p.stdout, dtype=np.float32).reshape(-1, 2).astype(np.float64)


def _db(rms: float) -> float:
    """An RMS level in dBFS, floored at -120 so silence has a number."""
    return round(20.0 * float(np.log10(max(rms, 1e-6))), 2)


def _fit(samples: np.ndarray, n: int, *, loop: bool) -> tuple[np.ndarray, str]:
    """A track made exactly n samples long, and the plain-words name of the treatment: trimmed
    when long; when short, looped (the bed, whose repetitions are its nature) or padded with
    silence (the voice, which is never repeated — its soundtrack simply runs out)."""
    have = len(samples)
    if have == n:
        return samples, "whole"
    if have == 0:
        return np.zeros((n, samples.shape[1])), "padded with silence (the track decodes empty)"
    if have > n:
        return samples[:n], "trimmed to the voice clip's length"
    if loop:
        reps = n // have + 1
        return np.tile(samples, (reps, 1))[:n], f"looped x{-(-n // have)} to the voice clip's length"
    out = np.zeros((n, samples.shape[1]))
    out[:have] = samples
    return out, "padded with silence to the voice clip's length"


def mix(voice, bed, out, duck: float = 12.0, attack: float = 0.05, release: float = 0.4,
        hits=(), hit_db: float = 6.0, hit_dur: float = 0.4) -> tuple[Path, dict]:
    """Lay `bed` under the voice of the clip `voice`, ducked where the voice speaks, and write
    the mixed soundtrack over the voice clip's (stream-copied) picture to `out`.

    The voice counts as speaking in a MIX_BLOCK block whose RMS reaches the house silence floor
    (AUDIOCHECK_SILENCE); while it speaks the bed drops by `duck` dB, moving over `attack`
    seconds as the duck engages and `release` seconds as it lets go. At each of `hits` (seconds
    into the clip — the picture's cut points) the bed rises by `hit_db` dB over `hit_dur`
    seconds on a raised-cosine bump; a hit and a duck compose (the bump lifts the ducked level).
    The mix runs the voice clip's full length. Returns (the output path, the measured facts:
    each track's state and treatment, the gain the bed actually reached, the scaling a hot mix
    took, and the output's peak and RMS in dBFS). A voice clip with no soundtrack, or a bed
    with none, is refused by name."""
    if duck < 0:
        raise ValueError("duck is how many dB the bed drops by: 0 or more")
    if attack <= 0 or release <= 0:
        raise ValueError("attack and release are seconds the duck takes to move: above 0")
    if hit_db < 0:
        raise ValueError("hit_db is how many dB a hit lifts the bed by: 0 or more")
    if hit_dur <= 0:
        raise ValueError("hit_dur is how long a hit lasts, in seconds: above 0")
    voice, bed = Path(voice), Path(bed)
    got = info(voice)
    if not audio_info(voice)["present"]:
        raise ClipError(f"{voice} has no audio stream — there is no voice to lay the bed under")
    if not audio_info(bed)["present"]:
        raise ClipError(f"{bed} has no audio stream — there is no bed to lay under the voice")
    dur = float(got["sec"])
    hits = sorted(float(t) for t in hits)
    for t in hits:
        if not 0.0 <= t < dur:
            raise ValueError(f"a hit at {t:g} s falls outside the voice clip ({dur:.2f} s)")
    n = int(round(dur * AUDIO_RATE))
    if n == 0:
        raise ClipError(f"{voice} has no length — there is nothing to mix over")
    vox, vox_how = _fit(_decode_stereo(voice), n, loop=False)
    bedx, bed_how = _fit(_decode_stereo(bed), n, loop=True)
    vox_rms = float(np.sqrt(np.mean(vox ** 2))) if n else 0.0
    bed_rms = float(np.sqrt(np.mean(bedx ** 2))) if n else 0.0

    # The bed's gain curve, block by block: the duck target from the voice's own envelope,
    # walked with the attack/release ramps, the hits' bumps laid over it.
    bs = max(1, int(round(MIX_BLOCK * AUDIO_RATE)))
    nblocks = -(-n // bs)
    vpow = np.concatenate([vox[:, 0] ** 2, vox[:, 1] ** 2]).reshape(2, n)
    block_rms = np.sqrt(np.add.reduceat(vpow, np.arange(0, n, bs), axis=1).sum(axis=0)
                        / (2 * np.minimum(bs, n - np.arange(0, n, bs))))
    speaking = block_rms >= AUDIOCHECK_SILENCE
    red = np.zeros(nblocks)
    cur = 0.0
    a_step = duck * MIX_BLOCK / attack
    r_step = duck * MIX_BLOCK / release
    for k in range(nblocks):
        want = duck if speaking[k] else 0.0
        if want > cur:
            cur = min(want, cur + a_step)
        elif want < cur:
            cur = max(want, cur - r_step)
        red[k] = cur
    gain_db = -red
    for t in hits:
        k0 = int(t / MIX_BLOCK)
        span = max(1, int(round(hit_dur / MIX_BLOCK)))
        for k in range(k0, min(nblocks, k0 + span)):
            phase = (k - k0) / span
            gain_db[k] += hit_db * 0.5 * (1.0 - np.cos(2.0 * np.pi * phase))
    gain = np.repeat(10.0 ** (gain_db / 20.0), bs)[:n]
    mixed = vox + bedx * gain[:, None]
    peak = float(np.max(np.abs(mixed))) if n else 0.0
    scaled_db = 0.0
    if peak > 1.0:
        mixed = mixed / peak
        scaled_db = round(-20.0 * float(np.log10(peak)), 2)
    out_rms = float(np.sqrt(np.mean(mixed ** 2))) if n else 0.0
    out_peak = float(np.max(np.abs(mixed))) if n else 0.0

    out_path = _out(out)
    with tempfile.TemporaryDirectory() as td:
        raw = Path(td) / "mix.f32"
        mixed.astype(np.float32).tofile(raw)
        wav = Path(td) / "mix.wav"
        run(["-f", "f32le", "-ar", str(AUDIO_RATE), "-ac", "2", "-i", str(raw),
             "-c:a", "pcm_f32le", str(wav)])
        run(["-i", str(voice), "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", str(out_path)])
    facts = {"duck_db": duck, "attack": attack, "release": release, "hits": hits,
             "hit_db": hit_db, "hit_dur": hit_dur,
             "bed_gain_min_db": round(float(gain_db.min()), 2) if nblocks else 0.0,
             "bed_gain_max_db": round(float(gain_db.max()), 2) if nblocks else 0.0,
             "voice_state": "silent" if vox_rms < AUDIOCHECK_SILENCE else "present",
             "bed_state": "silent" if bed_rms < AUDIOCHECK_SILENCE else "present",
             "bed_how": bed_how, "voice_how": vox_how,
             "scaled_db": scaled_db,
             "peak_db": _db(out_peak), "rms_db": _db(out_rms)}
    return out_path, facts


# ---------------------------------------------------------------- mastering a soundtrack
# The last audio step before a clip posts (issue #2073): audiocheck proves a soundtrack sits
# where its picture says, but nothing brought its loudness to the level the platforms post at —
# a clip could pass every check and still post quiet, loud or uneven against the target. The
# master is measured, not approximated, in the family's shape: the soundtrack is measured first
# (BS.1770 integrated loudness, true peak and loudness range, through the house measure —
# ffmpeg's ebur128), one linear gain brings the integrated
# loudness to the named target, and the delivered file is re-measured, so the facts report what
# the file measurably holds, never what the gain arithmetic intended. The gain is linear — the
# dynamics are the mix's own business, and a master that reshapes them is a different tool —
# and it is limited by the true-peak ceiling: when the ceiling binds, the gain stops there and
# the shortfall against the target is named in the facts (`ceiling_limited`, `miss_lu`), never
# absorbed quietly. The picture is stream-copied: a master changes the soundtrack, not a
# frame. A clip with no soundtrack is refused by name; a silent soundtrack is refused by name
# too — silence has no loudness to bring to a target, and no finite gain masters it.

MASTER_TARGET = -14.0  # the posting loudness, LUFS: the platforms a posted video lands on normalise here
MASTER_CEILING = -1.0  # the posting true-peak ceiling, dBTP
MASTER_TOL = 0.5  # LU: a delivered file measuring further than this from its target has missed it


def _loudness(path) -> dict:
    """A file's BS.1770 loudness read — {lufs, true_peak_dbtp, lra_lu} — through the house
    measure (ffmpeg's ebur128, with its provenance)."""
    m = measure_audio(path, sec=audio_info(path)["sec"] or None)
    return {"lufs": m["integrated_lufs"], "true_peak_dbtp": m["true_peak_dbtp"],
            "lra_lu": m["lra_lu"]}


def master(path, out, target: float = MASTER_TARGET, ceiling: float = MASTER_CEILING) -> tuple[Path, dict]:
    """Master the soundtrack of the clip `path` to a named loudness and write it over the
    clip's (stream-copied) picture to `out`.

    The soundtrack is measured (BS.1770 integrated loudness, true peak, loudness range); one
    linear gain — `target` minus the measured loudness — is applied to the soundtrack whole,
    limited so the measured true peak cannot pass `ceiling`: when the ceiling binds, the gain
    stops at the ceiling and the target is missed by the shortfall the facts name. The
    delivered file is re-measured, and the returned facts carry the whole account: the target
    and ceiling, the loudness / true peak / loudness range before and after, the gain applied,
    whether the ceiling limited it, and `miss_lu` — the delivered loudness minus the target.
    A clip with no audio stream is refused by name, and so is a silent soundtrack."""
    if ceiling > 0:
        raise ValueError("ceiling is a true-peak ceiling in dBTP: 0 or less, since a peak cannot pass full scale")
    path = Path(path)
    info(path)  # a file with no video stream is refused by name here: this masters clips
    if not audio_info(path)["present"]:
        raise ClipError(f"{path} has no audio stream — there is no soundtrack to master")
    samples = _decode_audio(path)
    if not len(samples) or float(np.sqrt(np.mean(samples ** 2))) < AUDIOCHECK_SILENCE:
        raise ClipError(f"{path}'s soundtrack is silent — silence has no loudness to bring to a target")
    before = _loudness(path)
    gain = round(float(target) - before["lufs"], 2)
    room = round(float(ceiling) - before["true_peak_dbtp"], 2)
    limited = gain > room
    if limited:
        gain = room
    out_path = _out(out)
    run(["-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
         "-af", f"volume={gain:.2f}dB", "-c:a", "aac", "-b:a", "160k", str(out_path)])
    after = _loudness(out_path)
    facts = {"target_lufs": float(target), "ceiling_dbtp": float(ceiling),
             "before_lufs": before["lufs"], "before_true_peak_dbtp": before["true_peak_dbtp"],
             "before_lra_lu": before["lra_lu"],
             "gain_db": gain, "ceiling_limited": limited,
             "after_lufs": after["lufs"], "after_true_peak_dbtp": after["true_peak_dbtp"],
             "after_lra_lu": after["lra_lu"],
             "miss_lu": round(after["lufs"] - float(target), 2)}
    return out_path, facts


def _out(out) -> Path:
    p = Path(out)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _even(n: float) -> int:
    return int(n) - int(n) % 2


# ---------------------------------------------------------------- text as pictures
# Text is drawn with Pillow and overlaid, so ffmpeg needs no font library (drawtext) at all.

def _font(size: int, font: str = ""):
    if font:
        return ImageFont.truetype(font, size)
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow older than 10.1
        return ImageFont.load_default()


def label_png(text: str, frame_h: int, path: Path, *, font: str = "") -> tuple[int, int]:
    """A caption chip (white text on a dark box) as a transparent PNG; returns its size."""
    size = max(14, frame_h // 18)
    f = _font(size, font)
    probe_draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    left, top, right, bottom = probe_draw.textbbox((0, 0), text, font=f)
    pad = size // 3
    w, h = right - left + 2 * pad, bottom - top + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 140))
    ImageDraw.Draw(im).text((pad - left, pad - top), text, font=f, fill=(255, 255, 255, 255))
    im.save(path)
    return w, h


def _pos_xy(pos: str, frame_h: int) -> str:
    """ffmpeg overlay x:y for top/bottom centred, or top-left / top-right."""
    if pos == "top":
        return "x=(W-w)/2:y=H*0.05"
    if pos == "top-left":
        return "x=W*0.03:y=H*0.04"
    if pos == "top-right":
        return "x=W*0.97-w:y=H*0.04"
    return "x=(W-w)/2:y=H-h-H*0.06"


# ---------------------------------------------------------------- tools

def trim(src, start: float, end: float, out) -> Path:
    """Keep [start, end] seconds (end 0 = to the end). The soundtrack is carried, trimmed with the picture."""
    if start < 0 or (end and end <= start):
        raise ValueError("start must be 0 or more and end must come after start")
    run(["-i", str(src), "-ss", f"{start:.3f}", *(["-to", f"{end:.3f}"] if end > 0 else []), *_carry(src), *H264, str(_out(out))])
    return Path(out)


def trim_frames(src, start_frame: int, end_frame: int, out) -> tuple[Path, dict]:
    """Keep the frames [start_frame, end_frame) — the frame-addressed trim (issue #2839).

    A trim is sometimes owed to the frame, not the second: a clip one frame over its
    row's length has no seconds value that names the cut (at 24 fps the excess is
    0.0417 s, and the timestamp form wrote the clip back unchanged). Frames are the
    clip family's native unit — the audits measure in frames — so this form names
    them: the kept span is counted off the source first (frame_count's discipline,
    never the container's claim), the bounds are held to it in plain words, the
    picture is cut by the trim filter's own frame indices, and the soundtrack is
    cut to the same span in time (start_frame and end_frame at the clip's rate).
    Returns (the output path, the frame account: the bounds kept and the frames
    the delivered file is counted to hold)."""
    if start_frame < 0:
        raise ValueError("start_frame must be 0 or more")
    if end_frame <= start_frame:
        raise ValueError("end_frame must come after start_frame")
    got = info(src)
    fps = float(got["fps"])
    if fps <= 0:
        raise ClipError(f"the frame rate of {src} cannot be read, so a frame-addressed trim cannot be made")
    total = frame_count(src)
    if end_frame > total:
        raise ValueError(f"end_frame {end_frame} is past the clip's end: {src} holds {total} frames")
    out_path = _out(out)
    args = ["-i", str(src),
            "-vf", f"trim=start_frame={start_frame}:end_frame={end_frame},setpts=PTS-STARTPTS"]
    if audio_info(src)["present"]:
        # The soundtrack is cut to the same span in time and re-encoded: a
        # filtered stream cannot be stream-copied (the join's own rule).
        args += ["-af", f"atrim=start={start_frame / fps:.6f}:end={end_frame / fps:.6f},asetpts=PTS-STARTPTS",
                 "-c:a", "aac", "-b:a", "160k"]
    else:
        args += ["-an"]
    run([*args, *H264, str(out_path)])
    kept = frame_count(out_path)
    return out_path, {"start_frame": start_frame, "end_frame": end_frame, "frames": kept}


def join(srcs: list, out, fade: float = 0.0, transition: str = "fade", curve: str = "linear",
         boundaries: list | None = None) -> Path:
    """Join clips in order. With `fade` > 0 each cut is a `transition` of that many seconds. Every clip is fitted to the
    first one's size and frame rate. The soundtrack is joined with the picture: every part's audio is normalised
    to one rate and layout, crossfaded where the picture is, and a part with no audio is padded with silence so
    the track runs the full length — in a mixed set the padding is named in the manifest (see join_plan), never
    normalised away quietly. When no part carries audio the output is silent, and the manifest says why.

    A non-linear `curve` (grow.EASINGS' names; linear is the default and today's behaviour entire) shapes the
    picture blend of a `fade` transition: xfade takes no custom blend curve, so each boundary is built as an
    explicit blend of the overlap with weight curve(progress) (see _blend_boundary). The xfade offset
    arithmetic is unchanged, so the manifest's arithmetic reads as before, and the manifest's verify
    reads a curved boundary by containment (its weak ends run under the splice measure's floor — the
    verify section below names the reading); the manifest names the curve it used. The soundtrack's acrossfade keeps its standing tri/tri shape whatever the curve — the
    curve shapes the picture's motion, and ffmpeg's audio curve names are a different vocabulary.

    `boundaries` (issue #2544) names the join's transitions one per splice instead — a scene's authored
    transitions, which differ per boundary where the uniform form's cannot: a list of {kind, seconds}
    over the authored vocabulary (AUTHORED_TRANSITIONS), one entry per boundary, in order. A boundary
    whose kind takes a length crossfades by it; a cut or a match cut splices plain. The two forms do not
    mix — a join names its transitions one way or the other — and the manifest records the boundaries it
    executed, each boundary's own kind, xfade and length standing beside the parts' fade_in/fade_out."""
    if len(srcs) < 2:
        raise ValueError("join needs at least two clips")
    if transition not in TRANSITIONS:
        raise ValueError(f"transition is one of: {', '.join(TRANSITIONS)}")
    ease(curve, 0.0)  # an unknown curve is refused here, in grow.ease's own words
    if curve != "linear":
        if transition != "fade":
            raise ValueError(f"curve {curve!r} shapes the fade transition's blend only, not {transition!r}")
        if fade <= 0:
            raise ValueError(f"curve {curve!r} shapes a crossfade, but fade is 0 — there is no crossfade to shape")
    spec = None
    if boundaries is not None:
        if fade or transition != "fade" or curve != "linear":
            raise ValueError("a join names its transitions one way or the other: the per-boundary "
                             "list (boundaries) or the uniform fade/transition, not both")
        spec = _boundary_fades(boundaries, len(srcs))
    infos = [info(s) for s in srcs]
    auds = [audio_info(s) for s in srcs]
    any_audio = any(a["present"] for a in auds)
    first = infos[0]
    w, h = _even(first["w"]), _even(first["h"])
    norm = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
            f"fps={first['fps']},format=yuv420p,settb=AVTB")
    parts = [f"[{i}:v]{norm}[v{i}]" for i in range(len(srcs))]
    inputs = [a for s in srcs for a in ("-i", str(s))]
    if any_audio:
        anorm = f"aresample={AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo"
        silent_at = {}
        for i, au in enumerate(auds):
            if not au["present"]:
                silent_at[i] = len(srcs) + len(silent_at)
                inputs += ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
        for i, (inf, au) in enumerate(zip(infos, auds)):
            src_leg = f"{i}:a" if au["present"] else f"{silent_at[i]}:a"
            parts.append(f"[{src_leg}]{anorm},atrim=0:{inf['sec']:.3f},asetpts=PTS-STARTPTS[a{i}]")
    fades = ([f for _, _, f in spec] if spec is not None
             else [fade] * (len(srcs) - 1))
    if any(f > 0 for f in fades):
        if spec is None:
            for i, inf in enumerate(infos):
                if fade >= inf["sec"]:
                    raise ValueError(f"the fade ({fade} s) must be shorter than clip {i + 1} ({inf['sec']} s)")
        else:
            built = 0.0
            for j, f in enumerate(fades):
                built += infos[j]["sec"]
                if f >= infos[j + 1]["sec"] or f > built:
                    raise ValueError(f"boundary {j + 1}'s transition ({f} s) must be shorter than "
                                     f"clip {j + 2} ({infos[j + 1]['sec']} s) and no longer than the "
                                     f"{built:.3f} s of film standing before it")
                built -= f
        last, at = "v0", 0.0
        for i in range(1, len(srcs)):
            at += infos[i - 1]["sec"] - fades[i - 1]
            if fades[i - 1] > 0:
                if spec is not None:
                    parts.append(f"[{last}][v{i}]xfade=transition={spec[i - 1][1]}:duration={fades[i - 1]:.3f}:offset={at:.3f}[x{i}]")
                elif curve == "linear":
                    parts.append(f"[{last}][v{i}]xfade=transition={transition}:duration={fade:.3f}:offset={at:.3f}[x{i}]")
                else:
                    _blend_boundary(parts, last, f"v{i}", i, at, fade, first["fps"], curve)
            else:
                parts.append(f"[{last}][v{i}]concat=n=2:v=1:a=0[x{i}]")
            last = f"x{i}"
        alast = "a0"
        if any_audio:
            for i in range(1, len(srcs)):
                if fades[i - 1] > 0:
                    parts.append(f"[{alast}][a{i}]acrossfade=d={fades[i - 1]:.3f}:c1=tri:c2=tri[xa{i}]")
                else:
                    parts.append(f"[{alast}][a{i}]concat=n=2:v=0:a=1[xa{i}]")
                alast = f"xa{i}"
    elif any_audio:
        parts.append("".join(f"[v{i}][a{i}]" for i in range(len(srcs))) + f"concat=n={len(srcs)}:v=1:a=1[xo][ao]")
        last, alast = "xo", "ao"
    else:
        parts.append("".join(f"[v{i}]" for i in range(len(srcs))) + f"concat=n={len(srcs)}:v=1:a=0[xo]")
        last = "xo"
    maps = ["-map", f"[{last}]"]
    aargs = ["-an"]
    if any_audio:
        maps += ["-map", f"[{alast}]"]
        aargs = ["-c:a", "aac", "-b:a", "160k"]  # the chain resamples and mixes, so the join re-encodes its audio
    run([*inputs, "-filter_complex", ";".join(parts), *maps, *aargs, *H264, str(_out(out))])
    out_path = Path(out)
    plan = join_plan(srcs, infos, fades if spec is not None else fade, auds)
    manifest = {"tool": "join", "version": 1, "output": out_path.name, "fade": fade, "transition": transition,
                "curve": curve, **plan}
    if spec is not None:
        manifest["boundaries"] = [{"kind": kind, "transition": xfade, "seconds": f}
                                   for kind, xfade, f in spec]
    join_manifest_path(out_path).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return out_path


def _blend_boundary(parts: list, acc: str, nxt: str, i: int, at: float, fade: float, fps: float, curve: str) -> None:
    """One crossfade boundary built as an explicit blend, appended to `parts`: the accumulated stream's
    head (up to the overlap at `at`), the overlap itself — the accumulated stream's last `fade` seconds
    and the next part's first `fade` seconds blended per frame with weight curve(progress), progress
    running over the overlap's frames from the first (all accumulated) to the last (all next) — and the
    next part's remainder, concatenated. The three lengths are the xfade chain's own arithmetic
    (at + fade + the rest), so a curved join's total and boundaries are the linear one's. The blend
    filter's N stands one ahead of the overlap frame's own index (measured on this construction,
    2026-12-18: with weight curve(N/(frames-1)) the decoded means track curve((k+1)/(frames-1)) at
    overlap frame k, across the curve family), so the expression runs over (N-1)/(frames-1) and the
    frames land on the progress they name."""
    frames = max(2, round(fade * fps))
    w = _curve_expr(curve, f"clip((N-1)/{frames - 1:.3f},0,1)")
    parts.append(f"[{acc}]split[ach{i}][act{i}]")
    parts.append(f"[ach{i}]trim=end={at:.3f},setpts=PTS-STARTPTS[achh{i}]")
    parts.append(f"[act{i}]trim=start={at:.3f}:duration={fade:.3f},setpts=PTS-STARTPTS[actt{i}]")
    parts.append(f"[{nxt}]split[nxh{i}][nxr{i}]")
    parts.append(f"[nxh{i}]trim=duration={fade:.3f},setpts=PTS-STARTPTS[nxhh{i}]")
    parts.append(f"[nxr{i}]trim=start={fade:.3f},setpts=PTS-STARTPTS[nxrr{i}]")
    parts.append(f"[actt{i}][nxhh{i}]blend=all_expr='A*(1-{w})+B*{w}'[bl{i}]")
    parts.append(f"[achh{i}][bl{i}][nxrr{i}]concat=n=3:v=1:a=0[x{i}]")


# ---------------------------------------------------------------- the join manifest
# A join publishes the interval map of what it joined (issue #1115): any schedule built on a join — a finale's
# segment timing, a morph's arithmetic — reads this instead of re-deriving it from probed durations and fade math.
# The manifest also carries the join's audio account (issue #1083): each part's disposition and the plain-words
# state of the whole soundtrack, so a film's sound state is part of the join's own record.

MANIFEST_SUFFIX = "-join.json"
VERIFY_TOL = 0.25  # seconds; a boundary or a total further than this from the manifest is drift, not rounding


def join_manifest_path(out) -> Path:
    """Where the manifest of a joined clip lives: beside it, `<name>-join.json`."""
    p = Path(out)
    return p.with_name(p.stem + MANIFEST_SUFFIX)


def audio_account(auds: list) -> dict:
    """The plain-words audio account of a join, from each part's audio_info: {state, note}. The state is
    'all-present', 'none' or 'mixed'; a mixed set is named here — which parts are silent, and that their
    slots are padded with silence — never normalised away quietly."""
    n, k = len(auds), sum(1 for a in auds if a["present"])
    if k == 0:
        return {"state": "none", "note": "no part carries audio; the joined clip is silent because its parts are"}
    if k == n:
        return {"state": "all-present",
                "note": "every part carries audio; the soundtrack runs the full length of the joined clip"}
    silent = [f"part {i + 1}" for i, a in enumerate(auds) if not a["present"]]
    names = " and ".join(silent) if len(silent) == 2 else ", ".join(silent)
    return {"state": "mixed",
            "note": f"{k} of {n} parts carry audio; {names} {'is' if len(silent) == 1 else 'are'} silent, "
                    f"padded with silence so the soundtrack runs the full length — "
                    f"the mix is recorded here, not normalised away"}


def join_plan(srcs: list, infos: list, fade, auds: list | None = None) -> dict:
    """The interval map of a join: each part's [start, end] in the output and the output's total. Part i starts
    where part i-1 ends, less the crossfade the two share; with no fade the parts simply abut. `fade` is
    the uniform crossfade, or — a per-boundary join (issue #2544) — the list of each boundary's own
    fade, one per splice, which the parts' fade_in/fade_out then carry individually. When `auds`
    (each part's audio_info) is given, each part also records its audio disposition — 'present-reencoded'
    when its soundtrack is in the output (the join resamples and mixes its parts' audio and re-encodes
    it — never a stream copy; see join), 'absent' when it has none — and the plan carries the join's
    audio account (see audio_account). Manifests written before issue #1723 say 'present-copied' for
    the same disposition; verify_join still reads that word."""
    fades = (list(fade) if isinstance(fade, (list, tuple))
             else [fade] * max(0, len(infos) - 1))
    parts, at = [], 0.0
    for i, inf in enumerate(infos):
        start, end = at, at + inf["sec"]
        fade_out = fades[i] if i < len(infos) - 1 else 0.0
        part = {"index": i + 1, "source": str(srcs[i]), "sec": inf["sec"],
                "start": round(start, 3), "end": round(end, 3),
                "fade_in": fades[i - 1] if i else 0.0, "fade_out": fade_out}
        if auds is not None:
            part["audio"] = "present-reencoded" if auds[i]["present"] else "absent"
        parts.append(part)
        at = end - fade_out
    plan = {"total": round(parts[-1]["end"], 3), "parts": parts}
    if auds is not None:
        plan["audio"] = audio_account(auds)
    return plan


# ---------------------------------------------------------------- measuring a join in the clip itself
# verify_join's span and boundary checks used to be the manifest's arithmetic checked against itself
# (issue #1377): `end - start` against the manifest's own `sec`, one manifest timestamp subtracted from
# another — nothing in the clip at those times was sampled. The measure below decodes small grey
# thumbnails around each claimed boundary and reads the splice off the change between frames: a plain
# cut is one frame that changes hard, a fade is a run of frames that change more than the motion around
# them while the blend progresses. It is a picture measure, with a picture measure's limit — two parts
# that meet with no visible change (near-identical content across the splice) show no splice to read,
# and a change inside a part as hard as a splice can be mistaken for one; a boundary the frames do not
# settle is reported in the part's note as unmeasured, never silently passed as measured.

SPLICE_SIZE = (64, 36)  # the thumbnails a splice is measured on: a cut is plain at this size, and seconds of video decode in a blink


def _splice_diffs(path, t0: float, t1: float, fps: float) -> list[tuple[float, float]]:
    """[(time, change)] for the frames of the clip in (t0, t1]: each frame's mean absolute difference
    from the frame before it, on SPLICE_SIZE grey thumbnails decoded over just that window (a few frames
    before t0 are decoded too, so the first frame inside the window has a predecessor to differ from).
    A frame's time is counted from the decode's start at the clip's frame rate — input seeking lands on
    the first frame at or after the seek, so a time can be a frame out, far inside any tolerance verify
    works to."""
    w, h = SPLICE_SIZE
    start = max(0.0, t0 - 3.0 / fps)
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error",
                        "-ss", f"{start:.3f}", "-t", f"{t1 - start:.3f}", "-i", str(path),
                        "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                       capture_output=True)
    if p.returncode != 0:
        raise ClipError(f"cannot decode {path} to measure its splices")
    raw = np.frombuffer(p.stdout, dtype=np.uint8)
    n = raw.size // (w * h)
    if n < 2:
        return []
    frames = raw[:n * w * h].reshape(n, w * h).astype(np.int32)
    diffs = np.abs(np.diff(frames, axis=0)).mean(axis=1)
    return [(start + (k + 1) / fps, float(d)) for k, d in enumerate(diffs) if start + (k + 1) / fps > t0]


def _measure_splice(path, cs: float, ce: float, lo: float, hi: float, fps: float, tol: float,
                    others: list[tuple[float, float]]) -> tuple[float, float] | None:
    """Where the transition the manifest claims at [cs, ce] actually is in the clip, searched in (lo, hi]:
    (start, end) of the splice the frames show — one instant for a plain cut, the blend's run for a fade —
    or None when the clip shows no readable splice there. A run a neighbouring boundary's claim stands
    nearer to than this boundary's own claim is that boundary's splice, not this one's, and is not
    taken — however close the claims stand: two boundaries nearer than `tol` to each other, across a
    part shorter than the tolerance, each keep the run their own claim stands nearer to (issue #2907)."""
    samples = _splice_diffs(path, lo, hi, fps)
    if len(samples) < 2:
        return None
    base = float(np.percentile([d for _, d in samples], 75))
    thresh = max(2.0 * base, base + 1.5)
    runs: list[list[tuple[float, float]]] = []
    for t, d in samples:
        if d > thresh:
            if runs and t - runs[-1][-1][0] <= 1.5 / fps:
                runs[-1].append((t, d))
            else:
                runs.append([(t, d)])

    def interval(run: list[tuple[float, float]]) -> tuple[float, float]:
        peak = max(d for _, d in run)
        core = [t for t, d in run if d >= 0.5 * peak]  # the splice's heart, without a motion tail either side
        return (core[0], core[0]) if len(core) == 1 else (core[0] - 1.0 / fps, core[-1])

    cands = []
    for r in runs:
        iv = interval(r)
        own = abs(iv[0] - cs) + abs(iv[1] - ce)
        if any(abs(iv[0] - o[0]) + abs(iv[1] - o[1]) < own for o in others):
            continue
        cands.append(iv)
    if not cands:
        return None
    return min(cands, key=lambda iv: abs(iv[0] - cs) + abs(iv[1] - ce))


# ---------------------------------------------------------------- the frames at a join, against their sources
# The splice measure above reads a boundary's place off the clip's own frame-to-frame change; it never
# compares a frame's content with the part it claims to come from, so a join whose parts were swapped
# for different content of the same lengths — splices in the right places, wrong pictures — verified
# green. The Video B production's join verification (issue #1091: stage_exitverify in the finale build,
# and the join sampling in the composition records) proved a join the other way, off the frames
# themselves, and it is ported here in three measures. (1) Classification: at a boundary the manifest
# claims is a plain cut, every frame in a window around it is classified against the previous part's
# last frame and the next part's first frame — the two frames the cut stands between — and a frame
# that is far from BOTH is neither side's frame: a blend or a foreign frame at a cut that claims to be
# plain. (2) Source diffs: the window's frames, the clip's first frame and its last are each diffed
# against the source frame they claim to be (mean abs diff, and the share of pixels off by more than
# 8), the join samples of the production table. (3) The exit contract: when the caller names the
# expected exit frame — the frame a downstream build was made against — the clip's last frame must
# match it pixel for pixel, max diff 0, so a swapped tail segment cannot drift what follows.
# A diff sample fails when it is over FRAME_NOISE *and* over the source's own frame-to-frame change
# at that place: a re-encode through the join is not free (measured on this repo's joins: plain joins
# run to a mean of about 1.5 on patterned content, crossfade joins to about 4.5, the extra pass the
# blend chain makes), and the production table judged its one large sample the same way — the frame
# matched its source an order of magnitude closer than either of the source's neighbours. A sample
# under either yardstick is at encode-noise level; a swap of near-identical content is under both,
# and is this measure's stated limit, not a pass it hides. Classification carries its own limit: a
# side whose frames change by more than CLASSIFY_TOL across the window cannot be stood for by its
# boundary frame, so that boundary's classification is reported unmeasured, in the splice measure's
# grain — never silently passed as measured. Frames are decoded in order and counted off the decoder
# (the seqextract discipline), each source presented as the join presents it — the join's own
# normalisation of size, padding and rate — so an index in the joined clip names the source frame
# the join took there.

FRAME_NOISE = 4.0  # a mean abs diff a re-encode through the join can explain on its own; a sample must also beat the source's own frame-to-frame change to fail (see above)
CLASSIFY_TOL = 12.0  # the production exit verify's bound: a frame further than this from both sides' boundary frames is neither side's frame
BOUNDARY_WINDOW = 0.4  # seconds of frames examined either side of a boundary (the production exit verify's window)


def _decode_frames(path, keep: set, vf: str | None = None, tail: int = 0) -> tuple[dict, int, object]:
    """Decode a clip's frames in order, counting them off the decoder (never a frame-counting filter),
    and retain the frames whose indexes are in `keep`, plus a rolling tail of the last `tail` frames.
    Returns ({index: frame}, frame count, last frame or None). Frames are int32 RGB arrays at the
    size `vf` leaves them (the caller keeps every side at one size); with no `vf` the frames are the
    file's own. A decode that ends mid-frame is a ClipError, as in seqextract."""
    got = info(path)
    w, h = got["w"], got["h"]
    fsz = w * h * 3
    frames: dict[int, np.ndarray] = {}
    rolling: dict[int, np.ndarray] = {}
    last = None
    n = 0
    leftover = 0
    args = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-fps_mode", "passthrough"]
    if vf:
        args += ["-vf", vf]
    args += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    with tempfile.TemporaryFile() as errlog:
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errlog)
        try:
            while True:
                buf = p.stdout.read(fsz)
                if len(buf) < fsz:
                    leftover = len(buf)
                    break
                frame = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3).astype(np.int32)
                if n in keep:
                    frames[n] = frame
                if tail:
                    rolling[n] = frame
                    rolling.pop(n - tail, None)
                last = frame
                n += 1
        finally:
            p.stdout.close()
            p.wait()
        if leftover:
            raise ClipError(f"cannot decode {path} to check its frames: the decode ended mid-frame "
                            f"after {n} frames — the file is truncated, or its frames change size "
                            f"after the first frame's {w}x{h}")
        if p.returncode != 0:
            errlog.seek(0)
            tail_txt = errlog.read().decode("utf-8", "replace").strip().splitlines()
            raise ClipError(f"cannot decode {path} to check its frames: {(tail_txt or ['ffmpeg failed'])[-1]}")
    frames.update(rolling)
    return frames, n, last


def _presented(path, w: int, h: int, fps: float, half: int) -> tuple[dict, int]:
    """A join part's frames as the join presents them — the join's own normalisation (fitted to the
    output size, padded, at the output rate) — retaining the first `half`+1 and the last `half`+1
    indexes, the frames a boundary check reads. Returns ({index: frame}, presented frame count)."""
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
          f"setsar=1,fps={fps},format=rgb24")
    frames, n, _ = _decode_frames(path, set(range(half + 1)), vf=vf, tail=half + 1)
    return frames, n


def _frame_diff(a, b) -> tuple[float, float]:
    """(mean abs diff, share of pixels off by more than 8 in any channel) between two frames —
    the two numbers the production join table recorded for every sample."""
    d = np.abs(a - b)
    return float(d.mean()), float((d.max(axis=2) > 8).mean() * 100.0)


def _join_frame_checks(path, parts, splices, got, fades, window: float) -> dict:
    """The frame-content checks of verify_join (see the section note): per boundary, the window
    frames' source diffs and — at a claimed plain cut — their classification; plus the clip's first
    and last frames against the first and last parts' sources. Returns the report's `samples` and
    `boundaries`, with problems and notes keyed by part index for verify_join to fold in. A boundary
    whose parts' sources are not both on disk is noted unchecked, not measured. `fades` is the
    join's crossfade — one number for a uniform join, or each boundary's own (issue #2544)."""
    if not isinstance(fades, (list, tuple)):
        fades = [fades] * max(0, len(parts) - 1)
    fps = got["fps"]
    w, h = got["w"], got["h"]
    half = max(2, round(window * fps))
    samples: list[dict] = []
    boundaries: list[dict] = []
    problems_by: dict[int, list[str]] = {}
    notes_by: dict[int, list[str]] = {}

    def name(i: int) -> str:
        return f"part {parts[i].get('index', i + 1)} ({Path(str(parts[i].get('source', ''))).name})"

    # The joined frames every check reads: frame 0, the last frame, and each boundary's window.
    anchors: list[int] = []
    for i in range(len(parts) - 1):
        meas = splices.get(i)
        if fades[i] == 0 and meas and meas[0] == meas[1]:
            # The cut the frames show: its first next-part frame — the first frame at or after the
            # splice time. A splice time is a diff's time, counted from the decode's seek (see
            # _splice_diffs), and it can lag the later frame's own time by up to a frame, so the
            # frame nearest the time can be the last previous-part frame; the first frame at or
            # after it is the next part's, by the measure's own arithmetic (issue #2907).
            anchors.append(int(math.ceil(meas[0] * fps - 1e-6)))
        else:
            anchors.append(round(float(parts[i + 1]["start"]) * fps))
    keep: set[int] = {0}
    for i, b in enumerate(anchors):
        lo = round(float(parts[i + 1]["start"]) * fps) if fades[i] else b
        hi = round(float(parts[i]["end"]) * fps) if fades[i] else b
        keep.update(range(max(0, min(lo, b) - half), min(lo, b)))
        keep.update(range(max(0, b), hi + half))
    clip_problem = None
    try:
        joined, total_frames, last_frame = _decode_frames(path, keep, tail=1)
    except ClipError as exc:
        joined, total_frames, last_frame = {}, 0, None
        clip_problem = (f"the clip's own frames could not be decoded ({exc}) — "
                        f"the frame checks did not run")

    presented: dict[int, tuple[dict, int] | None] = {}
    decode_failed: dict[int, str] = {}

    def part_frames(i: int):
        if i not in presented:
            src = Path(str(parts[i].get("source", "")))
            if not src.is_file():
                presented[i] = None
            else:
                try:
                    presented[i] = _presented(src, w, h, fps, half)
                except ClipError as exc:
                    # A source that stands on disk but will not decode is not
                    # "not on disk" (issue #2838: a dead frame read reported
                    # every present source so, and the verdict stayed green):
                    # the failure is a problem on the part, with its ground.
                    presented[i] = None
                    decode_failed[i] = str(exc)
        return presented[i]

    def sample(frame_idx: int, part_i: int, src_idx: int, frames: dict) -> None:
        if frame_idx not in joined or src_idx not in frames:
            return
        mean, pct = _frame_diff(joined[frame_idx], frames[src_idx])
        yard = 0.0
        for m in (src_idx - 1, src_idx + 1):
            if m in frames:
                yard = max(yard, _frame_diff(frames[src_idx], frames[m])[0])
        ok = not (mean > FRAME_NOISE and mean > yard)
        samples.append({"frame": frame_idx, "part": parts[part_i].get("index", part_i + 1),
                        "source_frame": src_idx, "mean": round(mean, 3), "pct_over_8": round(pct, 2),
                        "ok": ok})
        if not ok:
            problems_by.setdefault(part_i, []).append(
                f"frame {frame_idx} differs from its source frame {src_idx} by a mean of {round(mean, 2)} "
                f"({round(pct, 2)}% of pixels off by more than 8) — over the encode-noise threshold of "
                f"{FRAME_NOISE} and over the source's own frame-to-frame change of {round(yard, 2)} there; "
                f"the frame in the clip is not the frame its part's source holds there")

    if total_frames:
        first = part_frames(0)
        if first is not None:
            sample(0, 0, 0, first[0])
        lastp = part_frames(len(parts) - 1)
        if lastp is not None and lastp[1]:
            sample(total_frames - 1, len(parts) - 1, lastp[1] - 1, lastp[0])

    for i in range(len(parts) - 1):
        b = anchors[i]
        entry: dict = {"after": parts[i].get("index", i + 1), "frame": b}
        fa, fb = part_frames(i), part_frames(i + 1)
        if fa is None or fb is None:
            failed = [j for j in (i, i + 1) if j in decode_failed]
            if failed:
                entry["note"] = ("a part's source stands on disk but its frames could not be "
                                  "decoded; the boundary's frames are unmeasured")
                notes_by.setdefault(i, []).append(
                    "the frames at its boundary with the next part are unchecked — a part's "
                    "source stands on disk but could not be decoded")
            else:
                notes_by.setdefault(i, []).append(
                    "the frames at its boundary with the next part are unchecked — a part's source is not on disk")
                entry["note"] = "a part's source is not on disk; the boundary's frames are unmeasured"
            boundaries.append(entry)
            continue
        aframes, na = fa
        bframes, nb = fb
        a0 = round(float(parts[i]["start"]) * fps)
        if fades[i]:
            a_from = max(a0, round(float(parts[i + 1]["start"]) * fps) - half)
            a_to = round(float(parts[i + 1]["start"]) * fps)
            b_from, b_to = round(float(parts[i]["end"]) * fps), round(float(parts[i]["end"]) * fps) + half
        else:
            a_from, a_to = max(a0, b - half), b
            b_from, b_to = b, b + half
        for k in range(a_from, a_to):
            sample(k, i, k - a0, aframes)
        for k in range(b_from, min(b_to, total_frames)):
            sample(k, i + 1, k - b, bframes)
        if fades[i]:
            entry["note"] = ("the boundary is a claimed crossfade; its frames are blends by claim, "
                             "so no classification is read there — the frames either side are diffed "
                             "against their sources above")
        elif na and nb and (na - 1) in aframes and 0 in bframes:
            ref_a, ref_b = aframes[na - 1], bframes[0]
            far_a = aframes.get(max(0, na - half))
            far_b = bframes.get(min(half - 1, nb - 1))
            drift_a = _frame_diff(ref_a, far_a)[0] if far_a is not None else 0.0
            drift_b = _frame_diff(ref_b, far_b)[0] if far_b is not None else 0.0
            if drift_a > CLASSIFY_TOL or drift_b > CLASSIFY_TOL:
                side = name(i) if drift_a > CLASSIFY_TOL else name(i + 1)
                entry["note"] = (f"{side}'s frames change by {round(max(drift_a, drift_b), 2)} across the "
                                 f"window — more than the {CLASSIFY_TOL} a boundary frame can stand for — "
                                 f"so the classification at this boundary is unmeasured")
                notes_by.setdefault(i, []).append(
                    "the classification at its boundary with the next part is unmeasured: a side's frames "
                    "move too fast across the window for its boundary frame to stand for them")
            else:
                rows, bad = [], []
                # The window is bounded by the parts' own spans in the clip: it opens at the
                # previous boundary's anchor (part i's first frame there) and closes at the next
                # boundary's anchor (part i+1's last frame), the clip's ends at the extremes —
                # a part shorter than the window classifies within itself, and no frame is read
                # at a boundary it does not belong to (issue #2907).
                win_lo = max(b - half, anchors[i - 1] if i else 0)
                win_hi = min(b + half, anchors[i + 1] if i + 1 < len(anchors) else total_frames)
                for k in range(win_lo, win_hi):
                    if k not in joined:
                        continue
                    da, _ = _frame_diff(joined[k], ref_a)
                    db, _ = _frame_diff(joined[k], ref_b)
                    clean = min(da, db) <= CLASSIFY_TOL
                    rows.append({"frame": k, "side": parts[i].get("index", i + 1) if da < db
                                 else parts[i + 1].get("index", i + 2),
                                 "diff_prev": round(da, 2), "diff_next": round(db, 2), "clean": clean})
                    if not clean:
                        bad.append(k)
                        problems_by.setdefault(i, []).append(
                            f"frame {k} at its boundary with the next part is neither side's frame: a mean "
                            f"diff of {round(da, 2)} to {name(i)}'s last frame and {round(db, 2)} to "
                            f"{name(i + 1)}'s first frame, both over the {CLASSIFY_TOL} a frame may differ "
                            f"from a side it belongs to — a blend or a foreign frame at a cut the manifest "
                            f"claims is plain")
                entry["classification"] = {"frames": rows, "ok": not bad}
        boundaries.append(entry)
    for i, ground in decode_failed.items():
        problems_by.setdefault(i, []).append(
            f"its source stands on disk at {parts[i].get('source')} but its frames could not "
            f"be decoded ({ground}) — the frame checks against it did not run")
    return {"samples": samples, "boundaries": boundaries, "last_frame": last_frame,
            "problems_by": problems_by, "notes_by": notes_by,
            **({"clip_problem": clip_problem} if clip_problem else {})}


def verify_join(path, manifest=None, tol: float = VERIFY_TOL, exit_frame=None, window: float = BOUNDARY_WINDOW) -> dict:
    """Check a joined clip against the manifest its join published. Re-probes the clip: its total against the
    manifest's, each part's span against its recorded length, each boundary against the recorded fade, the last
    part's end against the total, and — where a part's source is still on disk — the source's length against the
    span it was given. The spans and boundaries are measured in the clip itself, not just checked against the
    manifest's own arithmetic: the frames around every claimed boundary are decoded and the splice read off
    them (see _measure_splice), so a manifest that is self-consistent but wrong about the clip — a boundary
    moved, the total kept — fails, naming the part. A boundary whose splice the frames do not show is named
    in the part's note as unmeasured. At a boundary the manifest records as a curved crossfade (its `curve`
    is not linear), the splice's edges are not held to the recorded span: a curved blend's weak ends change
    the frames by less than the measure's floor by construction, so the frames show only its strong run —
    the check there is containment (the run the frames show lies inside the recorded span, or the part
    fails) and the span's edges stand unmeasured, named in the part's note. The frames themselves are measured too, where the parts' sources are
    on disk (see _join_frame_checks): the window frames at each boundary, the first frame and the last are
    diffed against the source frames they claim to be, and at a claimed plain cut the window frames are
    classified against the two sides' boundary frames — so a part swapped for different content of the same
    length fails on its frames, not on its lengths. A source that stands on disk but will not decode is a
    problem on its part, with the decode's ground — never a "not on disk" note (issue #2838) — and the
    report's `unchecked` names every check that did not run, at the verdict's own level. When `exit_frame` names an expected exit frame (an
    image file), the clip's last frame is held to it under a max-diff-0 contract. The soundtrack is checked
    too: a manifest that records audio fails a clip whose audio stream is gone or does not run the full
    length (decode-verified), and a manifest that records none fails a clip that has gained one. Returns a
    report dict; `ok` is False and `problems` names every part that moved."""
    path = Path(path)
    mpath = Path(manifest) if manifest else join_manifest_path(path)
    if not mpath.is_file():
        raise ClipError(f"no join manifest at {mpath} (a manifest is written beside a clip by `dd clip join`)")
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise ClipError(f"cannot read the join manifest at {mpath}: {e}") from None
    parts = data.get("parts") or []
    if not parts:
        raise ClipError(f"the join manifest at {mpath} names no parts")
    fade, total = float(data.get("fade") or 0.0), float(data.get("total") or 0.0)
    curve = str(data.get("curve") or "linear")
    curved = fade > 0 and curve != "linear"
    # A per-boundary join (issue #2544) records its boundaries in the
    # manifest; each boundary's own fade — its recorded length where
    # it crossfades, none where it splices — is what its parts'
    # overlap and its frame checks are held to. A manifest without
    # the record is the uniform join's: every boundary at `fade`.
    recorded = data.get("boundaries")
    if isinstance(recorded, list) and len(recorded) == len(parts) - 1:
        bfades = [float(b.get("seconds") or 0.0) if isinstance(b, dict)
                  and b.get("transition") else 0.0 for b in recorded]
    else:
        bfades = [fade] * max(0, len(parts) - 1)
    got = info(path)
    problems: list[str] = []
    if abs(got["sec"] - total) > tol:
        problems.append(f"the clip is {got['sec']} s long but the manifest's total is {total} s")
    # Each interior boundary measured in the clip itself, once, before the per-part checks use the measures:
    # boundary i (between parts i and i+1) maps to the (start, end) of the splice the frames show there.
    splices: dict[int, tuple[float, float] | None] = {}
    if got["fps"] > 0:
        reach = max(2.0, 4 * tol)
        claims = [(float(p["start"]), float(p["end"])) for p in parts]
        for i in range(len(parts) - 1):
            cs, ce = claims[i + 1][0], claims[i][1]
            lo = max(claims[i - 1][1] if i else 0.0, cs - reach)
            hi = min(claims[i + 2][0] if i + 2 < len(parts) else got["sec"], ce + reach)
            others = [(claims[j + 1][0], claims[j][1]) for j in (i - 1, i + 1) if 0 <= j < len(parts) - 1]
            splices[i] = (_measure_splice(path, cs, ce, lo, hi, got["fps"], tol, others)
                          if hi - lo > 2 / got["fps"] else None)
    # The frame-content checks, measured once against the parts' sources (see _join_frame_checks);
    # their problems and notes fold into each part's entry in the loop below.
    fchecks = (_join_frame_checks(path, parts, splices, got, bfades, window)
               if got["fps"] > 0 else {"samples": [], "boundaries": [], "last_frame": None,
                                       "problems_by": {}, "notes_by": {}})
    if fchecks.get("clip_problem"):
        problems.append(fchecks["clip_problem"])
    checked = []
    for i, part in enumerate(parts):
        name = f"part {part.get('index', i + 1)} ({Path(str(part.get('source', ''))).name})"
        errs, notes = [], []
        start, end, sec = float(part["start"]), float(part["end"]), float(part["sec"])
        if i == 0 and abs(start) > tol:
            errs.append(f"starts at {start} s, not at 0")
        if abs((end - start) - sec) > tol:
            errs.append(f"its span is {round(end - start, 3)} s, not its recorded length of {sec} s")
        if i + 1 < len(parts):
            overlap = end - float(parts[i + 1]["start"])
            if abs(overlap - bfades[i]) > tol:
                errs.append(f"it overlaps the next part by {round(overlap, 3)} s, not the {bfades[i]} s fade")
        elif abs(end - total) > tol:
            errs.append(f"it ends at {end} s, not at the manifest's total of {total} s")
        # The clip's own account of this part: where its splices are in the frames, and the span they give it.
        # A curved crossfade's splice edges are its strong run, not its ends (see the docstring), so they
        # give no span: the span legs read None for them, and the boundary is read by containment instead.
        mstart = 0.0 if i == 0 else (splices[i - 1][0] if splices.get(i - 1) and not curved else None)
        mend = got["sec"] if i == len(parts) - 1 else (splices[i][1] if splices.get(i) and not curved else None)
        if i + 1 < len(parts):
            meas = splices.get(i)
            if meas is None:
                notes.append("its splice with the next part is not readable in the clip; that boundary is unmeasured")
            elif curved:
                if meas[0] < float(parts[i + 1]["start"]) - tol or meas[1] > end + tol:
                    errs.append(f"the clip's transition to the next part runs from {round(meas[0], 3)} s "
                                f"to {round(meas[1], 3)} s, outside the {float(parts[i + 1]['start'])} s "
                                f"to {end} s span the manifest records for its {curve} crossfade")
                else:
                    notes.append(f"its splice with the next part is read by containment against its {curve} "
                                 "curve: the frames show the transition's strong run inside the recorded "
                                 "span, and a curved blend's weak ends run under the splice measure's "
                                 "floor, so the span's edges are unmeasured")
            elif abs(meas[0] - float(parts[i + 1]["start"])) > tol or abs(meas[1] - end) > tol:
                if bfades[i] == 0 and meas[0] == meas[1]:
                    errs.append(f"the clip cuts to the next part at {round(meas[0], 3)} s, "
                                f"not the {float(parts[i + 1]['start'])} s the manifest records")
                else:
                    errs.append(f"the clip's transition to the next part runs from {round(meas[0], 3)} s "
                                f"to {round(meas[1], 3)} s, not the {float(parts[i + 1]['start'])} s "
                                f"to {end} s the manifest records")
        if mstart is not None and mend is not None:
            if abs((mend - mstart) - sec) > tol:
                errs.append(f"its span in the clip is {round(mend - mstart, 3)} s, "
                            f"not its recorded length of {sec} s")
        elif len(parts) > 1:
            notes.append("its span could not be measured in the clip")
        src = Path(str(part.get("source", "")))
        if src.is_file():
            ssec = info(src)["sec"]
            if abs(ssec - sec) > tol:
                errs.append(f"its source is {ssec} s long now, not the {sec} s the manifest recorded")
            if part.get("audio") in ("present-reencoded", "present-copied", "absent"):
                snow = audio_info(src)["present"]
                if part["audio"] in ("present-reencoded", "present-copied") and not snow:
                    errs.append(f"the manifest recorded its audio as {part['audio']} but its source has no audio stream now")
                elif part["audio"] == "absent" and snow:
                    errs.append("the manifest recorded it as silent but its source carries audio now")
        else:
            notes.append("source not on disk; its length is unchecked")
        errs += fchecks["problems_by"].get(i, [])
        notes += fchecks["notes_by"].get(i, [])
        problems += [f"{name}: {e}" for e in errs]
        entry = {"index": part.get("index", i + 1), "source": part.get("source"), "start": part["start"],
                 "end": part["end"], "problems": errs, **({"note": "; ".join(notes)} if notes else {})}
        if mstart is not None:
            entry["clip_start"] = round(mstart, 3)
        if mend is not None:
            entry["clip_end"] = round(mend, 3)
        checked.append(entry)
    # The exit contract, when the caller names the expected exit frame: the clip's last frame must
    # be that frame pixel for pixel (max diff 0), so a swapped tail cannot drift what a downstream
    # build was made against. Unnamed, no contract is read — the last frame is still diffed against
    # the last part's source above, at encode-noise level.
    exit_res = None
    if exit_frame is not None:
        ep = Path(exit_frame)
        exit_res = {"expected": str(ep), "ok": False}
        if fchecks["last_frame"] is None:
            exit_res["note"] = "the clip's frames could not be decoded; its exit frame is unmeasured"
        elif not ep.is_file():
            exit_res["note"] = "the expected exit frame is not on disk"
            problems.append(f"the exit frame: the expected exit frame {ep} is not on disk")
        else:
            want = np.asarray(Image.open(ep).convert("RGB")).astype(np.int32)
            lf = fchecks["last_frame"]
            if want.shape != lf.shape:
                exit_res["note"] = (f"the expected exit frame is {want.shape[1]}x{want.shape[0]}, "
                                    f"the clip's frames are {lf.shape[1]}x{lf.shape[0]}")
                problems.append(f"the exit frame: the expected exit frame is {want.shape[1]}x{want.shape[0]} "
                                f"but the clip's frames are {lf.shape[1]}x{lf.shape[0]} — it cannot be "
                                f"this clip's exit frame")
            else:
                d = np.abs(lf - want)
                mx, mean = int(d.max()), float(d.mean())
                exit_res.update({"max": mx, "mean": round(mean, 3), "ok": mx == 0})
                if mx:
                    problems.append(f"the exit frame: the clip's last frame differs from the expected exit "
                                    f"frame {ep.name} by up to {mx} (mean {round(mean, 2)}); the contract is "
                                    f"a max diff of 0 — what follows this clip was built against another "
                                    f"exit frame")
    acct = data.get("audio")
    if acct is None:
        audio_res = {"state": "unrecorded",
                     "note": "the manifest predates audio accounting; the soundtrack is unchecked"}
    else:
        aerrs = []
        state = acct.get("state")
        if state in ("all-present", "mixed"):
            if not got["audio"]:
                aerrs.append("the manifest records a soundtrack but the clip has no audio stream — "
                             "the audio was stripped after the join")
            else:
                chk = decode_check(path)
                if not chk["ok"]:
                    aerrs += chk["problems"]
                elif abs(chk["audio_sec"] - total) > tol:
                    aerrs.append(f"the soundtrack runs {chk['audio_sec']} s but the joined clip is {total} s — "
                                 f"it does not run the full length")
        elif state == "none" and got["audio"]:
            aerrs.append("the manifest records no audio in any part but the clip has an audio stream — "
                         "it was added after the join")
        problems += aerrs
        audio_res = {**acct, "problems": aerrs}
    # The verdict's own account of what it did not measure (issue #2838): every
    # part note that names an unmeasured or unchecked check stands here at the
    # report's own level, so a green `ok` never silently covers a check that
    # did not run — the reader sees the uncovered set without opening each part.
    unchecked = [f"part {e['index']}: {e['note']}" for e in checked if e.get("note")]
    if audio_res.get("state") == "unrecorded":
        unchecked.append(f"the soundtrack: {audio_res['note']}")
    return {"ok": not problems, "clip": str(path), "manifest": str(mpath), "tol": tol,
            "probed_sec": got["sec"], "manifest_sec": total, "parts": checked, "audio": audio_res,
            "boundaries": fchecks["boundaries"], "samples": fchecks["samples"],
            "unchecked": unchecked,
            **({"exit": exit_res} if exit_res is not None else {}),
            "problems": problems}


# ---------------------------------------------------------------- a clip's internal continuity
# A generated clip is one file but not necessarily one scene (issue #1208): a generated clip can pass
# from one unrelated scene to another mid-clip — scene, palette, lighting and camera all change — and
# nothing in the file's metadata says so, so a consumer that loops or excerpts the clip inherits a
# scene jump it cannot see coming. The read below scans the whole clip the way _measure_splice reads
# a splice: small thumbnails decoded at a few frames a second, measured two ways against the clip
# itself. The frame-to-frame change finds the fast boundaries: one frame that changes hard is a cut;
# a run of frames that change more than the motion around them is a blend. The palette each frame
# holds finds the slow ones: a generated clip often morphs between its scenes over a second or more,
# no single frame changing much, while the palette travels the whole way — so each frame's mean
# colour is also compared with the palette a second earlier, and a stretch where that distance stays
# high, between two settled palettes that differ, is a shift, its span read off the palette's own
# journey. (A flash fails that test honestly: the palette leaves and returns to the same anchor, so
# there is no second scene to name.) Each scene the scan finds is reported with the palette it
# holds, so the boundaries a clip carries become part of its record and an excerpt can be chosen
# knowingly. It is a picture measure, with a picture measure's limits: a change between two
# near-identical scenes shows nothing to read, and a change inside a scene as hard as a cut (a whip
# pan) reads as one — a boundary the frames do not show is not reported, never invented.

CONTINUITY_RATE = 8  # thumbnails a second the scan reads: a cut is plain at this rate, and even a long clip decodes in seconds


def _continuity_frames(path, rate: int) -> tuple[list[float], np.ndarray]:
    """(times, frames) of a whole clip as SPLICE_SIZE colour thumbnails sampled `rate` times a second:
    frame k is the picture at k / rate seconds, so the change into it is read at that time."""
    w, h = SPLICE_SIZE
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-i", str(path),
                        "-vf", f"fps={rate},scale={w}:{h},format=rgb24", "-f", "rawvideo", "-"],
                       capture_output=True)
    if p.returncode != 0:
        raise ClipError(f"cannot decode {path} to read its continuity")
    raw = np.frombuffer(p.stdout, dtype=np.uint8)
    n = raw.size // (w * h * 3)
    frames = raw[:n * w * h * 3].reshape(n, w * h, 3).astype(np.int32)
    return [k / rate for k in range(n)], frames


def continuity(path, rate: int = CONTINUITY_RATE) -> dict:
    """Read a clip's internal continuity: the scene boundaries inside it, each with its time, and the
    scenes between them, each with the palette it holds (its mean colour and brightness). A boundary
    is a `cut` — one frame changes hard — a `blend` — a run of frames changes more than the motion
    around them, the way a crossfade between two scenes does — or a `shift` — the palette travels
    from one settled palette to a different one over a span of frames, the way a generated clip
    morphs between scenes; a boundary's `change` is the size of the change in its own measure (the
    peak frame-to-frame change for a cut or blend, the palette distance travelled for a shift).
    Returns a report dict; `ok` is True when the clip is one scene throughout, and `note` says the
    read in plain words."""
    if rate < 1:
        raise ValueError("rate must be at least 1 frame a second")
    path = Path(path)
    got = info(path)
    times, frames = _continuity_frames(path, rate)
    if len(frames) < 2:
        return {"ok": True, "clip": str(path), "sec": got["sec"], "fps": got["fps"], "cuts": [],
                "segments": [], "note": "the clip is too short to read for internal cuts"}
    means = frames.mean(axis=1)  # each frame's mean colour, (n, 3)
    diffs = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))  # diffs[k - 1] is the change into frame k
    base = float(np.percentile(diffs, 75))
    thresh = max(2.0 * base, base + 1.5)
    runs: list[list[int]] = []  # runs of step indexes; step k is the change into frame k, at times[k]
    for k, d in enumerate(diffs, start=1):
        if d > thresh:
            if runs and k - runs[-1][-1] <= 2:  # adjacent, or one quiet step inside a blend
                runs[-1].append(k)
            else:
                runs.append([k])
    cuts = []
    for r in runs:
        peak = round(float(max(diffs[k - 1] for k in r)), 1)
        if len(r) == 1:
            cuts.append({"kind": "cut", "at": round(times[r[0]], 3), "change": peak})
        else:
            cuts.append({"kind": "blend", "from": round(times[r[0] - 1], 3), "to": round(times[r[-1]], 3),
                         "change": peak})
    # The slow boundaries, from the palette's own journey: each frame's mean colour against the
    # palette a second (rate frames) earlier. Inside one scene that distance stays near the clip's
    # own wobble however busy the motion is; while the palette travels it stays high for the whole
    # journey plus the look-back, so a region's anchors — the settled palettes either side — decide
    # whether a second scene exists at all, and the journey's 10%-to-90% stretch is its span.
    look = rate
    dist = np.array([np.abs(means[k] - means[k - look]).mean() if k >= look else 0.0
                     for k in range(len(means))])
    dbase = float(np.median(dist))
    dthresh = max(4.0 * dbase, dbase + 8.0)
    regions: list[list[int]] = []
    for k, d in enumerate(dist):
        if d > dthresh:
            if regions and k - regions[-1][-1] <= 2:
                regions[-1].append(k)
            else:
                regions.append([k])
    for r in regions:
        before = means[max(0, r[0] - look):r[0]]
        after = means[r[-1] + 1:r[-1] + 1 + look]
        if not len(before) or not len(after):
            continue
        anchor_b, anchor_a = before.mean(axis=0), after.mean(axis=0)
        travel = float(np.abs(anchor_a - anchor_b).mean())
        if travel < dthresh + 4.0:  # the palette came back to its anchor (a flash, a dip): no second scene
            continue
        journey = [float(np.abs(m - anchor_b).mean()) / travel for m in means]
        lo_k = next((k for k in range(max(0, r[0] - look), r[-1] + 1) if journey[k] >= 0.1), r[0])
        hi_k = next((k for k in range(lo_k, min(len(means), r[-1] + look + 1)) if journey[k] >= 0.9), r[-1])
        s_from, s_to = times[lo_k], times[hi_k]
        # The fast read may already hold this boundary (a cut or blend fires the palette read too).
        if any(not (s_to < (c["at"] if c["kind"] == "cut" else c["from"]) - 1.0 / rate
                    or s_from > (c["at"] if c["kind"] == "cut" else c["to"]) + 1.0 / rate) for c in cuts):
            continue
        cuts.append({"kind": "shift", "from": round(s_from, 3), "to": round(s_to, 3),
                     "change": round(travel, 1)})
    cuts.sort(key=lambda c: c["at"] if c["kind"] == "cut" else c["from"])
    spans, start = [], 0.0
    for c in cuts:
        lo, hi = (c["at"], c["at"]) if c["kind"] == "cut" else (c["from"], c["to"])
        spans.append((start, lo))
        start = hi
    spans.append((start, float(got["sec"])))
    segments = []
    for s, e in spans:
        sel = [m for t, m in zip(times, means) if s <= t < e]
        if not sel:  # a scene shorter than the sampling step: the frame nearest its start stands for it
            sel = [means[min(range(len(times)), key=lambda k: abs(times[k] - s))]]
        avg = np.mean(sel, axis=0)
        segments.append({"start": round(s, 3), "end": round(e, 3),
                         "colour": [int(round(c)) for c in avg], "brightness": round(float(avg.mean()), 1)})

    def named(c) -> str:
        if c["kind"] == "cut":
            return f"a cut at {c['at']:g} s"
        if c["kind"] == "blend":
            return f"a blend from {c['from']:g} s to {c['to']:g} s"
        return f"a palette shift from {c['from']:g} s to {c['to']:g} s"

    note = ("one scene throughout: no internal cut, blend or palette shift" if not cuts
            else f"{len(segments)} scenes: " + "; ".join(named(c) for c in cuts))
    return {"ok": not cuts, "clip": str(path), "sec": got["sec"], "fps": got["fps"],
            "cuts": cuts, "segments": segments, "note": note}


# ---------------------------------------------------------------- matching colour across a cut
# Continuity reads a clip's palette drift and corrects none of it (issue #2076): mixed-source
# footage — renders, generated plates, captures across builds — always drifts, and a read-only
# proof beside a missing correction leaves the agent holding a measurement and a hand-rolled fix.
# The match below is the stills' colour-lock discipline carried to moving footage: a reference
# footing (a master when one is given — here a reference clip or frame — and the first scene when
# none is), a correction computed from the measured palettes, and the read itself as the proof.
# Each scene continuity finds is matched onto the footing by one per-channel affine — a gain and
# an offset per channel — computed from the scene's measured mean and spread over continuity's own
# sampled frames, so the numbers the correction is built from are the numbers the read reports.
# The affine is applied as a per-channel lookup enabled on the scene's span; a transition span
# (a blend, a palette shift) takes the correction of the scene it leads into, so every frame is
# corrected exactly once. The result carries the account, measured off the delivered file over
# the same spans — each scene's palette and its distance to the footing, before and after — never
# the correction's own arithmetic. It is a statistics match, with a statistics match's limits:
# it puts scenes on a shared footing (mean and spread per channel), it does not grade a scene's
# internal shading, and two scenes of different content keep their difference — only the footing
# they stand on is shared.

MATCH_GAIN_LO, MATCH_GAIN_HI = 0.25, 4.0  # a scene's per-channel gain is clamped to this span: past it the "match" is manufacturing a picture
MATCH_FLAT = 1.0  # a channel spread under this many levels has no spread to match: the channel takes the offset only


def _span_stats(times, frames, start: float, end: float) -> tuple[np.ndarray, np.ndarray]:
    """(mean, spread) per channel over the sampled frames whose time falls in [start, end) —
    the same frames continuity reads, so the stats are the read's own. A span holding no sampled
    frame is stood for by the frame nearest its start (continuity's own rule for a short scene)."""
    sel = [k for k, t in enumerate(times) if start <= t < end]
    if not sel:
        sel = [min(range(len(times)), key=lambda k: abs(times[k] - start))]
    px = frames[sel].reshape(-1, 3).astype(np.float64)
    return px.mean(axis=0), px.std(axis=0)


def _ref_stats(ref) -> tuple[np.ndarray, np.ndarray, str]:
    """(mean, spread, where it came from) of a reference footing: a still's visible pixels, or a
    clip's whole-clip palette over continuity's own sampling of it."""
    ref = Path(ref)
    arr = None
    try:
        with Image.open(ref) as im:
            im.load()
            arr = np.asarray(im.convert("RGBA"), dtype=np.float64)
    except (OSError, ValueError):
        arr = None
    if arr is not None:
        px = arr.reshape(-1, 4)
        px = px[px[:, 3] > 0][:, :3]
        if not len(px):
            raise ValueError(f"{ref} is fully transparent — it holds no colour to match onto")
        return px.mean(axis=0), px.std(axis=0), f"the frame {ref.name}"
    times, frames = _continuity_frames(ref, CONTINUITY_RATE)
    if not len(frames):
        raise ClipError(f"cannot decode {ref} to read its colours")
    px = frames.reshape(-1, 3).astype(np.float64)
    return px.mean(axis=0), px.std(axis=0), f"the clip {ref.name}"


def colourmatch(path, out, ref=None, strength: float = 1.0) -> tuple[Path, dict]:
    """Bring a clip's scenes onto one colour footing and write the matched clip to `out`.

    The scenes are continuity's own read of the clip. The footing is `ref` when one is given —
    a reference clip (its whole-clip palette) or a still frame (its palette) — and the clip's
    own first scene when none is, the stills' colour-lock discipline (a master when given, the
    first frame when not). Each scene is matched by one affine per channel, `gain * in + offset`,
    computed from the scene's measured mean and spread against the footing's; `strength` (0..1)
    blends the match toward identity. A gain is clamped to [MATCH_GAIN_LO, MATCH_GAIN_HI], and a
    channel whose scene spread is under MATCH_FLAT levels takes the offset only. A transition
    span takes the correction of the scene it leads into. The soundtrack is carried through.
    Returns (the output path, the measured account: the footing, and per scene the palette and
    spread before, the gain and offset applied, and the palette and its distance to the footing
    after — the after numbers measured off the delivered file, over the same spans)."""
    if not 0.0 <= float(strength) <= 1.0:
        raise ValueError("strength is how much of the match to apply: 0..1")
    path = Path(path)
    got = info(path)
    read = continuity(path)
    times, frames = _continuity_frames(path, CONTINUITY_RATE)
    if not len(frames):
        raise ClipError(f"cannot decode {path} to match its colours")
    segments = read["segments"] or [{"start": 0.0, "end": float(got["sec"])}]
    if ref is not None:
        t_mean, t_std, t_how = _ref_stats(ref)
    else:
        t_mean, t_std = _span_stats(times, frames, segments[0]["start"], segments[0]["end"])
        t_how = "the clip's first scene"
    scenes, filters = [], []
    for i, seg in enumerate(segments):
        mean, std = _span_stats(times, frames, seg["start"], seg["end"])
        gain, offset = [], []
        for c in range(3):
            g = 1.0 if std[c] < MATCH_FLAT else float(t_std[c] / std[c])
            g = min(MATCH_GAIN_HI, max(MATCH_GAIN_LO, g))
            gain.append(1.0 + strength * (g - 1.0))
            offset.append(strength * float(t_mean[c] - g * mean[c]))
        # A scene's filter span runs from the end of the scene before it to its own end (the
        # last scene's runs to the clip's end): the transition behind a scene, which leads
        # into it, is corrected with it, and the spans partition the clip, so each frame
        # meets exactly one scene's lookup.
        span_from = segments[i - 1]["end"] if i else 0.0
        span_to = segments[i]["end"] if i + 1 < len(segments) else float(got["sec"])
        if any(abs(g - 1.0) > 1e-9 or abs(o) > 1e-9 for g, o in zip(gain, offset)):
            expr = ":".join(f"{ch}='clip(val*{gain[c]:.6f}{offset[c]:+.4f},0,255)'"
                            for c, ch in enumerate("rgb"))
            filters.append(f"lutrgb={expr}:enable='between(t,{span_from:.3f},{span_to:.3f})'")
        scenes.append({"start": seg["start"], "end": seg["end"],
                       "colour": [int(round(c)) for c in mean],
                       "spread": [round(float(s), 1) for s in std],
                       "gain": [round(g, 3) for g in gain],
                       "offset": [round(o, 1) for o in offset],
                       "dist": round(float(np.abs(mean - t_mean).mean()), 1)})
    out_path = _out(out)
    args = ["-i", str(path)]
    if filters:
        args += ["-vf", ",".join(filters)]
    run([*args, *_carry(path), *H264, str(out_path)])
    # The after numbers are read off the delivered file, over the input's own scene spans.
    o_times, o_frames = _continuity_frames(out_path, CONTINUITY_RATE)
    for scene in scenes:
        mean, _std = _span_stats(o_times, o_frames, scene["start"], scene["end"])
        scene["after_colour"] = [int(round(c)) for c in mean]
        scene["after_dist"] = round(float(np.abs(mean - t_mean).mean()), 1)
    worst_before = max(s["dist"] for s in scenes)
    worst_after = max(s["after_dist"] for s in scenes)
    note = (f"{len(scenes)} scene(s) matched onto {t_how}: the worst scene's palette distance "
            f"to the footing went from {worst_before:g} to {worst_after:g}")
    facts = {"target": {"colour": [int(round(c)) for c in t_mean],
                        "spread": [round(float(s), 1) for s in t_std], "from": t_how},
             "strength": float(strength), "scenes": scenes, "note": note,
             "after_note": continuity(out_path)["note"]}
    return out_path, facts


# ---------------------------------------------------------------- a colour signature in every frame
# "Prove this footage is clean of X" (issue #1088, the Video B production method recorded in
# FIX-RECORD.md, "The banner, bounded"): a calibrated colour-class detector — the pixels within a
# tolerance of a target colour, inside an optional band — run over EVERY frame of a clip.
# Production bounded a "Great Axe level 2!" banner to session frames 549–613 with it, then re-ran
# it over every shipped trailer frame and read the proof off the maximum: 0. `dd img count` counts
# the class in one picture; this counts it in every frame of a video and keeps the per-frame
# counts, so the verdict — clean, or present in these frames — is read off numbers a reader can
# re-check, never asserted. The decode follows seqextract: the stream decoded in order with
# passthrough frame sync, the frames counted as they come off the decoder — never a
# frame-counting filter, whose counter restarts where a joined file's parameters change
# mid-stream. A frame holds the signature when its count rises above `floor`, the noise floor the
# calibration sets (0: a single matching pixel is a presence).

def sigscan(path, near, tol: int = 8, box=None, floor: int = 0) -> dict:
    """Count a colour signature in every frame of a clip: how many pixels of each frame are within
    `tol` of the colour `near`, per channel — the rule `dd img count` applies to one picture —
    inside `box` (x, y, w, h in pixels, as parse_box returns; None counts the whole frame).
    Returns the per-frame counts and the proof's summary: the runs of frames whose count rises
    above `floor`, the highest count in any frame and the frame holding it, and `clean` — True
    when no frame rises above the floor — with the verdict said in plain words in `note`."""
    near = tuple(int(c) for c in near)
    if len(near) != 3 or any(not 0 <= c <= 255 for c in near):
        raise ValueError(f"near is a colour, three channels of 0..255, not {near!r}")
    if tol < 0:
        raise ValueError("tol cannot be negative")
    if floor < 0:
        raise ValueError("floor cannot be negative")
    path = Path(path)
    got = info(path)
    w, h, fps = got["w"], got["h"], got["fps"]
    if box is None:
        x0, y0, x1, y1 = 0, 0, w, h
        box_out = None
    else:
        bx, by, bw, bh = (float(v) for v in box)
        x0, y0 = max(0, int(bx)), max(0, int(by))
        x1, y1 = min(w, int(round(bx + bw))), min(h, int(round(by + bh)))
        if x1 <= x0 or y1 <= y0:
            raise ValueError(f"the box {box!r} falls outside the {w}x{h} frame")
        box_out = [x0, y0, x1 - x0, y1 - y0]
    target = np.array(near, dtype=np.int32)
    fsz = w * h * 3
    counts: list[int] = []
    leftover = 0
    with tempfile.TemporaryFile() as errlog:
        p = subprocess.Popen([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-i", str(path),
                              "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             stdout=subprocess.PIPE, stderr=errlog)
        try:
            while True:
                buf = p.stdout.read(fsz)
                if len(buf) < fsz:
                    leftover = len(buf)
                    break
                frame = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3)[y0:y1, x0:x1].astype(np.int32)
                counts.append(int((np.abs(frame - target).max(axis=2) <= tol).sum()))
        finally:
            p.stdout.close()
            p.wait()
        if leftover:
            raise ClipError(f"cannot scan {path}: the decode ended mid-frame after {len(counts)} frames — "
                            f"the file is truncated, or its frames change size after the first frame's {w}x{h}")
        if p.returncode != 0:
            errlog.seek(0)
            tail = errlog.read().decode("utf-8", "replace").strip().splitlines()
            raise ClipError(f"cannot decode {path} to scan it: {(tail or ['ffmpeg failed'])[-1]}")
    n = len(counts)
    if not n:
        raise ClipError(f"cannot scan {path}: the decode produced no frames")
    mx = max(counts)
    mf = counts.index(mx)
    present = []
    k = 0
    while k < n:
        if counts[k] <= floor:
            k += 1
            continue
        j = k
        while j + 1 < n and counts[j + 1] > floor:
            j += 1
        peak = max(counts[k:j + 1])
        run = {"from": k, "to": j, "peak": peak, "peak_frame": k + counts[k:j + 1].index(peak)}
        if fps > 0:
            run["from_sec"] = round(k / fps, 3)
            run["to_sec"] = round(j / fps, 3)
        present.append(run)
        k = j + 1
    colour = list(near)
    if not present:
        note = (f"clean: the signature (within {tol} of {colour}) is in no frame above the floor of "
                f"{floor} — the highest count in any of the {n} frames is {mx} (frame {mf})")
    else:
        spans = "; ".join(f"frame {r['from']}" if r["from"] == r["to"] else f"frames {r['from']}–{r['to']}"
                          for r in present)
        note = (f"the signature (within {tol} of {colour}) is present in {spans} — the highest count "
                f"in any of the {n} frames is {mx} (frame {mf}), above the floor of {floor}")
    return {"clip": str(path), "w": w, "h": h, "fps": fps, "frames": n, "colour": colour,
            "tol": tol, "box": box_out, "floor": floor, "counts": counts, "present": present,
            "max": mx, "max_frame": mf, "clean": not present, "note": note}


# ---------------------------------------------------------------- caption sidecars
# The caption cue list in its portable forms (issue #2075): the same cues the burn-in
# renders, written as .srt / .vtt files beside the output, so a platform's own caption
# system can switch, localize and read them. One cue source, both artefacts: caption()
# and write_sidecars() take the call's cue list and nothing else, so the sidecar can
# never drift from what was burned in.

SIDECAR_FORMATS = ("srt", "vtt")


def _stamp(t: float, sep: str) -> str:
    """A sidecar timestamp, HH:MM:SS<sep>mmm, rounded once to whole milliseconds."""
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _resolved_cues(cues: list, dur: float) -> list:
    """The cue list with every end made concrete: an end of 0 runs to the clip's length
    `dur` (the burn-in's own reading). A sidecar has no 'to the end', so a cue whose
    resolved end stands at or before its start — or whose end cannot be resolved — is
    refused by name. Cues with no text carry nothing a sidecar can hold and are left
    out; the burn-in's own text check stands upstream."""
    out = []
    for n, (s, e, t) in enumerate(cues):
        if not t:
            continue
        if s < 0:
            raise ValueError(f"cue {n + 1} starts before 0 ({s})")
        if e <= 0:
            if dur <= 0:
                raise ValueError(f"cue {n + 1} runs to the end, but the clip's length is not known")
            e = dur
        if e <= s:
            raise ValueError(f"cue {n + 1} ends at {e} before it starts at {s}")
        out.append((float(s), float(e), t))
    if not out:
        raise ValueError("a caption needs text")
    return out


def srt_text(cues: list, dur: float = 0.0) -> str:
    """The cue list as a SubRip (.srt) document: numbered cues, comma milliseconds."""
    lines = []
    for n, (s, e, t) in enumerate(_resolved_cues(cues, dur)):
        lines += [str(n + 1), f"{_stamp(s, ',')} --> {_stamp(e, ',')}", t, ""]
    return "\n".join(lines)


def vtt_text(cues: list, dur: float = 0.0) -> str:
    """The cue list as a WebVTT (.vtt) document: the WEBVTT head, dot milliseconds,
    the cue text escaped for the format's own markup characters."""
    lines = ["WEBVTT", ""]
    for s, e, t in _resolved_cues(cues, dur):
        esc = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines += [f"{_stamp(s, '.')} --> {_stamp(e, '.')}", esc, ""]
    return "\n".join(lines)


def sidecar_path(out, fmt: str) -> Path:
    """The sidecar file for format `fmt` beside output `out`: the output's own name
    with the format as its suffix (clip.mp4 -> clip.srt)."""
    if fmt not in SIDECAR_FORMATS:
        raise ValueError(f"a sidecar format is one of {', '.join(SIDECAR_FORMATS)} (got {fmt!r})")
    return Path(out).with_suffix(f".{fmt}")


def write_sidecars(cues: list, out, formats, dur: float = 0.0) -> list:
    """Write the cue list as one sidecar per named format beside `out`, from the cue
    list alone; returns the files written, in the formats' order. `dur` is the clip's
    length, resolving a cue end of 0 the way the burn-in reads it."""
    texts = {"srt": srt_text, "vtt": vtt_text}
    written = []
    for fmt in formats:
        path = sidecar_path(out, fmt)
        path.write_text(texts[fmt](cues, dur), encoding="utf-8")
        written.append(path)
    return written


def caption(src, out, text: str = "", start: float = 0.0, end: float = 0.0, pos: str = "bottom", font: str = "",
            cues: list | None = None, sidecars: tuple = ()) -> Path:
    """One caption (`text`, shown from `start` to `end`; end 0 = to the end) or timed `cues` [(start, end, text), ...].
    With `sidecars` naming formats ("srt", "vtt"), the same cue list is also written as
    sidecar files beside the output once the burn-in renders."""
    cues = cues or [(start, end, text)]
    if not any(c[2] for c in cues):
        raise ValueError("a caption needs text")
    if pos not in ("top", "bottom", "top-left", "top-right"):
        raise ValueError("pos is top, bottom, top-left or top-right")
    for fmt in sidecars:
        sidecar_path(out, fmt)                     # an unknown format is refused before any rendering
    i = info(src)
    with tempfile.TemporaryDirectory() as td:
        inputs, chain, last = ["-i", str(src)], [], "0:v"
        for n, (s, e, t) in enumerate(cues):
            png = Path(td) / f"cue{n}.png"
            label_png(t, i["h"], png, font=font)
            inputs += ["-i", str(png)]
            en = f":enable='between(t,{s:.3f},{e:.3f})'" if e > 0 else (f":enable='gte(t,{s:.3f})'" if s > 0 else "")
            chain.append(f"[{last}][{n + 1}:v]overlay={_pos_xy(pos, i['h'])}{en}[c{n}]")
            last = f"c{n}"
        run([*inputs, "-filter_complex", ";".join(chain), "-map", f"[{last}]", *_carry(src, "0:a?"), *H264, str(_out(out))])
    if sidecars:
        write_sidecars(cues, out, sidecars, i["sec"])
    return Path(out)


# ---------------------------------------------------------------- animated type
# A title card is generated, not cut from a source: the line is drawn with Pillow (the family's
# text-as-pictures route), one sprite per letter so a move can stagger or space the letters, and
# the frames are encoded by ffmpeg. The easing names are the stills side's own (the growth
# tools'), the one vocabulary #2074 brings to the clip moves as well.

TITLE_MOVES = ("reveal", "tracking", "slide")


def _title_letters(text: str, f, fg: tuple[int, int, int]):
    """One sprite per character of `text` on the line's shared height: [(sprite, advance), ...]
    with a None sprite for a space (advance only), plus the line height and the line's natural
    advance width. A letter's sprite carries its ink at its drawn offset, so pasting the sprites
    at their pen positions rebuilds the line exactly as one draw of the whole string would."""
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    _l, top, _r, bottom = probe.textbbox((0, 0), text, font=f)
    height = bottom - top
    letters, x = [], 0.0
    for i, ch in enumerate(text):
        nxt = probe.textlength(text[:i + 1], font=f)
        adv, x = nxt - x, nxt
        if ch == " ":
            letters.append((None, adv))
            continue
        cl, _ct, cr, _cb = probe.textbbox((0, 0), ch, font=f)
        im = Image.new("RGBA", (max(1, cr - cl), height), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((-cl, -top), ch, font=f, fill=(*fg, 255))
        letters.append((im, adv))
    return letters, height, x


def _faded(sprite: Image.Image, k: float) -> Image.Image:
    """A copy of a letter sprite at `k` of its full strength (the reveal's stagger, the slide's fade)."""
    if k >= 1.0:
        return sprite
    im = sprite.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * k)))
    return im


def title(text, out, move: str = "reveal", dur: float = 1.2, hold: float = 0.8, ease_name: str = "smooth",
          size: tuple[int, int] = (1280, 720), fps: int = 30, bg: tuple[int, int, int] = (0, 0, 0),
          fg: tuple[int, int, int] = (255, 255, 255), font: str = "", tracking: int = 0) -> tuple[Path, dict]:
    """An animated title card: one line of the caller's text over a solid card, animated by one
    named move and then held. `reveal` fades the letters in left to right, staggered across the
    move; `tracking` opens the letter gaps from nothing to `tracking` px (0 = 0.12 of the font
    size); `slide` raises the line from below its resting place as it fades in. The move's
    progress runs through the named easing curve (the stills side's names: linear, smooth, in,
    out). Returns the output path and the render's account; join and pip compose the card into
    a video."""
    if not text or not text.strip():
        raise ValueError("a title needs text")
    if "\n" in text:
        raise ValueError("a title is one line of text")
    if move not in TITLE_MOVES:
        raise ValueError(f"move is one of {', '.join(TITLE_MOVES)} (got {move!r})")
    if ease_name not in EASINGS:
        raise ValueError(f"easing must be one of {', '.join(EASINGS)} (got {ease_name!r})")
    if dur <= 0:
        raise ValueError("dur (the move's length) must be above 0")
    if hold < 0:
        raise ValueError("hold must be 0 or more")
    if not 0 < fps <= 120:
        raise ValueError("fps must be above 0 and at most 120")
    if tracking < 0:
        raise ValueError("tracking must be 0 or more")
    for name, colour in (("bg", bg), ("fg", fg)):
        if len(colour) != 3 or any(not 0 <= v <= 255 for v in colour):
            raise ValueError(f"{name} is an (r, g, b) colour with channels 0-255, not {colour!r}")
    w, h = _even(size[0]), _even(size[1])
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    gaps = max(0, len(text) - 1)
    size_px = max(8, h // 5)
    while size_px > 8:
        f = _font(size_px, font)
        end_gap = (tracking or round(0.12 * size_px)) if move == "tracking" else 0
        if probe.textlength(text, font=f) + end_gap * gaps <= w * 0.88:
            break
        size_px -= 2
    f = _font(size_px, font)
    gap_end = (tracking or round(0.12 * size_px)) if move == "tracking" else 0
    letters, line_h, _natural = _title_letters(text, f, fg)
    solid = [(im, adv) for im, adv in letters if im is not None]
    rise = round(0.12 * h)
    n_frames = max(1, round((dur + hold) * fps))
    out_path = _out(out)
    with tempfile.TemporaryDirectory() as td:
        for k in range(n_frames):
            g = ease(ease_name, min(1.0, (k / fps) / dur))
            frame = Image.new("RGB", (w, h), tuple(bg))
            gap = gap_end * g if move == "tracking" else 0.0
            total = sum(adv for _im, adv in letters) + gap * gaps
            x = (w - total) / 2
            y = (h - line_h) / 2 + (rise * (1 - g) if move == "slide" else 0)
            j = 0
            for im, adv in letters:
                if im is not None:
                    if move == "reveal":
                        shown = _faded(im, min(1.0, max(0.0, g * len(solid) - j)))
                    elif move == "slide":
                        shown = _faded(im, g)
                    else:
                        shown = im
                    frame.paste(shown, (round(x), round(y)), shown)
                    j += 1
                x += adv + gap
            frame.save(Path(td) / f"f{k:04d}.png")
        run(["-framerate", str(fps), "-i", str(Path(td) / "f%04d.png"), *H264, str(out_path)])
    facts = {"move": move, "ease": ease_name, "frames": n_frames, "fps": fps,
             "sec": round(n_frames / fps, 3), "size": [w, h], "letters": len(solid),
             "font_size": size_px, "tracking_px": gap_end, "dur": dur, "hold": hold}
    return out_path, facts


def sbs(before, after, out, labels: tuple[str, str] = ("Before", "After"), font: str = "", stack: str = "h") -> Path:
    """Before beside after (stack v: before over after) at the before clip's size; the shorter clip holds its last
    frame. The before clip's soundtrack is carried (a comparison has one voice: the original's)."""
    if stack not in ("h", "v"):
        raise ValueError("stack is h or v")
    a, b = info(before), info(after)
    h = _even(a["h"])
    fitk = f"scale=-2:{h}" if stack != "v" else f"scale={_even(a['w'])}:-2"
    hold = [max(0.0, b["sec"] - a["sec"]), max(0.0, a["sec"] - b["sec"])]
    with tempfile.TemporaryDirectory() as td:
        inputs, legs = ["-i", str(before), "-i", str(after)], []
        for k, lab in enumerate(labels):
            if lab:
                png = Path(td) / f"lab{k}.png"
                label_png(lab, h, png, font=font)
                inputs += ["-i", str(png)]
            legs.append((k, lab))
        parts, idx = [], 2
        for k, lab in legs:
            base = f"[{k}:v]{fitk},fps={a['fps']},tpad=stop_mode=clone:stop_duration={hold[k]:.3f},setsar=1"
            if lab:
                parts.append(f"{base}[b{k}];[b{k}][{idx}:v]overlay={_pos_xy('top-left', h)}[s{k}]")
                idx += 1
            else:
                parts.append(f"{base}[s{k}]")
        run([*inputs, "-filter_complex", ";".join(parts) + f";[s0][s1]{'vstack' if stack == 'v' else 'hstack'}=inputs=2[o]",
             "-map", "[o]", *_carry(before, "0:a?"), *H264, str(_out(out))])
    return Path(out)


def _curve_expr(curve: str, p: str) -> str:
    """The ffmpeg expression for the named easing curve over progress expression `p` (0..1), in
    grow.EASINGS' vocabulary — the stills tween's names, one vocabulary house-wide. An unknown name
    is refused in grow.ease's own words (ease is called to validate, and its wording is the refusal)."""
    ease(curve, 0.0)
    if curve == "linear":
        return f"({p})"
    if curve == "smooth":
        return f"({p}*{p}*(3-2*{p}))"
    if curve == "in":
        return f"({p}*{p}*{p})"
    return f"(1-(1-{p})*(1-{p})*(1-{p}))"


def _ease(start: float, dur: float, curve: str = "smooth") -> str:
    p = f"clip((t-{start:.3f})/{max(dur, 0.001):.3f},0,1)"
    return _curve_expr(curve, p)


def wipe(before, after, out, labels: tuple[str, str] = ("Before", "After"), hold: float = 0.6, sweep: float = 1.6,
         back: bool = True, line: int = 3, font: str = "") -> Path:
    """Slider reveal: a white line sweeps left to right; left of it shows `after`, right of it `before`. Holds `hold` s on
    before, sweeps over `sweep` s, holds, and (back) sweeps back. Both are fitted to the before clip's size and fps.
    The before clip's soundtrack is carried."""
    if hold < 0 or sweep <= 0:
        raise ValueError("hold must be 0 or more and sweep above 0")
    a, b = info(before), info(after)
    t1 = hold + sweep + max(hold, 1.0)
    total = max(a["sec"], b["sec"], t1 + (sweep + hold if back else hold))
    w, h = _even(a["w"]), _even(a["h"])
    norm = "scale=%d:%d,setsar=1,fps=%s,format=gbrp,tpad=stop_mode=clone:stop_duration=%.3f"
    la = norm % (w, h, a["fps"], total - a["sec"] + 0.1)
    lb = norm % (w, h, a["fps"], total - b["sec"] + 0.1)
    e1, e2 = _ease(hold, sweep), _ease(t1, sweep)
    f = f"({e1}-{e2})" if back else e1
    mask = (f"color=c=black:s={w}x{h}:r={a['fps']}:d={total:.3f}[k];color=c=white:s={w}x{h}:r={a['fps']}:d={total:.3f}[wt];"
            f"[k][wt]overlay=x='W*{f}-W':eval=frame,format=gray[m]")
    with tempfile.TemporaryDirectory() as td:
        inputs = ["-i", str(before), "-i", str(after)]
        pngs = []
        for k, (lab, pos) in enumerate(((labels[1], "top-left"), (labels[0], "top-right"))):
            if lab:
                png = Path(td) / f"lab{k}.png"
                label_png(lab, h, png, font=font)
                inputs += ["-i", str(png)]
                pngs.append(pos)
        core = (f"[0:v]{la},scale={w}:{h}[a];[1:v]{lb},scale={w}:{h},format=yuva420p[b];{mask};[b][m]alphamerge[bm];"
                f"[a][bm]overlay=0:0,drawbox=x='iw*{f}-{max(1, line) // 2}':y=0:w={max(1, line)}:h=ih:color=white:t=fill,"
                f"trim=duration={total:.3f},format=yuv420p[w0]")
        parts, last = [core], "w0"
        for n, pos in enumerate(pngs):
            parts.append(f"[{last}][{2 + n}:v]overlay={_pos_xy(pos, h)}[w{n + 1}]")
            last = f"w{n + 1}"
        run([*inputs, "-filter_complex", ";".join(parts), "-map", f"[{last}]", *_carry(before, "0:a?"), *H264, str(_out(out))])
    return Path(out)


def pip(main, inset, out, corner: str = "tr", scale: float = 0.33, start: float = 0.0, end: float = 0.0, border: int = 4) -> Path:
    """Picture-in-picture: `inset` in a corner (tl, tr, bl, br) of `main`, optionally only from `start` to `end`.
    The main clip's soundtrack is carried; the inset is picture only."""
    if corner not in ("tl", "tr", "bl", "br"):
        raise ValueError("corner is tl, tr, bl or br")
    if not 0 < scale < 1:
        raise ValueError("scale is a share of the main width, above 0 and below 1")
    m = info(main)
    w = int(m["w"] * scale) // 2 * 2
    mg = max(8, m["h"] // 40)
    x = f"{mg}" if "l" in corner else f"W-w-{mg}"
    y = f"{mg}" if "t" in corner else f"H-h-{mg}"
    en = f":enable='between(t,{start:.3f},{end:.3f})'" if end > 0 else ""
    fc = (f"[1:v]scale={w}:-2,pad=iw+{2 * border}:ih+{2 * border}:{border}:{border}:white[p];"
          f"[0:v][p]overlay={x}:{y}:eof_action=pass{en},format=yuv420p[o]")
    run(["-i", str(main), "-i", str(inset), "-filter_complex", fc, "-map", "[o]", *_carry(main, "0:a?"), *H264, str(_out(out))])
    return Path(out)


def aspect_box(b, aspect: float, w: int, h: int) -> tuple[float, float, float, float]:
    """Grow box `b` to `aspect` (w/h) around its centre, kept inside a w x h frame."""
    cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
    bw = min(max(b[2], b[3] * aspect), w, h * aspect)
    bh = bw / aspect
    x = min(max(0.0, cx - bw / 2), w - bw)
    y = min(max(0.0, cy - bh / 2), h - bh)
    return round(x, 1), round(y, 1), round(bw, 1), round(bh, 1)


def crop(src, box, out, size: tuple[int, int] = (0, 0)) -> Path:
    """Static crop to `box` (grown to the output's aspect ratio), scaled to `size` (default: the source size)."""
    i = info(src)
    ow, oh = size if size[0] else (_even(i["w"]), _even(i["h"]))
    x, y, bw, bh = aspect_box(parse_box(box, i["w"], i["h"]), ow / oh, i["w"], i["h"])
    run(["-i", str(src), "-vf", f"crop={int(bw)}:{int(bh)}:{int(x)}:{int(y)},scale={ow}:{oh}:flags=lanczos,setsar=1",
         *_carry(src), *H264, str(_out(out))])
    return Path(out)


def zoom(src, box_from, box_to, out, size: tuple[int, int] = (0, 0), start: float = 0.0, dur: float = 0.0,
         curve: str = "smooth") -> Path:
    """Animated zoom and pan: the view moves from one box to another over [start, start+dur] (dur 0 = the whole clip),
    travelling the named easing curve (grow.EASINGS' names; smooth is the default and the shape this move has
    always travelled — linear names the straight lerp). Works at twice the output size, then scales down, so
    the pan does not step a pixel at a time."""
    i = info(src)
    ow, oh = size if size[0] else (_even(i["w"]), _even(i["h"]))
    a = aspect_box(parse_box(box_from, i["w"], i["h"]), ow / oh, i["w"], i["h"])
    b = aspect_box(parse_box(box_to, i["w"], i["h"]), ow / oh, i["w"], i["h"])
    e = _ease(start, dur or i["sec"], curve)
    lerp = lambda k: f"({a[k]:.2f}+({b[k] - a[k]:.2f})*{e})"  # noqa: E731
    s = f"({2 * ow}/{lerp(2)})"
    vf = (f"scale=w='trunc({i['w']}*{s}/2)*2':h='trunc({i['h']}*{s}/2)*2':eval=frame:flags=bicubic,"
          f"crop={2 * ow}:{2 * oh}:'{lerp(0)}*{s}':'{lerp(1)}*{s}',scale={ow}:{oh}:flags=lanczos,setsar=1")
    run(["-i", str(src), "-vf", vf, *_carry(src), *H264, str(_out(out))])
    return Path(out)


def fit(src, size: tuple[int, int], out, fill: str = "pad") -> Path:
    """Scale into an exact size: pad (bars), crop (fill and cut the edges) or blur (a blurred copy behind)."""
    w, h = size
    if fill == "crop":
        fc = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1[o]"
    elif fill == "blur":
        fc = (f"[0:v]split[a][b];[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=20:2,eq=brightness=-0.08[bg];"
              f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[o]")
    elif fill == "pad":
        fc = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1[o]"
    else:
        raise ValueError("fill is pad, crop or blur")
    run(["-i", str(src), "-filter_complex", fc, "-map", "[o]", *_carry(src, "0:a?"), *H264, str(_out(out))])
    return Path(out)


def frames(src, out_dir, every: float = 0.0, at: list | None = None, scale_w: int = 0) -> list[str]:
    """Save PNG frames: one every `every` seconds, or one at each time in `at`. Returns the file names."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not at and every <= 0:
        raise ValueError("give every (seconds between frames) or at (a list of times)")
    sc = f",scale={scale_w}:-2:flags=lanczos" if scale_w else ""
    written = []
    if at:
        for n, t in enumerate(at):
            p = out_dir / f"frame-{n:04d}.png"
            run(["-ss", f"{float(t):.3f}", "-i", str(src), "-frames:v", "1", *(["-vf", sc[1:]] if sc else []), str(p)])
            if p.is_file():
                written.append(p.name)
    else:
        # ffmpeg numbers from frame-0001 and leaves any higher file a
        # previous, denser run wrote. Those are not this run's frames.
        for old in out_dir.glob("frame-*.png"):
            old.unlink()
        run(["-i", str(src), "-vf", f"fps=1/{every}{sc}", str(out_dir / "frame-%04d.png")])
        written = sorted(p.name for p in out_dir.glob("frame-*.png"))
    return written


# ---------------------------------------------------------------- frames by index, counted by decoding
# Extraction by index (issue #1090, ported from the Video B production tool `seqextract`). A frame
# filter's word cannot be taken for an index on an assembled file: on a joined file whose parameters
# change mid-stream (the second part a different size or rate), trim's and select's own counters
# restart at the change. Measured on a two-part join whose second part is taller (24 + 24 frames):
# trim=end_frame=24 lets all 48 frames through, and select=eq(n,30) returns nothing at all, because
# neither part's count reaches 30. Production met the same family on a joined final, where
# trim=end_frame=111 passed 220 frames. So this extractor decodes the stream in order, in the open,
# and counts the frames itself: frame N is the Nth frame the decoder produced, which is what an
# index citation means. Two details keep the count the decoder's own. The decode runs with
# passthrough frame sync (-fps_mode passthrough — the spelling the standing ffmpeg takes;
# -vsync, its old name, is gone from ffmpeg 8 and later, and a frame read that names it decodes
# nothing): the default sync drops and duplicates decoded frames to fit
# the timestamp grid — on a join whose second part runs at another rate it served 62 of the file's
# 80 frames, so every index past the join would have named the wrong frame. And the frames are read
# at the first frame's size, the size the decoder holds its output to when a part changes size
# mid-stream (the join above decodes to 48 aligned frames, the taller part presented at the first
# part's size).

def seqextract(src, out_dir, indexes) -> dict:
    """Save the frames at `indexes` (0-based) of a clip as PNG in `out_dir`, counted by decoding the
    stream in order — never by a frame-counting filter, whose counter restarts where a joined file's
    parameters change mid-stream (see the note above). Files are named frame-NNNN.png after the
    index they hold. Returns a report dict naming each extracted index and its file. An index past
    the stream's end is a ClipError naming the index and the frame count the decode reached — never
    a silent short return."""
    want = sorted({int(i) for i in indexes})
    if not want:
        raise ValueError("give at least one frame index")
    if want[0] < 0:
        raise ValueError(f"a frame index cannot be negative ({want[0]})")
    got = info(src)
    w, h = got["w"], got["h"]
    fsz = w * h * 3
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    remaining = set(want)
    saved: list[dict] = []
    n = 0
    leftover = 0
    with tempfile.TemporaryFile() as errlog:
        p = subprocess.Popen([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-i", str(src),
                              "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             stdout=subprocess.PIPE, stderr=errlog)
        try:
            while remaining:
                buf = p.stdout.read(fsz)
                if len(buf) < fsz:
                    leftover = len(buf)
                    break
                if n in remaining:
                    name = f"frame-{n:04d}.png"
                    Image.fromarray(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3)).save(out_dir / name)
                    saved.append({"n": n, "file": name})
                    remaining.discard(n)
                n += 1
        finally:
            p.stdout.close()
            p.wait()
        if remaining and p.returncode != 0:
            errlog.seek(0)
            tail = errlog.read().decode("utf-8", "replace").strip().splitlines()
            raise ClipError(f"cannot decode {src}: {(tail or ['ffmpeg failed'])[-1]}")
    if leftover:
        raise ClipError(f"cannot extract frame {min(remaining)} from {src}: the decode ended mid-frame "
                        f"after {n} frames — the file is truncated, or its frames change size after "
                        f"the first frame's {w}x{h}")
    if remaining:
        miss = sorted(remaining)
        names = ", ".join(str(i) for i in miss)
        verb = "is" if len(miss) == 1 else "are"
        count = "no frames at all" if n == 0 else f"{n} frame{'s' if n != 1 else ''} (indexes 0 to {n - 1})"
        raise ClipError(f"frame {names} {verb} past the end of {src}: the clip has {count}")
    return {"clip": str(src), "w": w, "h": h, "frames": [s["n"] for s in saved],
            "files": [s["file"] for s in saved],
            "outputs": [str(out_dir / s["file"]) for s in saved]}


def check_limits(got: dict, target: dict) -> list[str]:
    """What an output is over, in plain words (empty = fits)."""
    bad = []
    if target.get("max_w") and got["w"] > target["max_w"]:
        bad.append(f"wider than {target['max_w']} px")
    if target.get("max_h") and got["h"] > target["max_h"]:
        bad.append(f"taller than {target['max_h']} px")
    if target.get("max_sec") and got["sec"] > target["max_sec"]:
        bad.append(f"longer than {target['max_sec']:g} s")
    if target.get("max_mb") and got["mb"] > target["max_mb"]:
        bad.append(f"{got['mb']:.1f} MB is over the {target['max_mb']:g} MB limit")
    # info() always measures fps. A dict without it still names the other
    # limits; it is not over a rate that was never measured.
    rate = got.get("fps")
    if target.get("max_fps") and rate is not None and rate > target["max_fps"]:
        bad.append(f"faster than {target['max_fps']:g} fps")
    return bad


def _rate_term(src_fps: float, cap: float) -> str:
    """The fps filter term for an export, or "" when the source is already inside the cap. A rate filter
    over a stream already at (or under) the target rate converts nothing, but it still resamples the
    stream onto its own timestamp grid — and dropped a frame off a 6727-frame joined file that way
    (issue #1084). Inside the cap there is no term at all; over it, a plain `fps=<cap>`."""
    return "" if src_fps <= cap else f"fps={cap:g}"


def _frame_account(src, out, src_fps: float, cap: float) -> str | None:
    """What the export did to the frame count, in plain words, or None when it is exactly as expected.
    With no rate conversion the decoded count must be identical; with one it must match the conversion's
    arithmetic (in × cap / source rate) within one frame of grid rounding. Any other difference is
    named here with both numbers, so a lost frame can never ship silently."""
    n_in, n_out = frame_count(src), frame_count(out)
    if src_fps <= cap:
        if n_out == n_in:
            return None
        return (f"{n_in} frames in, {n_out} out — no rate conversion was needed (the source is "
                f"{src_fps:g} fps, inside the {cap:g} fps cap), so the frame count should not have changed")
    expected = round(n_in * cap / src_fps)
    if abs(n_out - expected) <= 1:
        return None
    return (f"{n_in} frames in, {n_out} out — converting {src_fps:g} fps to {cap:g} fps should give "
            f"about {expected} frames, so {abs(n_out - expected)} frames are unaccounted for")


def export(src, out, target: str = "x", width: int = 0) -> tuple[Path, list[str]]:
    """A copy sized for posting. `x`: H.264 MP4 inside 1280x720 (720x1280 for a tall source), at most 60 fps, with the
    soundtrack carried through. `gif`: a palette GIF at 15 fps, at most 640 px wide (a GIF carries no audio).
    A source already inside the target's frame-rate cap gets no rate filter at all (issue #1084), and the
    output's frame count is verified against the input's: any change the rate conversion cannot explain is
    reported in the returned list, beside what is over the target's limits.
    Returns (path, what is over the target's limits or otherwise wrong)."""
    if target not in TARGETS:
        raise ValueError(f"target is one of: {', '.join(TARGETS)}")
    t = TARGETS[target]
    i = info(src)
    limits = dict(t)
    rate = _rate_term(i["fps"], t["max_fps"])
    if t["kind"] == "gif":
        w = width or min(t["max_w"], i["w"])
        run(["-i", str(src), "-vf", f"{rate + ',' if rate else ''}scale={w}:-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];"
             "[b][p]paletteuse=dither=bayer:bayer_scale=5", str(_out(out))])
        got = {**info(out), "mb": round(Path(out).stat().st_size / 1048576, 2)}
    else:
        box_w, box_h = (t["max_h"], t["max_w"]) if i["h"] > i["w"] else (t["max_w"], t["max_h"])  # a tall source: the box on its side
        limits.update(max_w=box_w, max_h=box_h)
        w = min(width or box_w, box_w)
        run(["-i", str(src), "-vf", f"scale='min({w},iw)':'min({box_h},ih)':force_original_aspect_ratio=decrease,"
             f"pad=ceil(iw/2)*2:ceil(ih/2)*2{',' + rate if rate else ''}", *_carry(src), *H264, str(_out(out))])
        got = info(out)
    over = check_limits(got, limits)
    account = _frame_account(src, out, i["fps"], t["max_fps"])
    if account:
        over.append(account)
    return Path(out), over
