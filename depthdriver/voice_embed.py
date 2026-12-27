"""The voice embedding step of audio ingest (issue #1586, voice slice 3):
a speaker embedding for a stretch of speech, and the first consistency
read over one.

Embedding is a provider boundary, the way transcription is
(`depthdriver.video_transcribe`): a provider takes an audio file and
returns a speaker embedding — a vector in one named model's space —
and the one real provider DepthDriver ships is an external command
named in the host file's [embedder] section. That command is where the
model lives (SpeechBrain's ECAPA-TDNN on the laptop is the reference
payload; DepthDriver's core gains no model dependency, so the model
can be swapped without touching records). The command's answer must
name the embedder that produced the vector — model, library version,
weights source — because embeddings from different models live in
different spaces: an embedding without its embedder's identity cannot
be compared, cannot be stored honestly, and is refused here by name.

Over that boundary sits `voicecheck`, the voice consistency read, in
the house judge shape ({ok, fail, checked, message} plus the published
numbers, per-measure provenance, and a source-closure identity over
the judge's own code and thresholds). Enrolment spans of one voice
build a profile-to-be — centroid, the profile's own scatter, the
citations it was built from — left `proposed`: a person confirms a
profile before it may ground an attribution (that machinery is the
subject voice block's, a later slice). A query span is then scored
against the profile with both numbers published: cosine to the
centroid, and cosine to the profile's least-similar enrolment span —
a take can sit near a centroid while sounding like none of the actual
enrolment audio, and the second number is the one that says so.

The read's honest limits, stated where they bind: a span under
MIN_SPEECH_SEC seconds of speech, and any cross-embedder comparison,
read as UNMEASURED with the remedy named — never as a number. Cosine
similarity measures voice likeness as the embedder sees it; it cannot
prove the same human or TTS voice produced a take, and it does not
judge performance. The verdict bands below are measured constants:
calibration on labelled fixture material (the keycal pattern) fitted
them to the reader's own separation — the calibration record, its
distributions and its stated band rule live in
`depthdriver.voicecal`, and a test pins the constants to it.
"""
from __future__ import annotations

import hashlib
import inspect
from datetime import datetime, timezone
import json
import math
import subprocess
import tempfile
from pathlib import Path

from depthdriver import audio_ingest
from depthdriver.clip import run as ffmpeg_run
from depthdriver.config.host import load_host
from depthdriver.video_transcribe import _split_command

# The read's gates and bands, named (they ride in the judge's identity):
# a span needs at least this much speech to embed a voice from; a span
# under SHORT_SPAN_SEC is measured but labelled short; the verdict
# bands over cosine-to-centroid are the calibrated values from
# depthdriver.voicecal (issue #1586, slice 5): fitted inside the
# measured separation gap of the labelled fixture set — same-voice
# floor 0.870, different-voice ceiling 0.375 — by the rule stated
# there, and pinned to that record by the calibration test.
MIN_SPEECH_SEC = 2.0
SHORT_SPAN_SEC = 5.0
BAND_SAME = 0.746
BAND_DRIFT = 0.499
# A profile needs at least two enrolment spans: one span has no
# scatter to publish, and the scatter is half of what a profile is.
MIN_PROFILE_SPANS = 2
# The record leg embeds speech spans at least this long; shorter
# scraps (a breath between silences) carry no voice worth averaging.
MIN_EMBED_SPAN_SEC = 1.0

NO_PROVIDER = ("no embedding provider is configured — set the [embedder] command "
               "in the host file (on the laptop, the SpeechBrain ECAPA route) "
               "and run the step there")


class EmbeddingError(RuntimeError):
    """An embedding provider ran and failed, or answered in a bad shape."""


# ---- the providers ---------------------------------------------------------

class FixtureEmbedder:
    """The test/practice provider: a deterministic spectral stand-in.

    Not a speaker model and never presented as one — it reads the
    audio's average spectrum (192 log-spaced band energies, the
    ECAPA vector's dimension) so the boundary, the profile maths and
    the read can be exercised end to end with no model installed.
    Clips cut from the same sound share its spectrum and read as
    alike; that is all it claims.
    """

    name = "fixture"
    identity = "fixture-spectral@depthdriver-1"
    dim = 192

    def __call__(self, audio: Path) -> dict:
        return {"embedding": spectral_embedding(audio), "embedder": self.identity,
                "dim": self.dim}


class CommandEmbedder:
    """The real provider: an external embedding command from the host file.

    The template's `{audio}` is replaced with the audio file's path and
    `{out}` with the JSON file the command must write — an object
    holding the embedding and the embedder that produced it:
    {"embedding": [...], "embedder": "ecapa-voxceleb@speechbrain-1.0",
    "dim": 192}. The identity is the command's own report, carried on
    every vector it produces.
    """

    name = "command"

    def __init__(self, template: str):
        self.template = template

    def __call__(self, audio: Path) -> dict:
        with tempfile.TemporaryDirectory(prefix="dd-embed-") as tmp:
            out = Path(tmp) / "embedding.json"
            cmd = self.template.replace("{audio}", str(audio)).replace("{out}", str(out))
            proc = subprocess.run(_split_command(cmd), capture_output=True, text=True)
            if proc.returncode != 0:
                last = (proc.stderr.strip().splitlines() or ["no message"])[-1]
                raise EmbeddingError(f"the embedding command failed: {last}")
            if not out.is_file():
                raise EmbeddingError(
                    "the embedding command wrote no answer file — its template "
                    "must name {out} as the JSON file to write")
            try:
                return json.loads(out.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise EmbeddingError(f"the embedding command's answer is not JSON: {exc}") from None



def _now() -> str:
    """The build stamp, read from the clock directly: the store's
    timestamp expression, carried at the site the way the store layer
    itself carries it (core/backends) rather than importing the store
    for a clock (issue #1794)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

def spectral_embedding(audio: Path) -> list[float]:
    """The fixture provider's vector: 192 log-spaced band energies of
    the file's average spectrum, mean-centred (the cepstral-mean
    trick speaker systems use to drop the channel's shared floor —
    uncentred, every voice's bands share enough energy to read as
    alike) and L2-normalised. Deterministic — the same file always
    reads the same vector."""
    import wave

    import numpy as np

    with wave.open(str(audio), "rb") as w:
        rate, width, channels = w.getframerate(), w.getsampwidth(), w.getnchannels()
        raw = w.readframes(w.getnframes())
    if width != 2 or not raw:
        raise EmbeddingError(f"the fixture embedder reads 16-bit WAV audio; {audio} is not one")
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if not samples.size:
        raise EmbeddingError(f"{audio} holds no samples to embed")
    size = 4096
    window = np.hanning(size)
    total = np.zeros(size // 2 + 1)
    count = 0
    for at in range(0, max(1, len(samples) - size + 1), size // 2):
        frame = samples[at:at + size]
        if len(frame) < size:
            frame = np.pad(frame, (0, size - len(frame)))
        total += np.abs(np.fft.rfft(frame * window))
        count += 1
    spectrum = total / max(1, count)
    freqs = np.fft.rfftfreq(size, 1.0 / rate)
    edges = np.logspace(math.log10(50.0), math.log10(rate / 2.0), FixtureEmbedder.dim + 1)
    bands = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        in_band = spectrum[(freqs >= lo) & (freqs < hi)]
        bands.append(float(in_band.mean()) if in_band.size else 0.0)
    logs = [math.log1p(b * 1000.0) for b in bands]
    mean = sum(logs) / len(logs)
    centred = [x - mean for x in logs]
    return _normalise(centred) if any(centred) else _normalise(logs)


def resolve_embedder(explicit=None):
    """The provider a voice step should use: an explicitly handed one
    first, then the host file's [embedder] command, else None."""
    if explicit is not None:
        return explicit
    command = (load_host().get("embedder") or {}).get("command") or ""
    return CommandEmbedder(command) if command.strip() else None


def check_embedding(raw) -> dict:
    """A provider's answer, validated into the family's shape: the
    vector L2-normalised, its length, and the embedder identity that
    produced it — an answer naming no embedder is refused, because the
    vector's space would be unknown."""
    if not isinstance(raw, dict) or "embedding" not in raw:
        raise EmbeddingError(
            "the embedding provider's answer names no embedding — it must write "
            "an object holding the embedding and the embedder that produced it")
    embedder = str(raw.get("embedder") or "").strip()
    if not embedder:
        raise EmbeddingError(
            "the embedding provider's answer names no embedder — an embedding "
            "without the identity of the model that produced it cannot be "
            "compared or stored")
    try:
        vec = [float(x) for x in raw["embedding"]]
    except (TypeError, ValueError):
        raise EmbeddingError("the embedding provider's answer is not a list of numbers") from None
    if len(vec) < 8:
        raise EmbeddingError(f"the embedding provider's answer is {len(vec)} numbers — "
                             "too few to be a speaker embedding's space")
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        raise EmbeddingError("the embedding provider's answer is a zero vector — "
                             "the audio carried nothing it could read")
    return {"embedding": [x / norm for x in vec], "embedder": embedder, "dim": len(vec)}


def run_embedder(provider, audio: Path) -> dict:
    """One provider over one audio file, its answer validated into the
    family's shape. A provider's own failure surfaces in its words, as
    an EmbeddingError either way."""
    try:
        return check_embedding(provider(audio))
    except EmbeddingError:
        raise
    except Exception as exc:  # a provider's own failure, in its words
        raise EmbeddingError(str(exc)) from None


# ---- vectors -----------------------------------------------------------------

def _normalise(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two vectors (both are stored normalised;
    the division keeps the read honest for a handed-in profile)."""
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


# ---- spans -------------------------------------------------------------------

def speech_seconds(record: dict, start: float, end: float) -> float:
    """How much of the span [start, end] the record's measures read as
    speech — the gate the read applies, measured off the record's own
    silence map, never off the span's clock length."""
    measures = record.get("measures") or {}
    speech = measures.get("speech")
    if measures.get("problem") or not isinstance(speech, list):
        raise EmbeddingError(
            f"the record of {record.get('id')} carries no speech map to gate "
            "against — re-ingest it so its measures are taken")
    total = 0.0
    for row in speech:
        total += max(0.0, min(end, row["end"]) - max(start, row["start"]))
    return round(total, 3)


def _extract_span(game, record: dict, start: float, end: float, dest: Path) -> Path:
    """One cited stretch of the stored audio as a 16 kHz mono WAV —
    the providers' input shape, and a working file: the store keeps
    the original."""
    src = audio_ingest.audio_dir(game, record["id"]) / record["audio"]["stored"]
    ffmpeg_run(["-ss", f"{start:.3f}", "-i", str(src), "-t", f"{end - start:.3f}",
                "-vn", "-ac", "1", "-ar", "16000", str(dest)])
    return dest


def embed_span(game, citation: str, *, embedder=None) -> dict:
    """Embed one cited span of an ingested audio source. The row
    carries the vector and everything the read needs to stand on: the
    citation at the record's own precision, the provider and embedder
    identity, and the span's measured speech seconds."""
    audio_id, start, end = audio_ingest.parse_citation(citation)
    if end is None:
        raise ValueError(f"{citation!r} names a moment, not a stretch — cite a span "
                         "(audio-id@MM:SS-MM:SS) to embed it")
    provider = resolve_embedder(embedder)
    if provider is None:
        raise EmbeddingError(NO_PROVIDER)
    rec = audio_ingest.load_audio(game, audio_id)
    span = audio_ingest.span_at(game, audio_id, start, end)  # bounds, in plain words
    with tempfile.TemporaryDirectory(prefix="dd-embed-") as tmp:
        wav = _extract_span(game, rec, span["start"], span["end"], Path(tmp) / "span.wav")
        got = run_embedder(provider, wav)
    return {"citation": span["citation"], "id": audio_id,
            "start": span["start"], "end": span["end"],
            "provider": getattr(provider, "name", "custom"),
            "embedder": got["embedder"], "dim": got["dim"],
            "embedding": got["embedding"],
            "speech_sec": speech_seconds(rec, span["start"], span["end"])}


# ---- the profile-to-be ---------------------------------------------------------

def build_profile(rows: list[dict], *, by: str = "") -> dict:
    """A profile-to-be from enrolment spans of one voice (embed_span
    rows): the centroid, the profile's own scatter, and the citations
    it was built from — state `proposed`, always: building a profile
    is a measurement, and a person confirms it before it may ground an
    attribution. Mixed embedders and too-short spans are refused by
    name: a profile is only ever one model's space, and only ever
    built from speech long enough to hold a voice."""
    if len(rows) < MIN_PROFILE_SPANS:
        raise ValueError(
            f"a voice profile needs at least {MIN_PROFILE_SPANS:g} enrolment spans — "
            "one span has no scatter to publish, and the scatter is half of "
            "what a profile is; enrol a second span of the same voice")
    embedders = sorted({r["embedder"] for r in rows})
    if len(embedders) > 1:
        raise ValueError(
            "the enrolment spans were embedded by different embedders "
            f"({' and '.join(embedders)}) — embeddings from different models live "
            "in different spaces and are never compared; re-embed every span "
            "with one embedder")
    dims = sorted({r["dim"] for r in rows})
    if len(dims) > 1:
        raise ValueError(
            f"the enrolment spans' embeddings disagree in dimension ({dims}) — "
            "they are not one embedder's space; re-embed every span with one embedder")
    for row in rows:
        if row["speech_sec"] < MIN_SPEECH_SEC:
            raise ValueError(
                f"{row['citation']} holds {row['speech_sec']:g}s of speech — too "
                f"little to enrol a voice from (a span needs at least "
                f"{MIN_SPEECH_SEC:g}s of speech); enrol a longer stretch")
    dim = rows[0]["dim"]
    centroid = _normalise([sum(r["embedding"][i] for r in rows) / len(rows)
                           for i in range(dim)])
    enrolment = [{"citation": r["citation"], "embedding": r["embedding"],
                  "speech_sec": r["speech_sec"],
                  "cos_to_centroid": round(_cosine(r["embedding"], centroid), 4)}
                 for r in rows]
    pairs = [_cosine(rows[i]["embedding"], rows[j]["embedding"])
             for i in range(len(rows)) for j in range(i + 1, len(rows))]
    return {"state": "proposed", "embedder": embedders[0], "dim": dim,
            "centroid": [round(x, 6) for x in centroid],
            "spread": {"n_spans": len(rows),
                       "mean_pairwise_cos": round(sum(pairs) / len(pairs), 4),
                       "min_cos_to_centroid": min(e["cos_to_centroid"] for e in enrolment)},
            "built_from": [r["citation"] for r in rows],
            "built_at": _now(), "built_by": by or "",
            "enrolment": enrolment}


def profile_summary(profile: dict) -> dict:
    """The profile as a read publishes it: its identity and scatter,
    without the vectors themselves."""
    return {"state": profile["state"], "embedder": profile["embedder"],
            "dim": profile["dim"], "spread": profile["spread"],
            "built_from": profile["built_from"], "built_at": profile["built_at"],
            "built_by": profile["built_by"]}


# ---- the read ------------------------------------------------------------------

_IDENTITY: str | None = None


def judge_identity() -> str:
    """The voicecheck judge's identity: a source-closure hash of the
    code that produces its verdicts plus its thresholds, the judgeid
    pattern — a change to the read or its bands moves the identity, so
    a verdict is always a fact about the judge as it now stands."""
    global _IDENTITY
    if _IDENTITY is None:
        units = {fn.__name__: inspect.getsource(fn)
                 for fn in (voicecheck, build_profile, _cosine, check_embedding)}
        payload = {"kind": "voicecheck", "units": units,
                   "bands": {"same": BAND_SAME, "drift": BAND_DRIFT,
                             "min_speech_sec": MIN_SPEECH_SEC,
                             "short_span_sec": SHORT_SPAN_SEC}}
        _IDENTITY = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
    return _IDENTITY


def _unmeasured(checked: list[str], problem: str, **extra) -> dict:
    """The read's UNMEASURED-WITH-REMEDY result: no number is published
    for a span or a comparison that cannot support one, and the remedy
    is named in the message."""
    return {"ok": False, "fail": True, "checked": checked,
            "message": f"UNMEASURED — {problem}",
            "unmeasured": True, "cos": None, "cos_min_profile_span": None,
            "band": "unmeasured",
            "judge": {"kind": "voicecheck", "code": judge_identity()}, **extra}


def voicecheck(game, take: str, enrol: list[str] | tuple = (), *,
               profile: dict | None = None, embedder=None, by: str = "") -> dict:
    """The voice consistency read: does the take at `take` (a span
    citation) sound like the voice of the enrolment spans — and by how
    much, measured how?

    The profile is built from `enrol` (span citations of one voice) or
    handed in as `profile` (a build_profile result). Both numbers are
    published with their provenance: cosine to the profile centroid,
    and cosine to the profile's least-similar enrolment span. A take
    with too little speech, and a take embedded by a different
    embedder than the profile, read UNMEASURED with the remedy named.
    """
    checked = ["cosine of the take to the profile centroid",
               "cosine of the take to the profile's least-similar enrolment span",
               "the take's measured speech seconds",
               "embedder agreement between the take and the profile"]
    provider = resolve_embedder(embedder)
    if provider is None:
        return _unmeasured(checked, NO_PROVIDER)
    if profile is None:
        if not enrol:
            raise ValueError("voicecheck needs enrolment spans or a built profile")
        rows = [embed_span(game, c, embedder=provider) for c in enrol]
        try:
            profile = build_profile(rows, by=by)
        except ValueError as exc:
            return _unmeasured(checked, str(exc))
    summary = profile_summary(profile)
    row = embed_span(game, take, embedder=provider)
    if row["embedder"] != profile["embedder"]:
        return _unmeasured(
            checked,
            f"the take was embedded with {row['embedder']} but the profile was "
            f"built with {profile['embedder']} — embeddings from different models "
            "live in different spaces and are never compared; remedy: re-embed "
            f"the take with {profile['embedder']}, or rebuild the profile with "
            f"{row['embedder']}",
            take={"citation": row["citation"], "speech_sec": row["speech_sec"]},
            profile=summary)
    if row["speech_sec"] < MIN_SPEECH_SEC:
        return _unmeasured(
            checked,
            f"{row['citation']} holds {row['speech_sec']:g}s of speech — too "
            f"little speech to embed a voice from (the read needs at least "
            f"{MIN_SPEECH_SEC:g}s); remedy: cite a longer stretch of the take",
            take={"citation": row["citation"], "speech_sec": row["speech_sec"]},
            profile=summary)
    cos = _cosine(row["embedding"], profile["centroid"])
    least = min(profile["enrolment"], key=lambda e: e["cos_to_centroid"])
    cos_min = _cosine(row["embedding"], least["embedding"])
    short = row["speech_sec"] < SHORT_SPAN_SEC
    if cos >= BAND_SAME:
        band, ok = "consistent", True
        verdict = "is consistent with the profile"
    elif cos >= BAND_DRIFT:
        band, ok = "drift", False
        verdict = "drifts from the profile — review it before it ships"
    else:
        band, ok = "off-profile", False
        verdict = "does not read as the profile's voice"
    message = (f"{row['citation']} {verdict}: cosine {cos:.3f} to the "
               f"{profile['embedder']} profile centroid (built from "
               f"{profile['spread']['n_spans']} spans, {profile['state']}), "
               f"{cos_min:.3f} to its least-similar enrolment span "
               f"{least['citation']}.")
    if short:
        message += (f" Measured on a short span ({row['speech_sec']:g}s of "
                    "speech): the read is real, but its error bars are wide.")
    return {"ok": ok, "fail": not ok, "checked": checked, "message": message,
            "unmeasured": False, "cos": round(cos, 4),
            "cos_min_profile_span": round(cos_min, 4), "band": band,
            "take": {"citation": row["citation"], "speech_sec": row["speech_sec"],
                     "route": "short-span" if short else "full-span"},
            "least_span": least["citation"],
            "profile": summary, "embedder": profile["embedder"],
            "judge": {"kind": "voicecheck", "code": judge_identity()}}


# ---- the record leg --------------------------------------------------------------

def embed_audio(game, audio_id: str, *, embedder=None) -> dict:
    """Run the embedding step for one ingested audio source and return
    its record. The record's voice block takes the embedding of the
    source's speech — the L2-normalised mean of its speech spans'
    embeddings, each span long enough to hold a voice — with the
    provider and the embedder identity named; with no provider, or no
    speech long enough, the block states its problem in plain words
    and holds no vector."""
    rec = audio_ingest.load_audio(game, audio_id)
    provider = resolve_embedder(embedder)
    if provider is None:
        rec["voice"] = {"provider": None, "embedder": None, "embedding": None,
                        "problem": NO_PROVIDER}
        audio_ingest._save(game, rec)
        return rec
    spans = [s for s in (rec["measures"].get("speech") or [])
             if s["end"] - s["start"] >= MIN_EMBED_SPAN_SEC]
    if not spans:
        rec["voice"] = {"provider": getattr(provider, "name", "custom"),
                        "embedder": None, "embedding": None,
                        "problem": "the record's speech spans are all under a "
                                   "second — there is no stretch of speech long "
                                   "enough to embed a voice from"}
        audio_ingest._save(game, rec)
        return rec
    vectors, identity = [], None
    with tempfile.TemporaryDirectory(prefix="dd-embed-") as tmp:
        for i, span in enumerate(spans):
            wav = _extract_span(game, rec, span["start"], span["end"],
                                Path(tmp) / f"span-{i}.wav")
            got = run_embedder(provider, wav)
            if identity is None:
                identity = got["embedder"]
            elif got["embedder"] != identity:
                raise EmbeddingError(
                    f"the embedding command answered as {got['embedder']} for one "
                    f"span and {identity} for another — one record, one embedder")
            vectors.append(got["embedding"])
    dim = len(vectors[0])
    mean = _normalise([sum(v[i] for v in vectors) / len(vectors) for i in range(dim)])
    rec["voice"] = {"provider": getattr(provider, "name", "custom"),
                    "embedder": identity,
                    "embedding": [round(x, 6) for x in mean],
                    "problem": None}
    audio_ingest._save(game, rec)
    return rec
