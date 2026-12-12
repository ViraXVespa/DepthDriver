"""The transcript step of audio ingest (issue #1586 slice 2; #1063's
audio leg): an ingested audio source's speech, with timestamps.

Transcription is the provider boundary the video family already ships
(`depthdriver.video_transcribe`): a provider takes an audio file and
returns segments, each {start, end, text} in seconds, and the shipped
real provider is the external command named in the host file's
[whisper] section. This module is that boundary's audio side — it runs
the shared core (`video_transcribe.run_provider`, so a segment is
validated the same way whichever family it came from) over an ingested
audio source and writes the outcome onto the audio record in the video
record's shape: the segments and the provider's name when one ran, or
a plain-words problem when no provider is configured — never an
invented word.

The provider hears a 16 kHz mono WAV, the input shape every speech
model wants and the shape the video step already extracts: the stored
file is converted into a working copy for the run (the store keeps the
original; the analysis copy is a temp file, regenerable). Each landed
segment is citable in the family's one grammar — `audio-id@MM:SS-MM:SS`
with its words attached (`transcript_rows`).
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from depthdriver import audio_ingest
from depthdriver.clip import run as ffmpeg_run
from depthdriver.video_transcribe import (TranscriptionError,  # noqa: F401  (re-exported: one error for the family)
                                          resolve_transcriber, run_provider)


def analysis_copy(game, audio_id: str, dest: Path) -> Path:
    """The stored audio as a 16 kHz mono WAV — the providers' input
    shape, and a working file: the store keeps the original."""
    rec = audio_ingest.load_audio(game, audio_id)
    src = audio_ingest.audio_dir(game, audio_id) / rec["audio"]["stored"]
    ffmpeg_run(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(dest)])
    return dest


def transcript_rows(record: dict) -> list[dict]:
    """The record's transcript segments with their citations attached:
    each row is the segment plus `citation` — `audio-id@MM:SS-MM:SS`,
    the span the words stand at."""
    rows = []
    for seg in record["transcript"]["segments"]:
        rows.append({**seg, "citation": audio_ingest.citation(
            record["id"], seg["start"], seg["end"])})
    return rows


def transcribe_audio(game, audio_id: str, *, transcriber=None, language: str = "") -> dict:
    """Run the transcript step for one ingested audio source and return
    its record. The outcome is written on the record either way: the
    segments and the provider's name when one ran, or a plain-words
    problem when no provider is configured — never an invented word."""
    rec = audio_ingest.load_audio(game, audio_id)
    provider = resolve_transcriber(transcriber)
    if provider is None:
        rec["transcript"] = {"provider": None, "segments": [],
                             "problem": "no transcription provider is configured — set the "
                                        "[whisper] command in the host file (on the laptop, "
                                        "the large-Whisper route) and run the step there"}
        audio_ingest._save(game, rec)
        return rec
    with tempfile.TemporaryDirectory(prefix="dd-transcribe-") as tmp:
        audio = analysis_copy(game, audio_id, Path(tmp) / "audio.wav")
        segments = run_provider(provider, audio, language)
    rec["transcript"] = {"provider": getattr(provider, "name", "custom"),
                         "segments": segments, "problem": None}
    audio_ingest._save(game, rec)
    return rec
