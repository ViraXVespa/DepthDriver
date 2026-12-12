"""Dialog assembly and the smoothness read (issue #1586, voice slice 7).

Two halves of one contract, in the shape the design names (§1.3, §3.2):

- **Assembly** (`assemble_dialog`): a line list — each line a cited span
  of an ingested audio source, in order, with the speaker named where
  known and the gap that should follow it — is rendered into one dialog
  track. Each line is normalised to the manifest's stated loudness
  target by ffmpeg's two-pass `loudnorm` (measure, then one fixed
  linear gain per line — no pumping), the gaps are inserted as true
  silence at the manifest's lengths, the boundaries are de-clicked with
  a short fade at every line edge, and the render lands at the clip
  family's delivery rate (48 kHz stereo, `clip.edit.AUDIO_RATE`). Beside
  the track lands the **dialog manifest** (`dd.dialog/1`, checked
  against `schemas/dialog.schema.json`): the plan and the assembly's
  own per-line measurements, so the artefact is citable with its
  provenance — which takes, at what gains, under what settings.

- **The smoothness read** (`dialogcheck`): a Verify-shaped judge over
  the *rendered track*, never the plan — the `verify_join` posture. The
  manifest is used only to know where the joins are claimed to be and
  what they claim; every number is measured in the audio itself: each
  line's loudness (ffmpeg `ebur128` over the line's span as it stands
  in the render) against the track's own line median and against the
  stated target, the level jump across each join (250 ms RMS windows
  either side of the boundary), a sample-domain click read at each
  boundary (the largest sample-to-sample step within ±5 ms, held
  against the track's own 99th-percentile step), and each gap measured
  off the render (the sound's own edges, walked from the claimed
  boundaries) against the gap the manifest claims — so a manifest that
  lies about its gaps is caught by the render, not by its own
  arithmetic. Thresholds are named constants inside the judge's
  source-closure identity (`judge_identity`), and an input that cannot
  support the read returns UNMEASURED with the remedy named, never a
  silent pass (the #1134 rule).

The loudness target is a **named parameter with a provisional
default**, not a ruling: the house dialog target is an open question
(the design's Q2 — podcast −16, streaming −14, broadcast −23, or a
house value matched to a game's own mix). The read measures against
whatever target the manifest states and names where the target came
from; the relative measures (deviation from the track's own median,
jumps, clicks, gaps) carry their verdicts without it.

The read's honest limits, stated on its face: it measures levels,
gaps and discontinuities. It cannot judge whether a pause is
dramatically right, whether two lines sound like they are in the same
room, or whether a performance flows. "Smooth" here means *no
measurable join artefacts and levels consistent within the stated
bands* — and the read says so in every result (`LIMITS`).
"""
from __future__ import annotations

import hashlib
import inspect
import json
import math
import re
import statistics
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from depthdriver import audio_ingest, audio_measures
from depthdriver.clip import ClipError, ffmpeg_path, run as ffmpeg_run
from depthdriver.clip.edit import AUDIO_RATE
from depthdriver.config.schema import validate as _validate_schema
from depthdriver.core.store import now

SCHEMA = "dd.dialog/1"
MANIFEST_SUFFIX = "-dialog.json"

# The target parameter (design Q2, open): the provisional default is
# podcast/speech practice. A manifest may state its own; the read names
# whichever it measured against. Nothing here rules on the house target.
DEFAULT_TARGET_LUFS = -16.0
TARGET_PROVISIONAL_NOTE = (
    "provisional default (podcast/speech practice) — the house dialog "
    "loudness target is an open question (voice design Q2: podcast -16, "
    "streaming -14, broadcast -23, or a house value matched to the "
    "game's own mix); no ruling is baked into this read")
TRUE_PEAK_CEILING_DBTP = -1.0

# The judge's bands, named (they ride in the judge's identity):
LOUD_LINE_TOL = 1.0      # LU a line may sit from the target / the median
LOUD_JOIN_TOL = 2.0      # LU of level jump a join may carry unscripted
GAP_TOL = 0.120          # seconds a measured gap may miss the claimed one
JOIN_WINDOW_SEC = 0.250  # the RMS windows either side of a join
CLICK_WINDOW_SEC = 0.005  # ±5 ms around a boundary, the click read's reach
CLICK_RATIO = 4.0        # a boundary step this many times the track's own
                         # 99th-percentile step is a wild outlier: a click
CLICK_FLOOR = 0.01       # ...and it must also exceed this amplitude
                         # (≈ -40 dBFS), so a quiet track's small steps
                         # are never named clicks
EDGE_BRIDGE_SEC = 0.030  # silent dips this short inside a line's sound do
                         # not end the sound when its edges are walked
EDGE_WALK_SEC = 2.0      # how far from a claimed boundary the render's own
                         # edge may be searched for
CUT_MID_SPEECH_SEC = 0.05  # speech running this far past a cited span's end
                           # in its source names the line cut mid-speech

# The assembly's settings, named:
DECLICK_SEC = 0.008      # the de-click fade at every line edge (8 ms)
LOUDNORM_LRA = 11.0      # the loudnorm range the two-pass measure states

LIMITS = (
    "dialogcheck measures levels, gaps and discontinuities in the "
    "rendered track. It cannot judge whether a pause is dramatically "
    "right, whether two lines sound like they are in the same room "
    "(reverb and ambience are a timbre read this judge does not make), "
    "or whether the performance flows. 'Smooth' in this read means: no "
    "measurable join artefacts and levels consistent within the stated "
    "bands.")

_CHECKED = [
    "each line's integrated loudness against the stated target",
    "each line's integrated loudness against the track's own line median",
    "the level jump across each join (250 ms windows either side)",
    "sample-to-sample steps at each boundary against the track's own "
    "99th-percentile step (the click read)",
    "each gap measured off the render against the manifest's claimed gap",
    "the whole track's true peak against the ceiling",
    "each line against its source's speech map (a line cut mid-speech)",
]


class DialogError(RuntimeError):
    """A dialog assembly or read ran and failed, in plain words."""


# ---- the manifest --------------------------------------------------------------

def dialog_manifest_path(track) -> Path:
    """Where the manifest of a dialog track lives: beside it,
    `<name>-dialog.json` (the join manifest's posture)."""
    p = Path(track)
    return p.with_name(p.stem + MANIFEST_SUFFIX)


def validate_manifest(manifest: dict) -> list[str]:
    return _validate_schema(manifest, "dialog", "dialog manifest")


def _resolve_line(game, row: dict, index: int) -> dict:
    """One line-list row resolved against the store: the audio record,
    the span inside it (whole record when no span is named), and the
    citation the manifest will carry. A row names its audio either as a
    record id (with an optional `span`) or as one span citation."""
    where = f"line {index}"
    if not isinstance(row, dict) or not row.get("audio"):
        raise DialogError(f"{where}: a line names its audio — a record id "
                          "or a span citation (audio-id@MM:SS-MM:SS)")
    audio = str(row["audio"])
    if row.get("citation"):
        audio_id, start, end = audio_ingest.parse_citation(str(row["citation"]))
    elif "@" in audio:
        audio_id, start, end = audio_ingest.parse_citation(audio)
    else:
        audio_id = audio
        rec = audio_ingest.load_audio(game, audio_id)
        span = row.get("span") or {}
        start = float(span.get("start", 0.0))
        end = float(span.get("end", rec["audio"]["sec"]))
    span = audio_ingest.span_at(game, audio_id, start, end)
    return {"index": index, "audio": audio_id,
            "citation": span["citation"],
            "span": {"start": span["start"], "end": span["end"]},
            "path": span["path"],
            "subject": row.get("subject") or None,
            "text": row.get("text") or None,
            "note": row.get("note") or None,
            "gap_after": float(row.get("gap_after", 0.0))}


# ---- assembly --------------------------------------------------------------------

_LOUDNORM_JSON = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}")


def _loudnorm_measure(path: Path, target: float) -> dict:
    """ffmpeg loudnorm's first pass over one segment: the JSON it prints
    (input loudness, peak, range, threshold, the offset to the target)."""
    args = [ffmpeg_path(), "-hide_banner", "-nostats", "-i", str(path), "-vn",
            "-af", (f"loudnorm=I={target:g}:TP={TRUE_PEAK_CEILING_DBTP:g}"
                    f":LRA={LOUDNORM_LRA:g}:print_format=json"),
            "-f", "null", "-"]
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode != 0:
        last = (p.stderr.strip().splitlines() or ["no message"])[-1]
        raise DialogError(f"ffmpeg's loudnorm measure failed: {last}")
    m = _LOUDNORM_JSON.search(p.stderr)
    if not m:
        raise DialogError("ffmpeg's loudnorm measure printed no readings "
                          "— the segment may be silent or unreadable")
    return json.loads(m.group(0))


def _normalise_segment(src: Path, start: float, end: float, target: float,
                       dest: Path) -> dict:
    """One cited span rendered as one dialog line: extracted at the
    delivery rate, measured, given loudnorm's one fixed linear gain to
    the target, and de-clicked with the edge fades. Returns the
    assembly's own measurements of the line (input loudness, the gain
    applied, how the normalisation held, the loudness after)."""
    sec = end - start
    raw = dest.with_name(dest.stem + "-raw.wav")
    ffmpeg_run(["-ss", f"{start:.3f}", "-i", str(src), "-t", f"{sec:.3f}",
                "-vn", "-ac", "2", "-ar", str(AUDIO_RATE), str(raw)])
    meas = _loudnorm_measure(raw, target)
    fade = min(DECLICK_SEC, sec / 4)
    filt = (f"loudnorm=I={target:g}:TP={TRUE_PEAK_CEILING_DBTP:g}"
            f":LRA={LOUDNORM_LRA:g}"
            f":measured_I={meas['input_i']}:measured_TP={meas['input_tp']}"
            f":measured_LRA={meas['input_lra']}"
            f":measured_thresh={meas['input_thresh']}"
            f":offset={meas['target_offset']}:linear=true,"
            f"afade=t=in:st=0:d={fade:.4f},"
            f"afade=t=out:st={max(0.0, sec - fade):.4f}:d={fade:.4f}")
    ffmpeg_run(["-i", str(raw), "-vn", "-af", filt, "-ac", "2",
                "-ar", str(AUDIO_RATE), str(dest)])
    after = audio_measures.measure_audio(dest)
    return {"input_lufs": round(float(meas["input_i"]), 2),
            "gain_db": round(float(meas["target_offset"]), 2),
            "normalization": meas.get("normalization_type", ""),
            "lufs": after["integrated_lufs"],
            "sec": audio_measures.audio_facts(dest)["sec"]}


def assemble_dialog(game, lines: list, out, *, target_lufs: float | None = None,
                    by: str = "") -> dict:
    """Assemble a dialog track from a line list and write its manifest
    beside it. `lines` rows: {audio (a record id or a span citation),
    span?, subject?, text?, gap_after?, note?} — `note` is the scripted
    annotation a join's level jump may carry as its reason (a shout).
    Returns the manifest. The render is 48 kHz stereo WAV; the manifest
    is validated against the dialog schema before it is written."""
    if not lines:
        raise DialogError("a dialog assembly needs at least one line")
    out = Path(out)
    target = float(target_lufs) if target_lufs is not None else DEFAULT_TARGET_LUFS
    target_source = ("the caller's stated target" if target_lufs is not None
                     else "the provisional default")
    rows = [_resolve_line(game, row, i + 1) for i, row in enumerate(lines)]
    with tempfile.TemporaryDirectory(prefix="dd-dialog-") as tmp:
        work = Path(tmp)
        segments: list[Path] = []
        at = 0.0
        for i, row in enumerate(rows):
            seg = work / f"line-{i + 1:03d}.wav"
            got = _normalise_segment(Path(row["path"]), row["span"]["start"],
                                     row["span"]["end"], target, seg)
            row.update({"start": round(at, 3),
                        "end": round(at + got["sec"], 3),
                        "source_sec": round(row["span"]["end"]
                                            - row["span"]["start"], 3),
                        "input_lufs": got["input_lufs"],
                        "gain_db": got["gain_db"],
                        "normalization": got["normalization"],
                        "lufs": got["lufs"]})
            at += got["sec"]
            segments.append(seg)
            if i + 1 < len(rows) and row["gap_after"] > 0:
                gap = work / f"gap-{i + 1:03d}.wav"
                ffmpeg_run(["-f", "lavfi", "-i",
                            f"anullsrc=r={AUDIO_RATE}:cl=stereo",
                            "-t", f"{row['gap_after']:.3f}", str(gap)])
                segments.append(gap)
                at += row["gap_after"]
        inputs: list[str] = []
        for seg in segments:
            inputs += ["-i", str(seg)]
        filt = "".join(f"[{i}:a]" for i in range(len(segments))) \
            + f"concat=n={len(segments)}:v=0:a=1[a]"
        out.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg_run([*inputs, "-filter_complex", filt, "-map", "[a]",
                    "-ac", "2", "-ar", str(AUDIO_RATE),
                    "-c:a", "pcm_s16le", str(out)])
    manifest = {
        "schema": SCHEMA,
        "track": out.name,
        "target_lufs": target,
        "target_source": target_source,
        "target_note": TARGET_PROVISIONAL_NOTE,
        "assembled_at": now(),
        "assembled_by": by,
        "settings": {"rate": AUDIO_RATE, "channels": 2,
                     "declick_sec": DECLICK_SEC,
                     "normalisation": "ffmpeg loudnorm two-pass (measure, "
                                      "then one fixed linear gain per line)"},
        "lines": [{k: row[k] for k in
                   ("index", "audio", "citation", "subject", "text", "note",
                    "span", "source_sec", "start", "end", "gap_after",
                    "input_lufs", "gain_db", "normalization", "lufs")}
                  for row in rows],
        "total_sec": round(at, 3),
    }
    problems = validate_manifest(manifest)
    if problems:
        raise DialogError("the assembled manifest does not validate: "
                          + "; ".join(problems))
    mpath = dialog_manifest_path(out)
    mpath.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


# ---- the read --------------------------------------------------------------------

_IDENTITY: str | None = None


def judge_identity() -> str:
    """The dialogcheck judge's identity: a source-closure hash of the
    code that produces its verdicts plus its thresholds, the judgeid
    pattern — a change to the read or its bands moves the identity, so
    a verdict is always a fact about the judge as it now stands."""
    global _IDENTITY
    if _IDENTITY is None:
        units = {fn.__name__: inspect.getsource(fn)
                 for fn in (dialogcheck, _sound_edges, _rms_db, _click_read,
                            _line_loudness)}
        payload = {"kind": "dialogcheck", "units": units,
                   "bands": {"loud_line_tol": LOUD_LINE_TOL,
                             "loud_join_tol": LOUD_JOIN_TOL,
                             "gap_tol": GAP_TOL,
                             "join_window_sec": JOIN_WINDOW_SEC,
                             "click_window_sec": CLICK_WINDOW_SEC,
                             "click_ratio": CLICK_RATIO,
                             "click_floor": CLICK_FLOOR,
                             "default_target_lufs": DEFAULT_TARGET_LUFS,
                             "true_peak_ceiling_dbtp": TRUE_PEAK_CEILING_DBTP,
                             "silence_noise_db":
                                 audio_measures.SILENCE_NOISE_DB}}
        _IDENTITY = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str)
            .encode("utf-8")).hexdigest()[:16]
    return _IDENTITY


def _unmeasured(problem: str, **extra) -> dict:
    """The read's UNMEASURED-WITH-REMEDY result: no verdict is published
    for a track or a manifest that cannot support one, and the remedy
    is named in the message."""
    return {"ok": False, "fail": True, "checked": list(_CHECKED),
            "message": f"UNMEASURED — {problem}",
            "unmeasured": True, "lines": [], "joins": [], "problems": [],
            "limits": LIMITS,
            "judge": {"kind": "dialogcheck", "code": judge_identity()},
            **extra}


def _decode_samples(track: Path) -> tuple[np.ndarray, int]:
    """The rendered track as samples: float32 at the delivery rate,
    stereo, decoded by ffmpeg — the read's one decode, from which the
    sample-domain measures (jumps, clicks, gaps) are all taken."""
    p = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-i",
         str(track), "-vn", "-f", "f32le", "-ac", "2", "-ar",
         str(AUDIO_RATE), "-"], capture_output=True)
    if p.returncode != 0 or not p.stdout:
        raise DialogError("ffmpeg could not decode the track — "
                          f"{(p.stderr.decode('utf-8', 'replace').strip().splitlines() or ['no message'])[-1]}")
    samples = np.frombuffer(p.stdout, dtype=np.float32).reshape(-1, 2)
    return samples, AUDIO_RATE


def _rms_db(samples: np.ndarray) -> float | None:
    """The RMS level of a window of samples, in dBFS; None when the
    window is digital silence (no level to read)."""
    if samples.size == 0:
        return None
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    if rms <= 0.0:
        return None
    return round(20 * math.log10(rms), 2)


def _sound_edges(amp: np.ndarray, rate: int, start: float, end: float,
                 thr: float) -> tuple[float, float] | None:
    """The sound's own edges around a claimed span: walk from the
    claimed boundaries to where the audio itself starts and stops
    (tolerating dips of EDGE_BRIDGE_SEC inside the sound), so the read
    measures the render's lines, not the manifest's claims about them.
    None when no sound is found within EDGE_WALK_SEC of a boundary."""
    n = len(amp)
    bridge = int(EDGE_BRIDGE_SEC * rate)
    walk = int(EDGE_WALK_SEC * rate)

    def run_start(i: int, lo: int) -> int | None:
        if amp[i] > thr:
            last, below = i, 0
            j = i
            while j > lo:
                j -= 1
                if amp[j] > thr:
                    last, below = j, 0
                else:
                    below += 1
                    if below > bridge:
                        break
            return last
        j = i
        while j < min(n, i + walk):
            if amp[j] > thr:
                return j
            j += 1
        return None

    def run_end(i: int, hi: int) -> int | None:
        if amp[i] > thr:
            last, below = i, 0
            j = i
            while j < hi:
                j += 1
                if amp[j] > thr:
                    last, below = j, 0
                else:
                    below += 1
                    if below > bridge:
                        break
            return last
        j = i
        while j > max(0, i - walk):
            if amp[j] > thr:
                return j
            j -= 1
        return None

    si = min(max(int(round(start * rate)), 0), n - 1)
    ei = min(max(int(round(end * rate)) - 1, 0), n - 1)
    first = run_start(si, max(0, si - walk))
    last = run_end(ei, min(n - 1, ei + walk))
    if first is None or last is None or last < first:
        return None
    return round(first / rate, 3), round((last + 1) / rate, 3)


def _click_read(deltas: np.ndarray, p99: float, at: float, rate: int) -> dict:
    """The click read at one boundary: the largest sample-to-sample step
    within ±CLICK_WINDOW_SEC, and whether it is a click — a wild outlier
    against the track's own step distribution (over CLICK_RATIO × the
    99th percentile) that also clears the absolute floor."""
    half = int(CLICK_WINDOW_SEC * rate)
    c = int(round(at * rate))
    lo, hi = max(0, c - half), min(len(deltas), c + half)
    worst = float(deltas[lo:hi].max()) if hi > lo else 0.0
    return {"at": round(at, 3), "max_step": round(worst, 5),
            "max_step_dbfs": round(20 * math.log10(worst), 2) if worst > 0
            else None,
            "click": bool(worst > CLICK_RATIO * p99 and worst > CLICK_FLOOR)}


def _line_loudness(track: Path, start: float, end: float, work: Path,
                   index: int) -> dict:
    """One line's loudness as it stands in the render: the span cut out
    of the rendered track and measured with the ingest measures
    (ffmpeg ebur128) — the render measured, not the plan re-read."""
    seg = work / f"read-line-{index:03d}.wav"
    ffmpeg_run(["-ss", f"{start:.3f}", "-i", str(track),
                "-t", f"{end - start:.3f}", "-vn", "-ac", "2",
                "-ar", str(AUDIO_RATE), str(seg)])
    return audio_measures.measure_audio(seg)


def dialogcheck(game, track, manifest=None, *, target_lufs: float | None = None) -> dict:
    """The dialog smoothness read: does the rendered track at `track`
    play smoothly — no level jumps, clicks, or wrong gaps at its joins?

    `manifest` is the dialog manifest dict (or a path to one); without
    it, the manifest beside the track is read. Every number is measured
    in the rendered audio; the manifest supplies only the claims (where
    the joins are, what the gaps and target are said to be). `game`
    grounds the one source-side leg — each line against its own
    source's speech map — and may be None, in which case that leg reads
    as a note, not a silence."""
    track = Path(track)
    if not track.is_file():
        return _unmeasured(f"there is no track at {track} — remedy: "
                           "assemble one (dd audio assemble) or name the "
                           "rendered track to read")
    if manifest is None:
        mpath = dialog_manifest_path(track)
        if not mpath.is_file():
            return _unmeasured(f"no dialog manifest beside the track at "
                               f"{mpath} — the read needs the manifest's "
                               "claims (its joins, gaps and target) to "
                               "measure the render against; remedy: "
                               "assemble the track with dd audio assemble, "
                               "which writes the manifest beside it")
        try:
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return _unmeasured(f"the dialog manifest at {mpath} cannot be "
                               f"read: {exc}")
    elif isinstance(manifest, (str, Path)):
        try:
            manifest = json.loads(Path(manifest).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return _unmeasured(f"the dialog manifest at {manifest} cannot "
                               f"be read: {exc}")
    problems = validate_manifest(manifest)
    if problems:
        return _unmeasured("the dialog manifest does not validate: "
                           + "; ".join(problems))
    lines = manifest["lines"]
    target = (float(target_lufs) if target_lufs is not None
              else float(manifest["target_lufs"]))
    target_source = ("the caller's stated target" if target_lufs is not None
                     else manifest.get("target_source",
                                       "the manifest's stated target"))
    try:
        samples, rate = _decode_samples(track)
        whole = audio_measures.measure_audio(track)
    except (DialogError, ValueError, ClipError) as exc:
        return _unmeasured(f"the track at {track} cannot be measured: {exc}")
    sec = len(samples) / rate
    for row in lines:
        if float(row["end"]) > sec + 0.05:
            return _unmeasured(
                f"the manifest's line {row['index']} ends at {row['end']}s "
                f"but the rendered track is {round(sec, 3)}s long — the "
                "manifest does not describe this render; remedy: re-assemble "
                "the track, or read the track its own manifest belongs to")
    amp = np.abs(samples).max(axis=1)
    thr = 10 ** (audio_measures.SILENCE_NOISE_DB / 20)
    deltas = np.abs(np.diff(samples, axis=0)).max(axis=1)
    p99 = float(np.percentile(deltas, 99)) if len(deltas) else 0.0

    line_rows: list[dict] = []
    joins: list[dict] = []
    all_problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="dd-dialogcheck-") as tmp:
        work = Path(tmp)
        for i, row in enumerate(lines):
            edges = _sound_edges(amp, rate, float(row["start"]),
                                 float(row["end"]), thr)
            try:
                got = _line_loudness(track, float(row["start"]),
                                     float(row["end"]), work, i + 1)
                lufs = got["integrated_lufs"]
            except (ValueError, ClipError):
                lufs = None
            entry = {"index": row["index"], "citation": row["citation"],
                     "subject": row.get("subject"),
                     "claimed": {"start": row["start"], "end": row["end"]},
                     "measured_edges": ({"start": edges[0], "end": edges[1]}
                                        if edges else None),
                     "lufs": lufs,
                     "provenance": {"loudness": "ffmpeg ebur128 (BS.1770) "
                                                "over the line's span in "
                                                "the rendered track",
                                    "edges": "the render's own samples, "
                                             "walked from the claimed "
                                             "boundaries"}}
            line_rows.append(entry)
    lufs_values = [r["lufs"] for r in line_rows if r["lufs"] is not None]
    median = statistics.median(lufs_values) if lufs_values else None
    for entry, row in zip(line_rows, lines):
        entry["dev_target"] = (round(entry["lufs"] - target, 2)
                               if entry["lufs"] is not None else None)
        entry["dev_median"] = (round(entry["lufs"] - median, 2)
                               if entry["lufs"] is not None
                               and median is not None else None)
        errs = []
        if entry["lufs"] is None:
            errs.append("its loudness could not be measured in the render")
        else:
            if abs(entry["dev_target"]) > LOUD_LINE_TOL:
                errs.append(f"it measures {entry['lufs']:g} LUFS, "
                            f"{abs(entry['dev_target']):g} LU from the "
                            f"stated target of {target:g} LUFS (the band "
                            f"is ±{LOUD_LINE_TOL:g} LU)")
            if (entry["dev_median"] is not None
                    and abs(entry["dev_median"]) > LOUD_LINE_TOL):
                errs.append(f"it sits {abs(entry['dev_median']):g} LU from "
                            f"the track's own line median of {median:g} "
                            f"LUFS (the band is ±{LOUD_LINE_TOL:g} LU)")
        # The source-side leg: speech running past the cited span's end
        # in the line's own source names a line cut mid-speech.
        note = None
        if game is not None:
            try:
                rec = audio_ingest.load_audio(game, row["audio"])
                speech = rec["measures"].get("speech") or []
                end = float(row["span"]["end"])
                src_sec = float(rec["audio"]["sec"])
                for span in speech:
                    if (span["start"] <= end <= span["end"]
                            and span["end"] - end > CUT_MID_SPEECH_SEC
                            and src_sec - end > CUT_MID_SPEECH_SEC):
                        errs.append(
                            f"its source's speech runs to "
                            f"{span['end']:g}s, {round(span['end'] - end, 3)}s "
                            f"past the cited span's end at {end:g}s — the "
                            "line reads as cut mid-speech")
                        break
            except ValueError:
                note = ("its source record could not be read; the "
                        "cut-mid-speech leg is unmeasured for this line")
        entry["problems"] = errs
        if note:
            entry["note"] = note
        all_problems += [f"line {entry['index']} ({entry['citation']}): {e}"
                         for e in errs]

    half_win = int(JOIN_WINDOW_SEC * rate)
    for i in range(len(lines) - 1):
        a, b = line_rows[i], line_rows[i + 1]
        claimed_gap = float(lines[i]["gap_after"])
        join: dict = {"index": i + 1,
                      "between": [a["index"], b["index"]],
                      "claimed_gap": claimed_gap}
        errs = []
        # Level jump: RMS windows just inside each side of the join.
        a_end = a["measured_edges"]["end"] if a["measured_edges"] \
            else float(lines[i]["end"])
        b_start = b["measured_edges"]["start"] if b["measured_edges"] \
            else float(lines[i + 1]["start"])
        before = samples[max(0, int(a_end * rate) - half_win):
                         int(a_end * rate)]
        after = samples[int(b_start * rate):
                        int(b_start * rate) + half_win]
        rms_before, rms_after = _rms_db(before), _rms_db(after)
        if rms_before is None or rms_after is None:
            join["jump_lu"] = None
            join["note"] = ("a level-jump window either side of this join "
                            "is silent in the render; the jump is "
                            "unmeasured for this join")
        else:
            jump = round(abs(rms_after - rms_before), 2)
            scripted = bool(lines[i].get("note") or lines[i + 1].get("note"))
            join.update({"jump_lu": jump, "scripted": scripted})
            if jump > LOUD_JOIN_TOL and not scripted:
                errs.append(f"the level jumps {jump:g} LU across the join "
                            f"({rms_before:g} dBFS before, {rms_after:g} "
                            f"dBFS after; the band is {LOUD_JOIN_TOL:g} LU "
                            "with no scripted reason in the manifest)")
        # Clicks at both boundaries of the join's gap.
        clicks = [_click_read(deltas, p99, a_end, rate),
                  _click_read(deltas, p99, b_start, rate)]
        join["clicks"] = clicks
        for c in clicks:
            if c["click"]:
                errs.append(f"a click at {c['at']:g}s: a sample-to-sample "
                            f"step of {c['max_step']:g} "
                            f"({c['max_step_dbfs']:g} dBFS), over "
                            f"{CLICK_RATIO:g}× the track's own "
                            f"99th-percentile step of {round(p99, 5):g} and "
                            f"over the {CLICK_FLOOR:g} floor")
        # The gap, measured off the render's own edges.
        if a["measured_edges"] and b["measured_edges"]:
            measured_gap = round(b["measured_edges"]["start"]
                                 - a["measured_edges"]["end"], 3)
            deviation = round(measured_gap - claimed_gap, 3)
            join["gap"] = {"claimed": claimed_gap,
                           "measured": measured_gap, "deviation": deviation}
            if abs(deviation) > GAP_TOL:
                if measured_gap < 0:
                    errs.append(f"the lines overlap by "
                                f"{abs(measured_gap):g}s in the render "
                                f"where the manifest claims a gap of "
                                f"{claimed_gap:g}s (the band is "
                                f"±{GAP_TOL:g}s)")
                else:
                    errs.append(f"the gap measures {measured_gap:g}s in "
                                f"the render, {abs(deviation):g}s from the "
                                f"manifest's claimed {claimed_gap:g}s "
                                f"(the band is ±{GAP_TOL:g}s)")
        else:
            join["gap"] = {"claimed": claimed_gap, "measured": None,
                           "deviation": None}
            join["note"] = ((join.get("note") or "")
                            + " the gap is unmeasured for this join: a "
                              "line's sound could not be found in the "
                              "render near its claimed span").strip()
        join["problems"] = errs
        all_problems += [f"join {join['index']} (lines {a['index']} → "
                         f"{b['index']}): {e}" for e in errs]
        joins.append(join)

    track_row = {"integrated_lufs": whole["integrated_lufs"],
                 "true_peak_dbtp": whole["true_peak_dbtp"],
                 "lra_lu": whole["lra_lu"], "sec": round(sec, 3),
                 "step_p99": round(p99, 5)}
    if (whole["true_peak_dbtp"] is not None
            and whole["true_peak_dbtp"] > TRUE_PEAK_CEILING_DBTP):
        all_problems.append(f"the track's true peak is "
                            f"{whole['true_peak_dbtp']:g} dBTP, over the "
                            f"{TRUE_PEAK_CEILING_DBTP:g} dBTP ceiling")
    ok = not all_problems
    if ok:
        message = (f"the track plays smooth against the stated norms: "
                   f"{len(lines)} line(s) within ±{LOUD_LINE_TOL:g} LU of "
                   f"the {target:g} LUFS target ({target_source}) and of "
                   f"the track's own median, {len(joins)} join(s) with no "
                   f"unscripted jump over {LOUD_JOIN_TOL:g} LU, no clicks, "
                   f"and every gap within ±{GAP_TOL:g}s of its claim. "
                   + LIMITS)
    else:
        message = (f"the track does not play smooth: {len(all_problems)} "
                   f"problem(s) — " + "; ".join(all_problems) + ". "
                   + LIMITS)
    return {"ok": ok, "fail": not ok, "checked": list(_CHECKED),
            "message": message, "unmeasured": False,
            "target_lufs": target, "target_source": target_source,
            "target_note": TARGET_PROVISIONAL_NOTE,
            "median_lufs": (round(median, 2) if median is not None else None),
            "lines": line_rows, "joins": joins, "track": track_row,
            "problems": all_problems, "limits": LIMITS,
            "judge": {"kind": "dialogcheck", "code": judge_identity()}}
