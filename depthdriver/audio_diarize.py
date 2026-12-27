"""Speaker turns and closed-cast attribution for ingested audio
(issue #1586, voice slice 6; the diarization follow-on #1064).

Two layers, built so the first is never dressed as the second:

**Layer 1 — diarization, the commodity layer.** Who speaks when,
as turns: spans of speech with boundaries and a label per turn
(`SPEAKER_00`, `SPEAKER_01`, …). A label says a turn exists and
that the same voice holds these turns; it never says who anyone
is. Diarization is a provider boundary in the family's shape
(`depthdriver.video_transcribe`, `depthdriver.voice_embed`): a
provider takes an audio file and returns turns, and the one real
provider DepthDriver ships is an external command named in the
host file's [diarizer] section — on the reference laptop, the
pyannote speaker-diarization-3.1 pipeline in its own environment,
so DepthDriver's core gains no model dependency and the diarizer
can be swapped without touching records. The command's answer must
name the diarizer that produced the turns, because a turn list
without its maker's identity cannot be weighed later.

Beside the boundary ships the **light diarizer**: VAD speech spans
(the record's own measures, stage 2 of the voice design) +
per-span embeddings through the embedding boundary + agglomerative
clustering over the two. It is the remedy the no-provider state
names, a first-class route rather than a footnote — worse than
the reference pipeline on hard material, ungated, and built
entirely from parts the tool already fields, in the same vector
space the attribution below reads. Which of the two routes a
project should trust is a measurement, not a preference: both are
scored against labelled ground truth by `der` below, and the
comparison on this family's own fixture material is published in
`PUBLISHED_RUN` at the foot of this module.

**Layer 2 — attribution against a closed cast (#1064).** The
caller names the established subjects in the scene — the closed
cast for this record — and each diarized turn is scored against
their voice profiles. Only a **confirmed** profile may ground a
claim: a proposed profile is a measurement, not an enrolment
(#1064's rule — anchors are person-confirmed, never self-enrolled),
so a cast member standing proposed is named in the result as
excluded, and their turns stay unattributed. An attribution lands
on the record **as a claim**, never as bare fact: the subject it
names, its basis in numbers (the turn's match against the
profile's centroid and against its least-similar enrolment span,
and the runner-up it beat), and its confidence — the calibrated
consistency read's verdict band (`depthdriver.voice_embed`'s
bands, fitted in `depthdriver.voicecal`). A turn whose best match
does not clear the consistent band stays **unattributed**, in
those words; a turn two cast members read too closely to separate
is **ambiguous**, with its candidates named; a turn with too
little speech to measure is **unmeasured**, with the remedy
named; a turn the embedder fails on is **failed**, with the
error named — one turn's failure never voids the record's
other turns. Nothing is ever attributed outside the named cast — there
is no open-set identification here, by construction.
"""
from __future__ import annotations

import hashlib
import inspect
import itertools
import json
import subprocess
import tempfile
from pathlib import Path

from depthdriver import audio_ingest, voice_embed
from depthdriver.audio_transcribe import analysis_copy
from depthdriver.config.host import load_host
from depthdriver.video_transcribe import _split_command

# The attribution read's margin: a claim needs its best match to
# beat the runner-up by at least this much cosine, or the turn is
# ambiguous between them — two voices the reader cannot separate
# are named together, never decided by a coin's weight of
# difference. The constant rides in the read's judge identity.
ATTRIBUTION_MARGIN = 0.10

# The light diarizer's clustering threshold: two speech spans join
# one voice when their embeddings' cosine clears this. It sits
# inside the calibrated separation (depthdriver.voicecal:
# different-voice ceiling 0.375, same-voice floor 0.870) nearer its
# middle — a span is claimed for a voice only when it reads more
# like that voice than any different voice in the calibration ever
# read like a profile.
CLUSTER_COS = 0.55

# Speech spans separated by at most this much silence are one turn
# when the same voice holds both: a breath between phrases is not
# a new turn.
MERGE_GAP_SEC = 0.5

NO_DIARIZER = ("no diarization provider is configured — set the [diarizer] command "
               "in the host file (on the laptop, the pyannote route) and run the "
               "step there, or run the light diarizer (dd audio diarize --light), "
               "which needs only the [embedder] command")

NO_EMBEDDER_FOR_LIGHT = ("the light diarizer needs an embedding provider — set the "
                         "[embedder] command in the host file (on the laptop, the "
                         "SpeechBrain ECAPA route) and run the step there")


class DiarizationError(RuntimeError):
    """A diarization provider ran and failed, or answered in a bad shape."""


# ---- the providers ---------------------------------------------------------

class FixtureDiarizer:
    """The test/practice provider: a deterministic light diarizer
    over the fixture embedder's spectrum.

    Not a diarization model and never presented as one — it splits
    the audio on its silences and clusters the spans by their
    average spectra (`voice_embed.spectral_embedding`), so the
    boundary, the record leg and the attribution can be exercised
    end to end with no model installed. Two stretches of one sound
    land in one cluster; that is all it claims.
    """

    name = "fixture"
    identity = "fixture-light@depthdriver-1"

    def __call__(self, audio: Path) -> dict:
        spans = _energy_speech_spans(audio)
        rows = []
        for span in spans:
            vec = None
            if span["end"] - span["start"] >= 0.5:
                piece = _span_file(audio, span)
                try:
                    vec = voice_embed.spectral_embedding(piece)
                finally:
                    piece.unlink(missing_ok=True)
            rows.append({**span, "embedding": vec})
        return {"diarizer": self.identity, "turns": _cluster_turns(rows)}


class CommandDiarizer:
    """The real provider: an external diarization command from the
    host file.

    The template's `{audio}` is replaced with the audio file's path
    and `{out}` with the JSON file the command must write — an
    object holding the turns and the diarizer that produced them:
    {"diarizer": "pyannote-3.1@pyannote.audio-3.3", "turns":
    [{"start": 0.0, "end": 4.2, "speaker": "SPEAKER_00"}, …]}. The
    identity is the command's own report, carried on every turn list
    it produces.
    """

    name = "command"

    def __init__(self, template: str):
        self.template = template

    def __call__(self, audio: Path) -> dict:
        with tempfile.TemporaryDirectory(prefix="dd-diarize-") as tmp:
            out = Path(tmp) / "turns.json"
            cmd = self.template.replace("{audio}", str(audio)).replace("{out}", str(out))
            proc = subprocess.run(_split_command(cmd), capture_output=True, text=True)
            if proc.returncode != 0:
                last = (proc.stderr.strip().splitlines() or ["no message"])[-1]
                raise DiarizationError(f"the diarization command failed: {last}")
            if not out.is_file():
                raise DiarizationError(
                    "the diarization command wrote no answer file — its template "
                    "must name {out} as the JSON file to write")
            try:
                return json.loads(out.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise DiarizationError(f"the diarization command's answer is not JSON: {exc}") from None


def resolve_diarizer(explicit=None):
    """The provider a diarization step should use: an explicitly
    handed one first, then the host file's [diarizer] command, else
    None."""
    if explicit is not None:
        return explicit
    command = (load_host().get("diarizer") or {}).get("command") or ""
    return CommandDiarizer(command) if command.strip() else None


def check_turns(raw) -> dict:
    """A provider's answer, validated into the family's shape: the
    turns sorted by start, each {start, end, speaker} in seconds,
    and the diarizer identity that produced them — an answer naming
    no diarizer is refused, because a turn list without its maker
    cannot be weighed."""
    if not isinstance(raw, dict) or "turns" not in raw:
        raise DiarizationError(
            "the diarization provider's answer names no turns — it must write "
            "an object holding the turns and the diarizer that produced them")
    diarizer = str(raw.get("diarizer") or "").strip()
    if not diarizer:
        raise DiarizationError(
            "the diarization provider's answer names no diarizer — a turn list "
            "without the identity of the model that produced it cannot be "
            "weighed or stored")
    if not isinstance(raw["turns"], list):
        raise DiarizationError("the diarization provider's turns are not a list")
    turns = []
    for i, row in enumerate(raw["turns"]):
        if not isinstance(row, dict):
            raise DiarizationError(f"turn {i} of the diarization answer is not an object")
        try:
            start, end = float(row["start"]), float(row["end"])
        except (KeyError, TypeError, ValueError):
            raise DiarizationError(
                f"turn {i} of the diarization answer carries no numeric start/end") from None
        speaker = str(row.get("speaker") or "").strip()
        if not speaker:
            raise DiarizationError(f"turn {i} of the diarization answer names no speaker label")
        if end <= start:
            raise DiarizationError(
                f"turn {i} of the diarization answer ends at {end:g} before it "
                f"starts at {start:g}")
        turns.append({"start": round(start, 3), "end": round(end, 3), "speaker": speaker})
    turns.sort(key=lambda t: (t["start"], t["end"]))
    return {"diarizer": diarizer, "turns": turns}


def run_diarizer(provider, audio: Path) -> dict:
    """One provider over one audio file, its answer validated into
    the family's shape. A provider's own failure surfaces in its
    words, as a DiarizationError either way."""
    try:
        return check_turns(provider(audio))
    except DiarizationError:
        raise
    except Exception as exc:  # a provider's own failure, in its words
        raise DiarizationError(str(exc)) from None


# ---- the light diarizer ------------------------------------------------------

def _cluster_turns(rows: list[dict]) -> list[dict]:
    """Speech spans ({start, end, embedding-or-None}) clustered into
    turns: spans whose embeddings read as one voice (agglomerative
    clustering, mean pairwise cosine over CLUSTER_COS) share a
    label; a span too short to embed takes the label of the nearest
    embedded span in time; consecutive spans of one voice separated
    by a breath (≤ MERGE_GAP_SEC of silence) merge into one turn.
    Labels are SPEAKER_00, SPEAKER_01, … in order of first
    appearance — they name clusters, never people."""
    embedded = [r for r in rows if r.get("embedding")]
    clusters: list[list[dict]] = [[r] for r in embedded]
    def mean_cos(a: list[dict], b: list[dict]) -> float:
        pairs = [voice_embed._cosine(x["embedding"], y["embedding"])
                 for x in a for y in b]
        return sum(pairs) / len(pairs)
    while len(clusters) > 1:
        best, pair = CLUSTER_COS, None
        for i, j in itertools.combinations(range(len(clusters)), 2):
            score = mean_cos(clusters[i], clusters[j])
            if score >= best:
                best, pair = score, (i, j)
        if pair is None:
            break
        i, j = pair
        clusters[i] = clusters[i] + clusters[j]
        del clusters[j]
    label_of: dict[int, str] = {}
    ordered = sorted(clusters, key=lambda c: min(r["start"] for r in c))
    for n, cluster in enumerate(ordered):
        for row in cluster:
            label_of[id(row)] = f"SPEAKER_{n:02d}"
    for row in rows:
        if id(row) in label_of:
            row["speaker"] = label_of[id(row)]
        elif embedded:
            nearest = min(embedded, key=lambda r: min(abs(row["start"] - r["end"]),
                                                      abs(r["start"] - r["start"])))
            row["speaker"] = label_of[id(nearest)]
        else:
            row["speaker"] = "SPEAKER_00"
    turns: list[dict] = []
    for row in sorted(rows, key=lambda r: r["start"]):
        turn = {"start": round(row["start"], 3), "end": round(row["end"], 3),
                "speaker": row["speaker"]}
        if (turns and turns[-1]["speaker"] == turn["speaker"]
                and turn["start"] - turns[-1]["end"] <= MERGE_GAP_SEC):
            turns[-1]["end"] = turn["end"]
        else:
            turns.append(turn)
    return turns


def _energy_speech_spans(audio: Path) -> list[dict]:
    """A WAV file's speech spans by frame energy — the fixture
    diarizer's VAD: 30 ms frames over a tenth of the file's peak
    frame energy read as speech; gaps under 0.3 s close; spans
    under 0.25 s drop. Deterministic, and labelled a fixture's
    read wherever it lands."""
    import wave

    import numpy as np

    with wave.open(str(audio), "rb") as w:
        rate, width, channels = w.getframerate(), w.getsampwidth(), w.getnchannels()
        raw = w.readframes(w.getnframes())
    if width != 2 or not raw:
        raise DiarizationError(f"the fixture diarizer reads 16-bit WAV audio; {audio} is not one")
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    frame = max(1, int(rate * 0.03))
    n = len(samples) // frame
    if n == 0:
        return []
    energy = np.abs(samples[:n * frame].reshape(n, frame)).mean(axis=1)
    peak = float(energy.max()) if n else 0.0
    if peak == 0.0:
        return []
    loud = energy > peak * 0.1
    spans, start = [], None
    for i, on in enumerate(loud):
        if on and start is None:
            start = i
        elif not on and start is not None:
            spans.append([start * frame / rate, i * frame / rate])
            start = None
    if start is not None:
        spans.append([start * frame / rate, n * frame / rate])
    merged: list[list[float]] = []
    for span in spans:
        if merged and span[0] - merged[-1][1] < 0.3:
            merged[-1][1] = span[1]
        else:
            merged.append(span)
    return [{"start": round(a, 3), "end": round(b, 3)}
            for a, b in merged if b - a >= 0.25]


def _span_file(audio: Path, span: dict) -> Path:
    """One span of a WAV as its own temp file, for the fixture
    diarizer's spectral read. The caller deletes it."""
    import wave

    with wave.open(str(audio), "rb") as w:
        params = w.getparams()
        w.setpos(int(span["start"] * w.getframerate()))
        frames = w.readframes(int((span["end"] - span["start"]) * w.getframerate()))
    with tempfile.NamedTemporaryFile(prefix="dd-diarize-span-", suffix=".wav",
                                     delete=False) as fh:
        out = Path(fh.name)
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        w.writeframes(frames)
    return out


def light_diarize(game, audio_id: str, *, embedder=None) -> dict:
    """The light diarizer over one ingested audio source: the
    record's own speech spans (its measures' silence map, stage 2)
    embedded through the embedding boundary and clustered into
    turns, written onto the record in the turns block's shape with
    the route and the embedder named. With no embedding provider,
    the block states that problem — the light route has no other
    machinery to fall back on."""
    rec = audio_ingest.load_audio(game, audio_id)
    provider = voice_embed.resolve_embedder(embedder)
    if provider is None:
        rec["turns"] = {"provider": None, "diarizer": None, "turns": [],
                        "problem": NO_EMBEDDER_FOR_LIGHT}
        audio_ingest._save(game, rec)
        return rec
    measures = rec["measures"]
    if measures.get("problem") or not isinstance(measures.get("speech"), list):
        rec["turns"] = {"provider": None, "diarizer": None, "turns": [],
                        "problem": f"the record of {audio_id} carries no speech map "
                                   "to diarize from — re-ingest it so its measures "
                                   "are taken"}
        audio_ingest._save(game, rec)
        return rec
    rows = []
    identity = None
    for span in measures["speech"]:
        vec = None
        if span["end"] - span["start"] >= voice_embed.MIN_EMBED_SPAN_SEC:
            cite = audio_ingest.citation(audio_id, span["start"], span["end"])
            got = voice_embed.embed_span(game, cite, embedder=provider)
            vec, identity = got["embedding"], got["embedder"]
        rows.append({"start": span["start"], "end": span["end"], "embedding": vec})
    turns = _cluster_turns(rows)
    rec["turns"] = {"provider": "light",
                    "diarizer": f"dd-light (speech spans + {identity} + clustering)"
                                if identity else "dd-light (speech spans + clustering)",
                    "turns": turns, "problem": None}
    audio_ingest._save(game, rec)
    return rec


# ---- the record leg: diarization ----------------------------------------------

def diarize_audio(game, audio_id: str, *, diarizer=None) -> dict:
    """Run the diarization step for one ingested audio source and
    return its record. The turns and the diarizer's identity are
    written on the record when a provider ran; with none configured,
    the block states its problem in plain words and names the light
    route as the remedy — never an invented turn."""
    rec = audio_ingest.load_audio(game, audio_id)
    provider = resolve_diarizer(diarizer)
    if provider is None:
        rec["turns"] = {"provider": None, "diarizer": None, "turns": [],
                        "problem": NO_DIARIZER}
        audio_ingest._save(game, rec)
        return rec
    with tempfile.TemporaryDirectory(prefix="dd-diarize-") as tmp:
        audio = analysis_copy(game, audio_id, Path(tmp) / "audio.wav")
        got = run_diarizer(provider, audio)
    sec = rec["audio"]["sec"]
    for turn in got["turns"]:
        if turn["end"] > sec + 0.05:
            raise DiarizationError(
                f"the diarizer answered a turn ending at {turn['end']:g}s, past "
                f"the end of {audio_id} ({sec:g}s) — its answer does not fit "
                "the audio it was given")
    rec["turns"] = {"provider": getattr(provider, "name", "custom"),
                    "diarizer": got["diarizer"], "turns": got["turns"],
                    "problem": None}
    audio_ingest._save(game, rec)
    return rec


# ---- diarization error rate -----------------------------------------------------

def _best_mapping(reference: list[dict], hypothesis: list[dict], step: float):
    """The speaker mapping that credits the hypothesis most: each
    reference speaker paired with the hypothesis label (or None)
    maximising the time they agree on reference speech. Exhaustive
    over permutations for the speaker counts diarization produces;
    greedy beyond eight."""
    ref_speakers = sorted({t["speaker"] for t in reference})
    hyp_speakers = sorted({t["speaker"] for t in hypothesis})
    total_end = max([t["end"] for t in reference + hypothesis] or [0.0])
    grid = [i * step for i in range(int(total_end / step) + 1)]

    def speaker_at(turns, at):
        for t in turns:
            if t["start"] <= at < t["end"]:
                return t["speaker"]
        return None

    overlap: dict[tuple[str, str], float] = {}
    for at in grid:
        r, h = speaker_at(reference, at), speaker_at(hypothesis, at)
        if r is not None and h is not None:
            overlap[(r, h)] = overlap.get((r, h), 0.0) + step
    mapping: dict[str, str | None] = {}
    if len(ref_speakers) <= 8 and len(hyp_speakers) <= 8:
        padded = hyp_speakers + [None] * len(ref_speakers)
        best_score, best_perm = -1.0, None
        for perm in itertools.permutations(padded, len(ref_speakers)):
            score = sum(overlap.get((r, h), 0.0) for r, h in zip(ref_speakers, perm) if h)
            if score > best_score:
                best_score, best_perm = score, perm
        mapping = dict(zip(ref_speakers, best_perm))
    else:
        used: set[str] = set()
        for r in ref_speakers:
            choices = sorted(((overlap.get((r, h), 0.0), h) for h in hyp_speakers
                              if h not in used), reverse=True)
            if choices and choices[0][0] > 0:
                mapping[r] = choices[0][1]
                used.add(choices[0][1])
            else:
                mapping[r] = None
    return mapping, grid, speaker_at


def der(reference: list[dict], hypothesis: list[dict], *, collar: float = 0.25,
        step: float = 0.01) -> dict:
    """The diarization error rate of `hypothesis` against the
    `reference` turns, in the field's shape: (missed speech + false
    alarm + speaker confusion) / reference speech time, each
    component published beside the total. Scored on a time grid,
    excluding a collar around every reference boundary (the field's
    forgiveness for boundary placement — a turn edge inside the
    collar is neither credited nor charged), under the speaker
    mapping that credits the hypothesis most. The denominator is
    the scored reference speech time."""
    if not reference:
        raise ValueError("a diarization error rate needs reference turns — "
                         "an empty ground truth measures nothing")
    mapping, grid, speaker_at = _best_mapping(reference, hypothesis, step)
    boundaries = sorted({t["start"] for t in reference} | {t["end"] for t in reference})
    miss = fa = conf = speech = 0.0
    for at in grid:
        if any(abs(at - b) <= collar for b in boundaries):
            continue
        r, h = speaker_at(reference, at), speaker_at(hypothesis, at)
        if r is not None:
            speech += step
            if h is None:
                miss += step
            elif mapping.get(r) != h:
                conf += step
        elif h is not None:
            fa += step
    if speech == 0.0:
        raise ValueError("the reference turns hold no scored speech outside "
                         "the collar — widen the material or narrow the collar")
    parts = {"miss": round(miss / speech, 4), "false_alarm": round(fa / speech, 4),
             "confusion": round(conf / speech, 4)}
    return {"der": round((miss + fa + conf) / speech, 4), **parts,
            "scored_speech_sec": round(speech, 2), "collar": collar,
            "mapping": {r: mapping[r] for r in sorted(mapping)}}


# ---- layer 2: closed-cast attribution -------------------------------------------

_IDENTITY: str | None = None


def judge_identity() -> str:
    """The attribution read's identity: a source-closure hash of the
    code that produces its claims plus its thresholds, the judgeid
    pattern — a change to the read or its bands moves the identity,
    so a claim is always a fact about the read as it now stands."""
    global _IDENTITY
    if _IDENTITY is None:
        units = {fn.__name__: inspect.getsource(fn)
                 for fn in (attribute_turns, _score_turn)}
        payload = {"kind": "attribution", "units": units,
                   "bands": {"same": voice_embed.BAND_SAME,
                             "drift": voice_embed.BAND_DRIFT,
                             "margin": ATTRIBUTION_MARGIN,
                             "min_speech_sec": voice_embed.MIN_SPEECH_SEC}}
        _IDENTITY = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
    return _IDENTITY


def _score_turn(game, turn_row: dict, profile: dict, provider, span_cache: dict) -> dict:
    """One embedded turn against one confirmed profile: the cosine
    to the profile centroid and to its least-similar enrolment span
    (the enrolment spans re-embedded from the profile's own
    citations — the stored profile keeps no vectors but theirs)."""
    cos = voice_embed._cosine(turn_row["embedding"], profile["centroid"])
    enrol_cos = []
    for cite in profile["built_from"]:
        if cite not in span_cache:
            span_cache[cite] = voice_embed.embed_span(game, cite, embedder=provider)
        enrol_cos.append(voice_embed._cosine(turn_row["embedding"],
                                             span_cache[cite]["embedding"]))
    return {"cos": round(cos, 4),
            "cos_min_profile_span": round(min(enrol_cos), 4) if enrol_cos else round(cos, 4)}


def _split_cast_name(name: str) -> tuple[str, str]:
    if "/" not in str(name):
        raise ValueError(f"the cast member {name!r} names no type — the shape is "
                         "type/subject (for example hero/ikael)")
    type_id, subject_id = str(name).split("/", 1)
    return type_id.strip(), subject_id.strip()


def attribute_turns(game, audio_id: str, cast: list[str], *, embedder=None,
                    by: str = "", backend=None) -> dict:
    """Attribute one ingested audio source's diarized turns against
    a closed cast, and return its record with the claims written on
    it.

    `cast` names the established subjects in the scene, each as
    type/subject. A member grounds claims only with a **confirmed**
    voice profile; a member standing proposed, or holding no
    profile, is named in the result as excluded and grounds none.
    Every turn lands a claim row — attributed (subject, basis,
    confidence), ambiguous (candidates named), unattributed (in
    those words), unmeasured (too little speech, remedy named),
    or failed (the embedder failed on that turn; the error is
    named and the failure is that turn's alone).
    With no embedding provider, the block states its problem and no
    claim is written.

    The cast's profiles are read through the Studio's voice surface
    (`backend`, the run's own where a batch hands it in; built here
    otherwise) — the diarizer reaches into no store itself (issue
    #1794); its refusal words and its exclusion rule stand its own."""
    if backend is None:
        from depthdriver.studio.backend import Backend
        backend = Backend(game)

    if not cast:
        raise ValueError("name the closed cast for this record — at least one "
                         "established subject, as type/subject; attribution "
                         "against nobody is not a read")
    rec = audio_ingest.load_audio(game, audio_id)
    empty = {"provider": None, "embedder": None, "cast": [], "claims": [],
             "problem": None, "judge": {"kind": "attribution", "code": judge_identity()}}
    turns_block = rec["turns"]
    if turns_block.get("provider") is None:
        rec["attribution"] = {**empty, "problem": "speaker turns have not been read "
                                f"for {audio_id} — diarize it first (dd audio diarize), "
                                "then attribute its turns"}
        audio_ingest._save(game, rec)
        return rec
    provider = voice_embed.resolve_embedder(embedder)
    if provider is None:
        rec["attribution"] = {**empty, "problem": voice_embed.NO_PROVIDER}
        audio_ingest._save(game, rec)
        return rec
    members, excluded = [], []
    for name in cast:
        type_id, subject_id = _split_cast_name(name)
        got = backend.voice_of(subject_id)
        if got is None:
            raise ValueError(f"the cast names {name}, but the store holds no "
                             f"subject {subject_id} — the closed cast is made of "
                             "established subjects")
        doc_type, voice = got
        if doc_type != type_id:
            raise ValueError(f"the cast names {name}, but {subject_id} is a "
                             f"{doc_type}, not a {type_id}")
        profile = voice.get("profile")
        label = f"{type_id}/{subject_id}"
        if profile is None:
            excluded.append({"subject": label, "state": "none",
                             "note": "holds no voice profile — it can be diarized "
                                     "but not voice-attributed"})
        elif profile.get("state") != "confirmed":
            excluded.append({"subject": label, "state": profile.get("state"),
                             "note": "its voice profile is proposed, not confirmed — "
                                     "a proposed profile is a measurement, not an "
                                     "enrolment, and grounds no claim (#1064)"})
        else:
            members.append({"subject": label, "profile": profile})
    turns = turns_block["turns"]
    span_cache: dict = {}
    embedded: dict[int, dict] = {}
    identity = None
    for i, turn in enumerate(turns):
        cite = audio_ingest.citation(audio_id, turn["start"], turn["end"])
        speech = voice_embed.speech_seconds(rec, turn["start"], turn["end"])
        if speech < voice_embed.MIN_SPEECH_SEC:
            embedded[i] = {"citation": cite, "speech_sec": speech, "row": None}
            continue
        try:
            row = voice_embed.embed_span(game, cite, embedder=provider)
        except voice_embed.EmbeddingError as exc:
            # One turn's embed failure is that turn's alone: it lands as
            # a failed claim below, named, and the record's other turns
            # still attribute — the batch layer above treats the same
            # error as a per-item failure, never a voided run.
            embedded[i] = {"citation": cite, "speech_sec": speech, "row": None,
                           "error": str(exc)}
            continue
        identity = row["embedder"]
        embedded[i] = {"citation": cite, "speech_sec": speech, "row": row}
    scorable = []
    for member in members:
        profile = member["profile"]
        if identity is not None and profile["embedder"] != identity:
            excluded.append({"subject": member["subject"], "state": "confirmed",
                             "note": f"its profile was built with {profile['embedder']} "
                                     f"but the turns were embedded with {identity} — "
                                     "embeddings from different models live in "
                                     "different spaces and are never compared"})
        else:
            scorable.append(member)
    claims = []
    for i, turn in enumerate(turns):
        info = embedded[i]
        base = {"turn": i, "start": turn["start"], "end": turn["end"],
                "speaker": turn["speaker"], "citation": info["citation"],
                "subject": None, "candidates": [], "confidence": None,
                "band": "unmeasured"}
        if info.get("error") is not None:
            claims.append({**base, "status": "failed",
                           "basis": f"the embedder failed on this turn: "
                                    f"{info['error']} — the turn carries no "
                                    f"attribution, and the failure is this "
                                    f"turn's alone; remedy: embed the turn "
                                    f"again once the embedder answers"})
            continue
        if info["row"] is None:
            claims.append({**base, "status": "unmeasured",
                           "basis": f"the turn holds {info['speech_sec']:g}s of speech — "
                                    f"too little to embed a voice from (the read needs "
                                    f"at least {voice_embed.MIN_SPEECH_SEC:g}s); remedy: "
                                    "the diarizer's turns over longer spans, or a "
                                    "wider citation of the same speech"})
            continue
        if not scorable:
            claims.append({**base, "status": "unattributed", "band": "unmeasured",
                           "basis": "no member of the named cast has a confirmed "
                                    "voice profile this read can score against — "
                                    "nothing in the cast grounds a claim"})
            continue
        scored = []
        for member in scorable:
            got = _score_turn(game, info["row"], member["profile"], provider, span_cache)
            scored.append({"subject": member["subject"], **got,
                           "embedder": member["profile"]["embedder"]})
        scored.sort(key=lambda s: s["cos"], reverse=True)
        best = scored[0]
        runner = scored[1] if len(scored) > 1 else None
        best_words = (f"voice match {best['cos']:.3f} to {best['subject']}'s profile "
                      f"centroid ({best['embedder']}, confirmed), "
                      f"{best['cos_min_profile_span']:.3f} to its least-similar "
                      "enrolment span")
        if best["cos"] >= voice_embed.BAND_SAME and (
                runner is None or best["cos"] - runner["cos"] >= ATTRIBUTION_MARGIN):
            basis = best_words + (f"; runner-up {runner['subject']} at "
                                  f"{runner['cos']:.3f}" if runner else
                                  "; no other cast member scored")
            claims.append({**base, "status": "attributed", "subject": best["subject"],
                           "confidence": best["cos"], "band": "consistent",
                           "basis": basis})
        elif best["cos"] >= voice_embed.BAND_SAME:
            close = [s for s in scored
                     if best["cos"] - s["cos"] < ATTRIBUTION_MARGIN]
            basis = ("; ".join(f"{s['subject']} at {s['cos']:.3f}" for s in close)
                     + f" — within the attribution margin "
                       f"({ATTRIBUTION_MARGIN:g}) of each other, so the read "
                       "cannot separate them")
            claims.append({**base, "status": "ambiguous", "band": "consistent",
                           "candidates": [{"subject": s["subject"], "cos": s["cos"]}
                                          for s in close],
                           "basis": basis})
        else:
            band = "drift" if best["cos"] >= voice_embed.BAND_DRIFT else "off-profile"
            claims.append({**base, "status": "unattributed", "band": band,
                           "basis": f"the best read is {best_words} — under the "
                                    f"consistent band ({voice_embed.BAND_SAME:g}), so "
                                    "the turn stays unattributed"})
    rec["attribution"] = {"provider": getattr(provider, "name", "custom"),
                          "embedder": identity,
                          "cast": [{"subject": m["subject"], "state": "confirmed"}
                                   for m in members] + excluded,
                          "claims": claims, "problem": None,
                          "judge": {"kind": "attribution", "code": judge_identity()}}
    audio_ingest._save(game, rec)
    return rec


# ---- the published measurement ---------------------------------------------------

#: The diarization measurement run's record, kept as data (issue
#: #1586, slice 6): both diarizers scored by `der` above against
#: labelled ground truth — dialogues assembled from the voice
#: calibration's fixture takes (depthdriver.voicecal), so every
#: reference turn's speaker is a fact of the material's making.
#: The fixture set's shape is stated here; the run's numbers are
#: filled in from the laptop run named in the record, and a test
#: pins the record's shape — both legs present, both error rates
#: stated, the attribution outcome beside them.
PUBLISHED_RUN: dict = {
    "run": {
        "date": "2026-12-12",
        "jobs": ["20261212-212743-s6-fix4-matplotlib-for-pyannote-venv-smo-71fh "
                 "(pyannote payload smoke: one turn, one speaker)",
                 "20261212-213034-s6-live-run-retry-2-dialogues-pyannote-v-6m90 "
                 "(the run these numbers are read from)"],
        "embedder": "ecapa-voxceleb+spkrec-ecapa-voxceleb@speechbrain-1.1.2",
        "diarizer": "pyannote-speaker-diarization-3.1@pyannote.audio-3.3.2",
        "material": "assembled dialogues over synthesised speech (Windows "
                    "text-to-speech voices), labelled by construction",
        "note": "The pyannote payload lives in its own venv on the laptop "
                "(pyannote.audio 3.3.2 on the torch 2.5.1 CPU pair, behind "
                "dd-diarize.py); the gated models were pulled with the "
                "house HuggingFace token, which appears in no file or log. "
                "Every error point in both legs is boundary miss — the "
                "diarizers trim turn edges the assembly counts as speech — "
                "with zero speaker confusion and zero false alarm on this "
                "material. The material is clean synthetic speech in quiet "
                "conditions; recorded, noisy, overlapping speech is the "
                "harder case this record does not claim.",
    },
    "dialogues": {
        "dlg-1": ["david", "zira", "david"],
        "dlg-2": ["zira", "mark", "zira", "mark"],
        "dlg-3": ["mark", "david", "zira", "david"],
    },
    "der": {
        "pyannote": {"der": 0.0719, "miss": 0.0719, "false_alarm": 0.0,
                     "confusion": 0.0, "collar_sec": 0.25,
                     "per_dialogue": {"dlg-1": 0.0729, "dlg-2": 0.0689,
                                      "dlg-3": 0.074}},
        "light": {"der": 0.0843, "miss": 0.0843, "false_alarm": 0.0,
                  "confusion": 0.0, "collar_sec": 0.25,
                  "per_dialogue": {"dlg-1": 0.0757, "dlg-2": 0.0775,
                                   "dlg-3": 0.0997}},
    },
    "attribution": {"cast": ["david (confirmed)", "zira (confirmed)",
                             "mark (proposed — grounds no claim)"],
                    "claims": 11, "attributed": 8, "unattributed": 3,
                    "ambiguous": 0, "unmeasured": 0,
                    "note": "every attributed claim names the voice that "
                            "actually spoke it, at confidences 0.857-0.945; "
                            "the three unattributed turns are exactly the "
                            "proposed profile's turns"},
}
