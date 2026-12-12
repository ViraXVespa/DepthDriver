"""The transcript step of video ingest (issue #1012): speech, with timestamps.

Transcription is a provider boundary, the way tag suggestions are a callable
the studio fills with its local model and practice mode fills with a fake
(`depthdriver.data.suggest`). This module defines the shape — a provider
takes an audio file and returns segments, each {start, end, text} in
seconds — and the one real provider DepthDriver ships: an external command
named in the host file's [whisper] section. That command is where the model
lives (large Whisper on the laptop GPU is the intended home; the ingest
then runs on that machine, submitted through its job queue like any live
laptop work). The command contract is deliberately small: `{audio}` in the
template is replaced with the extracted audio's path, `{out}` with the file
the command must write its answer to — a JSON list of segments, or an
object holding them under "segments" (the shape whisper-class tools already
write). DepthDriver never transcribes by guessing: with no provider
configured, the video's record says so in plain words and the step stops.

Tests and practice use `fixture_transcriber`, which returns the segments it
was handed — a stand-in at the boundary, labelled as the fixture it is on
the record, never presented as a model's work.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

from depthdriver import video_ingest
from depthdriver.clip import run as ffmpeg_run
from depthdriver.config.host import load_host


class TranscriptionError(RuntimeError):
    """A transcription provider ran and failed, or answered in a bad shape."""


class FixtureTranscriber:
    """The test/practice provider: returns the segments it was handed."""

    name = "fixture"

    def __init__(self, segments: list[dict]):
        self._segments = segments

    def __call__(self, audio: Path, language: str = "") -> list[dict]:
        return [dict(s) for s in self._segments]


class CommandTranscriber:
    """The real provider: an external transcription command from the host file.

    The template's `{audio}` is replaced with the audio file's path and
    `{out}` with the JSON file the command must write (a list of segments,
    or an object with a "segments" list; each segment names start, end and
    text, in seconds — the shape whisper-class tools write).
    """

    name = "command"

    def __init__(self, template: str):
        self.template = template

    def __call__(self, audio: Path, language: str = "") -> list[dict]:
        with tempfile.TemporaryDirectory(prefix="dd-transcribe-") as tmp:
            out = Path(tmp) / "segments.json"
            cmd = self.template.replace("{audio}", str(audio)).replace("{out}", str(out))
            proc = subprocess.run(_split_command(cmd), capture_output=True, text=True)
            if proc.returncode != 0:
                last = (proc.stderr.strip().splitlines() or ["no message"])[-1]
                raise TranscriptionError(f"the transcription command failed: {last}")
            if not out.is_file():
                raise TranscriptionError(
                    "the transcription command wrote no segments file — its template "
                    "must name {out} as the JSON file to write")
            try:
                data = json.loads(out.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise TranscriptionError(f"the transcription command's answer is not JSON: {exc}") from None
        return data["segments"] if isinstance(data, dict) else data


def _split_command(cmd: str) -> list[str]:
    """The template as an argv list. POSIX splitting eats the backslashes
    out of Windows paths (a drive-letter path comes back with every
    backslash gone), which is one reason the live route never ran on the
    laptop: there, split without POSIX rules and take one layer of
    quoting off each token instead."""
    if os.name != "nt":
        return shlex.split(cmd)
    parts = []
    for token in shlex.split(cmd, posix=False):
        if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
            token = token[1:-1]
        parts.append(token)
    return parts


def resolve_transcriber(explicit=None):
    """The provider an ingest step should use: an explicitly handed one
    first, then the host file's [whisper] command, else None."""
    if explicit is not None:
        return explicit
    command = (load_host().get("whisper") or {}).get("command") or ""
    return CommandTranscriber(command) if command.strip() else None


def check_segments(raw) -> list[dict]:
    """Provider output, validated into the record's shape: segments with
    numeric start/end and non-empty text, in time order."""
    if not isinstance(raw, list):
        raise TranscriptionError("the transcription provider's answer is not a list of segments")
    segments = []
    for row in raw:
        if not isinstance(row, dict) or "text" not in row:
            raise TranscriptionError("a transcription segment names no text")
        try:
            start, end = float(row["start"]), float(row["end"])
        except (KeyError, TypeError, ValueError):
            raise TranscriptionError("a transcription segment's start/end are not numbers") from None
        text = str(row["text"]).strip()
        if text:
            segments.append({"start": round(start, 3), "end": round(end, 3), "text": text})
    return sorted(segments, key=lambda s: s["start"])


def run_provider(provider, audio: Path, language: str = "") -> list[dict]:
    """One provider over one audio file, its answer validated into the
    record's segment shape. The core every source family's transcript
    step shares (video here, audio in `depthdriver.audio_transcribe`):
    a provider's own failure surfaces in its words, as a
    TranscriptionError either way."""
    try:
        return check_segments(provider(audio, language))
    except TranscriptionError:
        raise
    except Exception as exc:  # a provider's own failure, in its words
        raise TranscriptionError(str(exc)) from None


def extract_audio(game, video_id: str, dest: Path) -> Path:
    """The video's audio track as a 16 kHz mono WAV the providers consume."""
    rec = video_ingest.load_video(game, video_id)
    src = video_ingest.video_dir(game, video_id) / rec["video"]["stored"]
    ffmpeg_run(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(dest)])
    return dest


def transcribe_video(game, video_id: str, *, transcriber=None, language: str = "") -> dict:
    """Run the transcript step for one ingested video and return its record.

    The outcome is written on the record either way: the segments and the
    provider's name when one ran, or a plain-words problem when the video
    has no audio or no provider is configured — never an invented word.
    """
    rec = video_ingest.load_video(game, video_id)
    if not rec["video"]["audio"]:
        rec["transcript"] = {"provider": None, "segments": [],
                             "problem": "the video has no audio track to transcribe"}
        video_ingest._save(game, rec)
        return rec
    provider = resolve_transcriber(transcriber)
    if provider is None:
        rec["transcript"] = {"provider": None, "segments": [],
                             "problem": "no transcription provider is configured — set the "
                                        "[whisper] command in the host file (on the laptop, "
                                        "the large-Whisper route) and run the step there"}
        video_ingest._save(game, rec)
        return rec
    with tempfile.TemporaryDirectory(prefix="dd-transcribe-") as tmp:
        audio = extract_audio(game, video_id, Path(tmp) / "audio.wav")
        segments = run_provider(provider, audio, language)
    rec["transcript"] = {"provider": getattr(provider, "name", "custom"),
                         "segments": segments, "problem": None}
    video_ingest._save(game, rec)
    return rec
