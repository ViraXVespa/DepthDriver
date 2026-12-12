"""The measures of one audio file (issue #1586, voice tracking slice 1).

The processing chain's first reads, taken at ingest and published on the
audio record: how loud the file is, where it is silent, and where it
speaks. Every number here is ffmpeg's own — the `ebur128` filter reads
loudness to the BS.1770 standard (integrated loudness, true peak,
loudness range) and `silencedetect` maps the silence; the speech spans
are the silence map's complement inside the file's length, the v1 voice
activity read the design names. No number is computed in Python and none
is estimated: a file ffmpeg cannot read fails in ffmpeg's words, and the
record carries the measuring commands and the ffmpeg version as the
measures' provenance, so a later reader knows exactly what produced each
number (the judge pattern: published numbers, per-measure provenance).

ffmpeg is the same optional external program the clip tools use
(`depthdriver.clip`: `DD_FFMPEG` / PATH), reached through that module —
no new binary dependency.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from depthdriver.clip import ClipError, ffmpeg_path, ffprobe_path

# The silence read's settings, named: a stretch counts as silence when it
# sits at or below SILENCE_NOISE_DB for at least SILENCE_MIN_SEC seconds.
SILENCE_NOISE_DB = -50.0
SILENCE_MIN_SEC = 0.5

_I_RE = re.compile(r"^\s*I:\s*(-?[\d.]+) LUFS", re.M)
_LRA_RE = re.compile(r"^\s*LRA:\s*(-?[\d.]+) LU", re.M)
_PEAK_RE = re.compile(r"^\s*Peak:\s*(-?[\d.]+) dBFS", re.M)
_SIL_START = re.compile(r"silence_start: (-?[\d.]+)")
_SIL_END = re.compile(r"silence_end: (-?[\d.]+)")


def ffmpeg_version() -> str:
    """The first line of `ffmpeg -version` — the measurer's identity."""
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-version"],
                       capture_output=True, text=True)
    lines = p.stdout.strip().splitlines()
    return lines[0].strip() if lines else "ffmpeg (version unread)"


def audio_facts(path) -> dict:
    """{stored facts} of the first audio stream: rate, channels, codec, seconds.

    A file with no audio stream, or one ffprobe cannot read, is refused in
    plain words — an audio ingest of a silent or unreadable file is a
    named failure, never an empty record. (The clip tools' probe reads
    video-shaped entries only, so the audio facts probe for their own.)
    """
    import json as _json
    p = subprocess.run([ffprobe_path(), "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,sample_rate,channels,duration"
                        ":format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        last = (p.stderr.strip().splitlines() or ["no message"])[-1]
        raise ValueError(f"cannot read {path} as audio: {last}")
    d = _json.loads(p.stdout)
    streams = d.get("streams", [])
    aud = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if aud is None:
        raise ValueError(f"{path} has no audio stream — nothing to ingest as audio")
    sec = aud.get("duration") or d.get("format", {}).get("duration") or 0
    return {"sec": round(float(sec), 3), "rate": int(aud.get("sample_rate") or 0),
            "channels": int(aud.get("channels") or 0),
            "codec": aud.get("codec_name", "")}


def _run_measure(args: list[str], what: str) -> str:
    """One ffmpeg analysis run; its stderr is the report the filters write."""
    p = subprocess.run([ffmpeg_path(), "-hide_banner", "-nostats", *args],
                       capture_output=True, text=True)
    if p.returncode != 0:
        last = (p.stderr.strip().splitlines() or ["no message"])[-1]
        raise ValueError(f"ffmpeg could not read the file for {what}: {last}")
    return p.stderr


def measure_audio(path, *, sec: float | None = None) -> dict:
    """The measures block of one audio file, in the record's shape.

    `sec` is the file's length when the caller already probed it (the
    silence map is clipped to it, and the speech spans complement inside
    it); without it the file is probed here. The block names its own
    provenance: the ffmpeg version and the two measuring commands.
    """
    path = Path(path)
    if sec is None:
        sec = audio_facts(path)["sec"]
    loud_cmd = ["-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"]
    loud = _run_measure(loud_cmd, "the loudness read")
    summary = loud[loud.rfind("Summary:"):]
    i_m = _I_RE.search(summary)
    peak_m = _PEAK_RE.search(summary)
    if i_m is None or peak_m is None:
        raise ValueError(f"ffmpeg's loudness read of {path} named no integrated "
                         "loudness or true peak — the file may be silent or unreadable")
    lra_m = _LRA_RE.search(summary)
    sil_cmd = ["-i", str(path), "-vn", "-af",
               f"silencedetect=noise={SILENCE_NOISE_DB:g}dB:d={SILENCE_MIN_SEC:g}",
               "-f", "null", "-"]
    sil = _run_measure(sil_cmd, "the silence read")
    silence = _silence_spans(sil, sec)
    return {
        "integrated_lufs": round(float(i_m.group(1)), 2),
        "true_peak_dbtp": round(float(peak_m.group(1)), 2),
        "lra_lu": round(float(lra_m.group(1)), 2) if lra_m else None,
        "speech": _speech_spans(silence, sec),
        "silence": silence,
        "problem": None,
        "provenance": {
            "by": "ffmpeg ebur128 (BS.1770) + silencedetect",
            "ffmpeg": ffmpeg_version(),
            "commands": ["ffmpeg " + " ".join(loud_cmd), "ffmpeg " + " ".join(sil_cmd)],
            "silence_noise_db": SILENCE_NOISE_DB,
            "silence_min_sec": SILENCE_MIN_SEC,
        },
    }


def _silence_spans(stderr: str, sec: float) -> list[dict]:
    """The silence map from silencedetect's lines: spans with boundaries,
    clipped to the file and in time order. A silence ffmpeg leaves open at
    the end of the file closes at the file's end."""
    starts = [float(x) for x in _SIL_START.findall(stderr)]
    ends = [float(x) for x in _SIL_END.findall(stderr)]
    spans = []
    for i, start in enumerate(starts):
        end = ends[i] if i < len(ends) else sec
        start, end = max(0.0, start), min(float(sec), end)
        if end > start:
            spans.append({"start": round(start, 3), "end": round(end, 3)})
    return spans


def _speech_spans(silence: list[dict], sec: float) -> list[dict]:
    """Where the file speaks: the silence map's complement inside [0, sec]."""
    spans, at = [], 0.0
    for row in silence:
        if row["start"] > at:
            spans.append({"start": round(at, 3), "end": row["start"]})
        at = max(at, row["end"])
    if sec > at:
        spans.append({"start": round(at, 3), "end": round(float(sec), 3)})
    return spans
