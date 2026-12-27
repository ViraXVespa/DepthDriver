"""The Studio's voice surface: the voice block's reads and acts,
carried on the backend's own store handle (issue #1794).

The media family used to open the store itself to ask these
questions — the audio batch reading which citations stand seated,
the diarizer reading the cast's profiles — and the profile build
lived in the store layer with the embedding step inside it. The
layering routes all of it here instead: the surface carries the
read on its own store, the askers keep their own words and rules,
and the profile build is conducted here — the framework calls the
embedding, the store only records the result, the way the design
has always named it. What stands in the data layer is the block
itself: its seats, its rules, its recording.
"""

from __future__ import annotations

from depthdriver import audio_ingest, voice_embed
from depthdriver.config.host import who
from depthdriver.data import voice as data_voice
from depthdriver.data.refs import is_current
from depthdriver.grammar import parse_citation


class VoiceMixin:
    """The voice surface of the studio backend, held as a mixin so
    backend.py stays the one façade while this surface's methods live
    in their own module, in the standing family form."""

    def voice_of(self, subject_id: str) -> tuple[str, dict] | None:
        """A subject's type and voice block, or None when the store
        holds no such subject. The block is the record as it stands;
        what an asker does with it — the diarizer's profile rule, the
        batch's offer — stays the asker's."""
        if not self.store.exists(subject_id):
            return None
        doc = self.store.load(subject_id)
        return doc["type"], (doc.get("voice") or {})

    def voice_ref_citations(self, subject_id: str) -> tuple[str, set[str]] | None:
        """A subject's type and the citations standing in its voice
        block — every reference the block carries, current and
        superseded alike — or None when the store holds no such
        subject."""
        got = self.voice_of(subject_id)
        if got is None:
            return None
        type_id, voice = got
        return type_id, {data_voice.citation_of(e) for e in voice.get("refs") or []}

    def seat_voice_ref(self, type_id: str, subject_id: str, citation: str, *,
                       family: str | None = None, slot: str | None = None,
                       source_kind: str = "provided",
                       provenance: str | None = None,
                       by: str | None = None) -> dict:
        """Seat one voice reference on a subject, through the Studio:
        the citation is resolved against the audio record it names
        here, and the judged span is handed to the store's seat,
        which records it under its own rules."""
        audio_id, start, end = parse_citation(citation)
        if end is None:
            raise ValueError(f"{citation!r} names a moment, not a stretch — a voice "
                             "reference cites a span (audio-id@MM:SS-MM:SS)")
        span = audio_ingest.span_at(self.store.game, audio_id, start, end)
        return data_voice.seat_voice_ref(self.store, type_id, subject_id, citation,
                                         span, family=family, slot=slot,
                                         source_kind=source_kind,
                                         provenance=provenance, by=by)

    def build_subject_profile(self, type_id: str, subject_id: str, *,
                              embedder=None, by: str | None = None,
                              reason: str | None = None) -> dict:
        """Build the subject's voice profile from its current
        enrolment references and record it, `proposed`.

        Every current enrolment reference's span is embedded through
        the embedding step's provider boundary (the host file's
        [embedder] command, or the provider handed in), and the
        profile is the embedding step's own build — centroid,
        scatter, citations — so the refusals are its too: fewer than
        two enrolment spans, a span with too little speech, and
        enrolment spans embedded by different embedders are each
        refused by name, because embeddings from different models
        live in different spaces and are never compared. The store
        records the built profile; the embedding is conducted here,
        on the framework's side of the line (issue #1794)."""
        doc = self.store.load(subject_id)
        voice = doc.get("voice") or {}
        enrolment = [e for e in voice.get("refs") or []
                     if e.get("family") == data_voice.BASIS_FAMILY and is_current(e)]
        rows = []
        for entry in enrolment:
            try:
                rows.append(voice_embed.embed_span(self.store.game,
                                                   data_voice.citation_of(entry),
                                                   embedder=embedder))
            except voice_embed.EmbeddingError as exc:
                raise ValueError(str(exc)) from None
        built = voice_embed.build_profile(rows, by=(by or "").strip() or who())
        return data_voice.record_subject_profile(self.store, type_id, subject_id,
                                                 built, by=by, reason=reason)
