"""Batch composition over the voice pipeline, and the canon backfill
(issue #1586, voice slice 8; the backfill is #1063's remainder).

The voice family's steps — transcript (`audio_transcribe`), embedding
(`voice_embed.embed_audio`), diarization (`audio_diarize`), attribution
against a closed cast (`audio_diarize.attribute_turns`) — each run over
one ingested audio source at a time. A harvest is hundreds of sources,
and a run that long gets interrupted; and the canon video records
(#1063's 145) were ingested before the audio family existed, so their
soundtracks were never promoted and their transcript leg never ran.
This module is the composition that carries both, in the batch idiom
#1082 set for video ingest — with one deliberate difference: **there is
no state file**. A video batch needs one because single ingest keeps no
per-leg outcome; the voice legs write their outcome onto the record
itself (the segments and the provider's name, or a plain-words problem),
so completion is read off the records, and the store stays the one
truth. A leg whose outcome already stands on its record is not run
again; a leg whose block still states a problem is retried, because a
problem is a deferral, not a landing.

Every leg of every item lands a **disposition** in the run's report:

- `done` — the leg ran in this run and its content landed.
- `standing` — the leg's outcome already stood on the record; it was
  not run again.
- `unmeasured` — the leg ran and its outcome is a plain-words statement
  on the record: no provider configured, or nothing measurable in the
  source. The statement — the remedy — is the disposition's detail.
  Never an invented result.
- `skipped` — the leg does not apply to this item (no audio track to
  promote, no closed cast named, no subject named, no embedding to
  offer spans from), with the reason.
- `failed` — the leg raised, and the disposition names the problem in
  the words the leg refused with. One item's failure never stops the
  batch.

The legs, in run order: `transcribe`, `embed`, `diarize`, `attribute`,
`offer`. Attribution runs only where a closed cast is named for the
run — attribution against nobody is not a read — and only over turns
that stand. The offer leg is the composition with the subject voice
block (slice 4): where an embedded source names a subject, its speech
spans long enough to embed a voice from are offered to that subject's
voice block as loose references, filed `external` with the batch named
as their provenance. An offer is a filing, not an enrolment: the
references stand unconfirmed, they ground no profile and no claim, and
a span a person has already seated — in any seat — is left exactly
where it stands.

The **backfill** (`run_backfill`) drives the same legs over the game's
ingested video records, #1063's set: a `promote` leg first (the video's
soundtrack becomes an audio source of its own, linked by the
promotion's provenance; a video with no audio track is skipped in those
words), then the video record's own `transcript` leg — the deferral
line every canon record carries is replaced by a transcript or by the
stated reason, #1063's acceptance — and then the voice legs over the
promoted source. The report is the per-item disposition table across
all of it.
"""
from __future__ import annotations

import json

from depthdriver import audio_ingest, video_ingest
from depthdriver.audio_diarize import DiarizationError, attribute_turns, diarize_audio, light_diarize
from depthdriver.audio_transcribe import transcribe_audio
from depthdriver.clip import ClipError
from depthdriver.video_transcribe import TranscriptionError, transcribe_video
from depthdriver.voice_embed import EmbeddingError, embed_audio

LEGS = ("transcribe", "embed", "diarize", "attribute", "offer")

_LEG_ERRORS = (ValueError, ClipError, OSError,
               TranscriptionError, EmbeddingError, DiarizationError)

_STATUSES = ("done", "standing", "unmeasured", "skipped", "failed")


class _Run:
    """One run's shared means: the providers handed in (None resolves
    each leg's own host configuration), the cast, the language, the
    writer's name."""

    def __init__(self, *, transcriber=None, embedder=None, diarizer=None,
                 cast=None, light: bool = False, language: str = "", by: str = ""):
        self.transcriber = transcriber
        self.embedder = embedder
        self.diarizer = diarizer
        self.cast = list(cast or [])
        self.light = light
        self.language = language
        self.by = by
        self._backend = None

    def backend(self, game):
        """The run's Studio backend, built on first use and held for
        the run: the surface the voice legs read and seat through —
        the batch reaches into no store itself (issue #1794)."""
        if self._backend is None:
            from depthdriver.studio.backend import Backend
            self._backend = Backend(game)
        return self._backend


def _check_legs(legs) -> tuple[str, ...]:
    legs = tuple(legs) if legs else LEGS
    unknown = [leg for leg in legs if leg not in LEGS]
    if unknown:
        raise ValueError(f"no voice batch leg named {', '.join(unknown)} — "
                         f"the legs are: {', '.join(LEGS)}")
    return tuple(dict.fromkeys(legs))


def _counts(items: list[dict]) -> dict:
    """The run tallied: per leg, how many items landed each disposition."""
    counts: dict[str, dict[str, int]] = {}
    for item in items:
        for leg, disp in item["legs"].items():
            counts.setdefault(leg, {s: 0 for s in _STATUSES})
            counts[leg][disp["status"]] += 1
    return counts


# ---- the legs over one audio source ---------------------------------------------

def _leg_transcribe(game, audio_id: str, run: _Run) -> tuple[str, str]:
    rec = audio_ingest.load_audio(game, audio_id)
    if rec["transcript"].get("provider") is not None:
        return "standing", f"a transcript already stands via {rec['transcript']['provider']}"
    rec = transcribe_audio(game, audio_id, transcriber=run.transcriber,
                           language=run.language)
    tr = rec["transcript"]
    if tr.get("provider") is not None:
        return "done", f"{len(tr['segments'])} segment(s) via {tr['provider']}"
    return "unmeasured", tr.get("problem") or "the transcript step stated no outcome"


def _leg_embed(game, audio_id: str, run: _Run) -> tuple[str, str]:
    rec = audio_ingest.load_audio(game, audio_id)
    if rec["voice"].get("provider") is not None:
        return "standing", f"an embedding already stands via {rec['voice']['provider']}"
    rec = embed_audio(game, audio_id, embedder=run.embedder)
    v = rec["voice"]
    if v.get("embedding") is not None:
        return "done", f"embedded via {v['provider']} ({v['embedder']})"
    if v.get("provider") is not None:
        return "skipped", v.get("problem") or "the embedding step found nothing to embed"
    return "unmeasured", v.get("problem") or "the embedding step stated no outcome"


def _leg_diarize(game, audio_id: str, run: _Run) -> tuple[str, str]:
    rec = audio_ingest.load_audio(game, audio_id)
    if rec["turns"].get("provider") is not None:
        return "standing", f"speaker turns already stand via {rec['turns']['provider']}"
    if run.light:
        rec = light_diarize(game, audio_id, embedder=run.embedder)
    else:
        rec = diarize_audio(game, audio_id, diarizer=run.diarizer)
    t = rec["turns"]
    if t.get("provider") is not None:
        return "done", f"{len(t['turns'])} turn(s) via {t['provider']} ({t['diarizer']})"
    return "unmeasured", t.get("problem") or "the diarization step stated no outcome"


def _leg_attribute(game, audio_id: str, run: _Run) -> tuple[str, str]:
    if not run.cast:
        return "skipped", "no closed cast is named for this run — attribution is " \
                          "against a named cast only"
    rec = audio_ingest.load_audio(game, audio_id)
    if rec["attribution"].get("provider") is not None:
        return "standing", f"attribution already stands via {rec['attribution']['provider']}"
    if rec["turns"].get("provider") is None:
        return "skipped", "speaker turns have not been read for this source — " \
                          "the diarize leg's outcome governs"
    rec = attribute_turns(game, audio_id, run.cast, embedder=run.embedder,
                          by=run.by, backend=run.backend(game))
    a = rec["attribution"]
    if a.get("provider") is not None:
        landed: dict[str, int] = {}
        for claim in a["claims"]:
            landed[claim["status"]] = landed.get(claim["status"], 0) + 1
        words = ", ".join(f"{n} {status}" for status, n in sorted(landed.items()))
        return "done", f"{len(a['claims'])} claim(s) via {a['provider']}" \
                       + (f" ({words})" if words else "")
    return "unmeasured", a.get("problem") or "the attribution step stated no outcome"


def _leg_offer(game, audio_id: str, run: _Run) -> tuple[str, str]:
    from depthdriver.voice_embed import MIN_EMBED_SPAN_SEC

    rec = audio_ingest.load_audio(game, audio_id)
    subject_id = rec.get("subject")
    if not subject_id:
        return "skipped", "the record names no subject — there is no voice " \
                          "block to offer spans to"
    if rec["voice"].get("embedding") is None:
        return "skipped", "no embedding stands for this source — the embed " \
                          "leg's outcome governs what can be offered"
    spans = [s for s in (rec["measures"].get("speech") or [])
             if s["end"] - s["start"] >= MIN_EMBED_SPAN_SEC]
    if not spans:
        return "skipped", "the record holds no stretch of speech long enough " \
                          "to offer as a voice reference"
    backend = run.backend(game)
    got = backend.voice_ref_citations(subject_id)
    if got is None:
        return "skipped", f"the record names subject {subject_id}, which the " \
                          "store does not hold"
    type_id, seated = got
    seated = set(seated)
    offered = 0
    for span in spans:
        cite = audio_ingest.citation(audio_id, span["start"], span["end"])
        if cite in seated:
            continue
        backend.seat_voice_ref(type_id, subject_id, cite,
                               source_kind="external",
                               provenance="the voice batch (audio_batch)",
                               by=run.by or None)
        seated.add(cite)
        offered += 1
    if offered:
        return "done", f"offered {offered} span(s) to {type_id}/{subject_id}'s " \
                       "voice block — filed loose and unconfirmed; enrolment " \
                       "stays a person's act"
    return "standing", f"every offerable span already stands in " \
                       f"{type_id}/{subject_id}'s voice block"


_LEG_RUNNERS = {"transcribe": _leg_transcribe, "embed": _leg_embed,
                "diarize": _leg_diarize, "attribute": _leg_attribute,
                "offer": _leg_offer}


def _run_audio_item(game, audio_id: str, legs: tuple[str, ...], run: _Run) -> dict:
    """One source's legs, each isolated: a leg that raises names its
    problem as that leg's failure and the item's other legs still run —
    except a record that will not load at all, which fails every leg
    with the same words, the damage being the item's whole story."""
    row: dict = {"id": audio_id, "legs": {}}
    try:
        audio_ingest.load_audio(game, audio_id)
    except ValueError as exc:
        for leg in legs:
            row["legs"][leg] = {"status": "failed", "detail": str(exc)}
        return row
    for leg in legs:
        try:
            status, detail = _LEG_RUNNERS[leg](game, audio_id, run)
        except _LEG_ERRORS as exc:
            status, detail = "failed", str(exc)
        row["legs"][leg] = {"status": status, "detail": detail}
    return row


# ---- the batch over audio sources -------------------------------------------------

def run_audio_batch(game, audio_ids=None, *, legs=LEGS, cast=None, light: bool = False,
                    transcriber=None, embedder=None, diarizer=None,
                    language: str = "", by: str = "") -> dict:
    """Run the voice pipeline's legs over a set of ingested audio
    sources (every source in the store, or the ids named) and return
    the run's report: one row per source, a disposition per leg, and
    the tallies. A leg already standing on a record is not run again —
    resume is the records' own state, read back, never a side ledger."""
    legs = _check_legs(legs)
    run = _Run(transcriber=transcriber, embedder=embedder, diarizer=diarizer,
               cast=cast, light=light, language=language, by=by)
    if audio_ids is None:
        audio_ids = [r["id"] for r in audio_ingest.list_audios(game)]
    items = [_run_audio_item(game, audio_id, legs, run) for audio_id in audio_ids]
    return {"items": items, "counts": _counts(items), "legs": list(legs)}


# ---- the canon backfill over video records ------------------------------------------

def _linked_audio(game, video_id: str) -> str | None:
    """The audio source a video's soundtrack was already promoted to —
    the link is the promotion's own provenance (`from` naming the
    video), read off the audio records, never a side index."""
    root = audio_ingest.audio_root(game)
    if not root.is_dir():
        return None
    for folder in sorted(root.iterdir()):
        rec_file = folder / "record.json"
        if not rec_file.is_file():
            continue
        try:
            rec = json.loads(rec_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if (rec.get("provenance") or {}).get("from") == video_id:
            return rec.get("id") or folder.name
    return None


def _run_backfill_item(game, video_id: str, legs: tuple[str, ...], run: _Run) -> dict:
    row: dict = {"video": video_id, "audio": None, "legs": {}}
    try:
        vrec = video_ingest.load_video(game, video_id)
    except ValueError as exc:
        for leg in ("promote", "video-transcript", *legs):
            row["legs"][leg] = {"status": "failed", "detail": str(exc)}
        return row
    if not vrec["video"].get("audio"):
        row["legs"]["promote"] = {"status": "skipped",
                                  "detail": "the video has no audio track to promote"}
        row["legs"]["video-transcript"] = {"status": "skipped",
                                           "detail": "the video has no audio track "
                                                     "to transcribe"}
        for leg in legs:
            row["legs"][leg] = {"status": "skipped",
                                "detail": "no audio source stands for this video"}
        return row
    # promote: the soundtrack becomes an audio source of its own.
    audio_id = _linked_audio(game, video_id)
    if audio_id is not None:
        row["audio"] = audio_id
        row["legs"]["promote"] = {"status": "standing",
                                  "detail": f"the soundtrack already stands as "
                                            f"audio source {audio_id}"}
    else:
        try:
            rec = audio_ingest.ingest_audio(game, from_video=video_id, by=run.by)
            audio_id = rec["id"]
            row["audio"] = audio_id
            row["legs"]["promote"] = {"status": "done",
                                      "detail": f"promoted to audio source {audio_id}"}
        except _LEG_ERRORS as exc:
            row["legs"]["promote"] = {"status": "failed", "detail": str(exc)}
            for leg in legs:
                row["legs"][leg] = {"status": "skipped",
                                    "detail": "the promotion failed — no audio "
                                              "source stands for this video"}
            # The video's own transcript leg is independent of the
            # promotion: it still runs, below.
            audio_id = None
    # the video record's own transcript leg (#1063).
    if vrec["transcript"].get("provider") is not None:
        row["legs"]["video-transcript"] = {
            "status": "standing",
            "detail": f"a transcript already stands via {vrec['transcript']['provider']}"}
    else:
        try:
            vrec = transcribe_video(game, video_id, transcriber=run.transcriber,
                                    language=run.language)
            tr = vrec["transcript"]
            if tr.get("provider") is not None:
                row["legs"]["video-transcript"] = {
                    "status": "done",
                    "detail": f"{len(tr['segments'])} segment(s) via {tr['provider']}"}
            else:
                row["legs"]["video-transcript"] = {
                    "status": "unmeasured",
                    "detail": tr.get("problem") or "the transcript step stated no outcome"}
        except _LEG_ERRORS as exc:
            row["legs"]["video-transcript"] = {"status": "failed", "detail": str(exc)}
    # the voice legs over the promoted source.
    if audio_id is not None:
        item = _run_audio_item(game, audio_id, legs, run)
        row["legs"].update(item["legs"])
    return row


def run_backfill(game, video_ids=None, *, legs=LEGS, cast=None, light: bool = False,
                 transcriber=None, embedder=None, diarizer=None,
                 language: str = "", by: str = "") -> dict:
    """Run the backfill over the game's ingested video records (every
    record, or the ids named) and return the disposition table: per
    video, the promote and video-transcript legs and the voice legs
    over its promoted audio source, with the tallies. This is #1063's
    backfill: every record comes out carrying content or a plain-words
    statement per leg — no silent skips — and a re-run resumes from
    what the records themselves say has landed."""
    legs = _check_legs(legs)
    run = _Run(transcriber=transcriber, embedder=embedder, diarizer=diarizer,
               cast=cast, light=light, language=language, by=by)
    if video_ids is None:
        video_ids = [r["id"] for r in video_ingest.list_videos(game)]
    items = [_run_backfill_item(game, video_id, legs, run) for video_id in video_ids]
    return {"items": items, "counts": _counts(items),
            "legs": ["promote", "video-transcript", *legs]}
