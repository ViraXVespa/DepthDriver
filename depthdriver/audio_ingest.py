"""Ingesting audio as citable source material (issue #1586, voice slice 1).

A sibling of video ingest (`depthdriver.video_ingest`, issue #1012), in
the same shape and the same place: an audio file goes in once and lands
in the game's content folder at `sources/audio/<id>/`, beside the video
sources, holding:

- `record.json` — the one record of the ingest (schema `dd.audio/1`,
  checked against `schemas/audio.schema.json` when written and when
  read): the source's provenance (the file it came from, and the URL /
  post id / date it was published as, when given), the audio's own
  facts, and its measures — ffmpeg's loudness and silence reads, taken
  at ingest by `depthdriver.audio_measures`.
- `audio<ext>` — the source audio itself, copied in (a file already
  inside its folder is left where it is). A video file may be ingested
  instead: its audio leg is what is stored. An already-ingested video's
  soundtrack can be promoted with `from_video`, reusing the transcript
  step's extraction (`video_transcribe.extract_audio`) rather than
  forking it; the promotion is named in the record's provenance.

Citations reuse the video family's one grammar: `audio-id@MM:SS` names
a moment, and a span citation `audio-id@MM:SS-MM:SS` names a stretch —
the shape transcript segments, speaker turns and takes are cited by.

The record also carries the family's later legs in the video record's
posture — transcript (its step is `depthdriver.audio_transcribe`),
speaker turns, voice embedding — each stated as not run yet until its
step has run, never as an empty result. The studio, the CLI
(`dd audio`) and the MCP server all work through this module.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path

from depthdriver import audio_measures
from depthdriver.clip import ClipError
from depthdriver.config.schema import validate as _validate_schema
from depthdriver.core.store import now, slug
from depthdriver.video_ingest import _game_or_none, format_time, parse_time

SCHEMA = "dd.audio/1"

KINDS = ("take", "reference", "dialog-line", "field", "other")

_CITE = re.compile(r"^(?P<id>[a-z0-9][a-z0-9_-]*)@(?P<at>.+)$")


# ---- where audio lives ---------------------------------------------------------

def audio_root(game) -> Path:
    """The folder holding every ingested audio source of the game."""
    return game.content / "sources" / "audio"


def audio_dir(game, audio_id: str) -> Path:
    return audio_root(game) / audio_id


def record_path(game, audio_id: str) -> Path:
    return audio_dir(game, audio_id) / "record.json"


# ---- citations ---------------------------------------------------------

def citation(audio_id: str, start: float, end: float | None = None) -> str:
    """The citable name of a moment (`the-id@01:23.5`) or a span of one
    audio source (`the-id@01:23.5-01:40`)."""
    if end is None:
        return f"{audio_id}@{format_time(start)}"
    return f"{audio_id}@{format_time(start)}-{format_time(end)}"


def parse_citation(text: str) -> tuple[str, float, float | None]:
    """(audio id, start, end-or-None) from `the-id@MM:SS` or a span
    citation `the-id@MM:SS-MM:SS`."""
    m = _CITE.match(str(text).strip())
    if not m:
        raise ValueError(f"{text!r} is not an audio citation — the shape is "
                         "audio-id@MM:SS, or audio-id@MM:SS-MM:SS for a span")
    at = m.group("at")
    if "-" in at:
        start_s, end_s = at.split("-", 1)
        start, end = parse_time(start_s), parse_time(end_s)
        if end < start:
            raise ValueError(f"{text!r} names a span that ends before it starts")
        return m.group("id"), start, end
    return m.group("id"), parse_time(at), None


def span_at(game, audio_id: str, at, end=None) -> dict:
    """The cited stretch of one ingested audio source, resolved against
    its record: the span's times, its citation written back at the
    record's own precision, the stored file's path, and the measures the
    record holds inside the span (the speech and silence spans that
    overlap it). A span running past the audio's end is refused in plain
    words, never silently clipped."""
    rec = load_audio(game, audio_id)
    start = parse_time(at)
    stop = parse_time(end) if end is not None else start
    if stop < start:
        raise ValueError("the span ends before it starts")
    sec = rec["audio"]["sec"]
    if start > sec or stop > sec:
        raise ValueError(f"the cited span {format_time(start)}-{format_time(stop)} runs "
                         f"past the end of {audio_id} ({format_time(sec)})")
    measures = rec["measures"]

    def inside(rows):
        return [r for r in rows if r["end"] > start and r["start"] < stop] \
            if isinstance(rows, list) else []

    return {"id": audio_id, "start": round(start, 3), "end": round(stop, 3),
            "citation": citation(audio_id, start, stop if end is not None else None),
            "path": str(audio_dir(game, audio_id) / rec["audio"]["stored"]),
            "speech": inside(measures.get("speech")),
            "silence": inside(measures.get("silence"))}


# ---- the record's schema ---------------------------------------------------------

def validate_record(record: dict) -> list[str]:
    """Problems with an audio record against schemas/audio.schema.json —
    the one check the writer (_save) and the readers (load) share."""
    return _validate_schema(record, "audio", "audio record")


# ---- the ingest ---------------------------------------------------------------

def _has_video_stream(path: Path) -> bool:
    """Whether a file carries a video stream (an unreadable file: False —
    the facts read that follows refuses it in plain words)."""
    from depthdriver.clip import probe as _probe
    try:
        d = _probe(path)
    except ClipError:
        return False
    return any(s.get("codec_type") == "video" for s in d.get("streams", []))


def ingest_audio(game, file=None, *, name: str | None = None, audio_id: str | None = None,
                 url: str = "", post_id: str = "", date: str = "",
                 subject: str | None = None, kind: str = "other",
                 from_video: str | None = None, by: str = "") -> dict:
    """Ingest one audio source into the game's store and return its record.

    The source is either `file` — an audio file, or a video file whose
    audio leg is stored — or `from_video`, the id of an already-ingested
    video whose soundtrack is promoted to an audio source of its own.
    The record carries the provenance it was given, the audio's facts,
    and the measures taken at ingest. A failed ingest leaves nothing
    behind: the folder is removed again, the way a failed video ingest
    leaves no record.
    """
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)} — got {kind!r}")
    if (file is None) == (from_video is None):
        raise ValueError("give one source: a file to ingest, or --from-video "
                         "naming an ingested video to promote")
    prov_from = ""
    with tempfile.TemporaryDirectory(prefix="dd-audio-ingest-") as tmp:
        if from_video is not None:
            from depthdriver.video_transcribe import extract_audio
            src = extract_audio(game, from_video, Path(tmp) / "audio.wav")
            src_name = f"{from_video} (ingested video)"
            prov_from = from_video
            default_name = from_video
        else:
            src = Path(file)
            if not src.is_file():
                raise ValueError(f"no file {src}")
            src_name = src.name
            default_name = src.stem
            if _has_video_stream(src):
                # A video file's audio leg is the source: extract it with
                # the transcript step's own recipe (16 kHz mono WAV) and
                # store that, never the whole video under an audio name.
                leg = Path(tmp) / "audio.wav"
                from depthdriver.clip import run as _ffmpeg_run
                try:
                    _ffmpeg_run(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(leg)])
                except ClipError as exc:
                    raise ValueError(str(exc)) from None
                src = leg
        facts = audio_measures.audio_facts(src)  # refuses named, before anything is stored
        aid = audio_id or slug(name or default_name)
        folder = audio_dir(game, aid)
        if record_path(game, aid).is_file():
            raise ValueError(f"an audio source named {aid} is already ingested — "
                             f"remove it first (dd audio remove {aid}) or pick another id")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            stored = folder / f"audio{src.suffix.lower()}"
            if src.resolve() != stored.resolve():
                shutil.copyfile(src, stored)
            measures = audio_measures.measure_audio(stored, sec=facts["sec"])
            record = {
                "schema": SCHEMA,
                "id": aid,
                "name": name or default_name,
                "provenance": {"file": src_name, "url": url, "post_id": post_id,
                               "date": date, "from": prov_from,
                               "ingested_at": now(), "ingested_by": by or ""},
                "audio": {"stored": stored.name, "sec": facts["sec"],
                          "rate": facts["rate"], "channels": facts["channels"],
                          "codec": facts["codec"]},
                "subject": subject,
                "kind": kind,
                "measures": measures,
                "transcript": {"provider": None, "segments": [],
                               "problem": "transcription has not been run for this audio yet"},
                "turns": {"provider": None, "diarizer": None, "turns": [],
                          "problem": "speaker turns have not been read for this audio yet"},
                "voice": {"provider": None, "embedder": None, "embedding": None,
                          "problem": "no voice embedding has been taken for this audio yet"},
                "attribution": {"provider": None, "embedder": None, "cast": [],
                                "claims": [],
                                "problem": "the turns of this audio have not been "
                                           "attributed to a cast yet"},
            }
            _save(game, record)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
    return record


def _save(game, record: dict) -> None:
    problems = validate_record(record)
    if problems:
        raise ValueError("audio record: " + "; ".join(problems[:3]))
    path = record_path(game, record["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_audio(game, audio_id: str) -> dict:
    """One ingested audio source's whole record. Plain-words refusal when
    absent, and when the record on disk no longer fits its schema."""
    path = record_path(game, audio_id)
    if not path.is_file():
        known = ", ".join(r["id"] for r in list_audios(game) if "problem" not in r) or "none yet"
        raise ValueError(f"no ingested audio named {audio_id} (ingested: {known})")
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"the audio record {audio_id} is damaged: {exc}") from None
    problems = validate_record(rec)
    if problems:
        raise ValueError(f"the audio record {audio_id} is damaged: " + "; ".join(problems[:3]))
    return rec


def list_audios(game) -> list[dict]:
    """Every ingested audio source of the game, as summary rows. A torn
    or damaged record lists with its problem named and does not break
    the list — the row carries `problem` and no measures."""
    root = audio_root(game)
    rows = []
    if root.is_dir():
        for folder in sorted(root.iterdir()):
            rec_file = folder / "record.json"
            if not rec_file.is_file():
                continue
            try:
                rec = json.loads(rec_file.read_text(encoding="utf-8"))
                problems = validate_record(rec)
                if problems:
                    raise ValueError("; ".join(problems[:3]))
            except (json.JSONDecodeError, ValueError) as exc:
                rows.append({"id": folder.name, "name": folder.name, "sec": 0.0,
                             "subject": None, "kind": "other", "problem": str(exc)})
                continue
            rows.append({"id": rec["id"], "name": rec["name"],
                         "sec": rec["audio"]["sec"], "subject": rec["subject"],
                         "kind": rec["kind"],
                         "integrated_lufs": rec["measures"].get("integrated_lufs"),
                         "has_transcript": rec["transcript"].get("provider") is not None})
    return rows


def remove_audio(game, audio_id: str) -> dict:
    """Take one ingested audio source (record and stored file) out of the store."""
    load_audio(game, audio_id)  # refuses in plain words when absent
    shutil.rmtree(audio_dir(game, audio_id))
    return {"removed": audio_id}


# ---- CLI: dd audio --------------------------------------------------------------
# _game_or_none is video_ingest's, imported above: the two CLI surfaces
# resolve the named game the one way.

def _cmd_ingest(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.clip import NeedsFFmpeg
    try:
        rec = ingest_audio(game, args.file, name=args.name, audio_id=args.id,
                           url=args.url or "", post_id=args.post_id or "",
                           date=args.date or "", subject=args.subject,
                           kind=args.kind, from_video=args.from_video,
                           by=args.by or "")
    except NeedsFFmpeg as exc:
        print(str(exc))
        return 3
    except (ValueError, ClipError) as exc:
        print(str(exc))
        return 1
    m = rec["measures"]
    print(f"ingested {rec['id']} — {rec['audio']['sec']:g}s, "
          f"{rec['audio']['rate']} Hz, {rec['audio']['channels']} channel(s), "
          f"{rec['audio']['codec']}")
    print(f"  measures: {m['integrated_lufs']:g} LUFS integrated, "
          f"true peak {m['true_peak_dbtp']:g} dBTP, "
          f"{len(m['silence'])} silence span(s), {len(m['speech'])} speech span(s)")
    print("transcription, speaker turns and voice embedding are separate steps "
          "over this record; none has run yet")
    return 0


def _cmd_list(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    rows = list_audios(game)
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    if not rows:
        print("no audio ingested yet")
        return 0
    for row in rows:
        if "problem" in row:
            print(f"{row['id']} — problem: {row['problem']}")
        else:
            print(f"{row['id']} — {row['name']}: {row['sec']:g}s, {row['kind']}"
                  f"{', subject ' + row['subject'] if row['subject'] else ''}"
                  f", {row['integrated_lufs']:g} LUFS"
                  f"{', transcript' if row['has_transcript'] else ''}")
    return 0


def _cmd_show(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    try:
        rec = load_audio(game, args.id)
    except ValueError as exc:
        print(str(exc))
        return 1
    if args.json:
        print(json.dumps(rec, indent=1))
        return 0
    prov = rec["provenance"]
    print(f"{rec['id']} — {rec['name']}")
    print(f"  source: {prov['file']}"
          + (f", {prov['url']}" if prov["url"] else "")
          + (f", post {prov['post_id']}" if prov["post_id"] else "")
          + (f", {prov['date']}" if prov["date"] else "")
          + (f", promoted from video {prov['from']}" if prov["from"] else ""))
    print(f"  audio: {rec['audio']['sec']:g}s, {rec['audio']['rate']} Hz, "
          f"{rec['audio']['channels']} channel(s), {rec['audio']['codec']}"
          f", kind {rec['kind']}"
          + (f", subject {rec['subject']}" if rec["subject"] else ""))
    m = rec["measures"]
    if m.get("problem"):
        print(f"  measures: {m['problem']}")
    else:
        print(f"  measures: {m['integrated_lufs']:g} LUFS integrated, "
              f"true peak {m['true_peak_dbtp']:g} dBTP, LRA {m['lra_lu']:g} LU")
        for row in m["speech"]:
            print(f"    speech {citation(rec['id'], row['start'], row['end'])}")
        for row in m["silence"]:
            print(f"    silence {citation(rec['id'], row['start'], row['end'])}")
    tr = rec["transcript"]
    print(f"  transcript: {len(tr['segments'])} segment(s) via {tr['provider']}"
          if tr["provider"] else f"  transcript: {tr['problem']}")
    for seg in tr["segments"]:
        print(f"    {citation(rec['id'], seg['start'], seg['end'])} {seg['text']}")
    v = rec["voice"]
    if v["provider"]:
        print(f"  voice: embedded via {v['provider']}"
              + (f" ({v['embedder']}, {len(v['embedding'])}-dim)"
                 if v.get("embedder") and v["embedding"] else ""))
    else:
        print(f"  voice: {v['problem']}")
    t = rec["turns"]
    if t["provider"]:
        print(f"  turns: {len(t['turns'])} turn(s) via {t['provider']}"
              + (f" ({t['diarizer']})" if t.get("diarizer") else ""))
        for turn in t["turns"]:
            print(f"    {citation(rec['id'], turn['start'], turn['end'])} {turn['speaker']}")
    else:
        print(f"  turns: {t['problem']}")
    a = rec.get("attribution") or {"claims": [], "problem": "the turns of this audio "
                                       "have not been attributed to a cast yet"}
    if a["claims"] or a.get("provider"):
        print(f"  attribution: {len(a['claims'])} claim(s) via {a['provider']}"
              + (f" ({a['embedder']})" if a.get("embedder") else ""))
        for claim in a["claims"]:
            who = claim["subject"] or (" / ".join(c["subject"] for c in claim["candidates"])
                                       if claim["candidates"] else "—")
            print(f"    {claim['citation']} {claim['speaker']}: {claim['status']} {who}"
                  f" — {claim['basis']}")
    else:
        print(f"  attribution: {a['problem']}")
    return 0


def _cmd_span(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    try:
        audio_id, start, end = (parse_citation(args.citation) if "@" in args.citation
                                else (args.citation, None, None))
        if start is None:
            raise ValueError("give a citation (audio-id@MM:SS or audio-id@MM:SS-MM:SS)")
        row = span_at(game, audio_id, start, end)
    except ValueError as exc:
        print(str(exc))
        return 1
    if args.json:
        print(json.dumps(row, indent=1))
    else:
        print(f"{row['citation']} — {row['path']}")
    return 0


def _cmd_transcribe(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.audio_transcribe import transcribe_audio, transcript_rows
    from depthdriver.video_transcribe import CommandTranscriber, TranscriptionError
    provider = CommandTranscriber(args.command) if args.command else None
    try:
        rec = transcribe_audio(game, args.id, transcriber=provider,
                               language=args.language or "")
    except (ValueError, TranscriptionError) as exc:
        print(str(exc))
        return 1
    tr = rec["transcript"]
    if tr["provider"] is None:
        print(f"{rec['id']}: {tr['problem']}")
        return 0
    print(f"{rec['id']}: {len(tr['segments'])} segment(s) via {tr['provider']}")
    for row in transcript_rows(rec):
        print(f"  {row['citation']} {row['text']}")
    return 0


def _cmd_embed(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.voice_embed import CommandEmbedder, EmbeddingError, embed_audio
    provider = CommandEmbedder(args.command) if args.command else None
    try:
        rec = embed_audio(game, args.id, embedder=provider)
    except (ValueError, EmbeddingError) as exc:
        print(str(exc))
        return 1
    v = rec["voice"]
    if v["provider"] is None:
        print(f"{rec['id']}: {v['problem']}")
        return 0
    print(f"{rec['id']}: embedded via {v['provider']} "
          f"({v['embedder']}, {len(v['embedding'])}-dim)")
    return 0


def _cmd_voicecheck(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.voice_embed import CommandEmbedder, EmbeddingError, voicecheck
    provider = CommandEmbedder(args.command) if args.command else None
    try:
        result = voicecheck(game, args.take, enrol=args.enrol or [], embedder=provider,
                            by=args.by or "")
    except (ValueError, EmbeddingError) as exc:
        print(str(exc))
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0 if result["ok"] else 1
    print(result["message"])
    if not result["unmeasured"]:
        print(f"  cos {result['cos']:g} to the centroid, "
              f"{result['cos_min_profile_span']:g} to the least-similar enrolment span "
              f"({result['least_span']}); band: {result['band']}; "
              f"judge voicecheck {result['judge']['code']}")
    return 0 if result["ok"] else 1


def _cmd_diarize(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.audio_diarize import (CommandDiarizer, DiarizationError,
                                           diarize_audio, light_diarize)
    from depthdriver.voice_embed import CommandEmbedder, EmbeddingError
    try:
        if args.light:
            embedder = CommandEmbedder(args.embed_command) if args.embed_command else None
            rec = light_diarize(game, args.id, embedder=embedder)
        else:
            provider = CommandDiarizer(args.command) if args.command else None
            rec = diarize_audio(game, args.id, diarizer=provider)
    except (ValueError, DiarizationError, EmbeddingError) as exc:
        print(str(exc))
        return 1
    t = rec["turns"]
    if t["provider"] is None:
        print(f"{rec['id']}: {t['problem']}")
        return 0
    print(f"{rec['id']}: {len(t['turns'])} turn(s) via {t['provider']} ({t['diarizer']})")
    for turn in t["turns"]:
        print(f"  {citation(rec['id'], turn['start'], turn['end'])} {turn['speaker']}")
    return 0


def _cmd_attribute(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.audio_diarize import attribute_turns
    from depthdriver.voice_embed import CommandEmbedder, EmbeddingError
    provider = CommandEmbedder(args.command) if args.command else None
    try:
        rec = attribute_turns(game, args.id, args.cast or [], embedder=provider,
                              by=args.by or "")
    except (ValueError, EmbeddingError) as exc:
        print(str(exc))
        return 1
    a = rec["attribution"]
    if args.json:
        print(json.dumps(a, indent=1))
        return 0
    if a["provider"] is None:
        print(f"{rec['id']}: {a['problem']}")
        return 0
    print(f"{rec['id']}: {len(a['claims'])} claim(s) via {a['provider']} ({a['embedder']})")
    for member in a["cast"]:
        if member.get("note"):
            print(f"  cast: {member['subject']} — {member['note']}")
    for claim in a["claims"]:
        who = claim["subject"] or (" / ".join(c["subject"] for c in claim["candidates"])
                                    if claim["candidates"] else "—")
        print(f"  {claim['citation']} {claim['speaker']}: {claim['status']} {who}"
              f" — {claim['basis']}")
    return 0


def _cmd_assemble(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.dialog import DialogError, assemble_dialog
    try:
        spec = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read the line list at {args.manifest}: {exc}")
        return 1
    if not isinstance(spec, dict) or not isinstance(spec.get("lines"), list):
        print("the line list is a JSON object with a 'lines' list — each "
              "line names its audio (a record id or a span citation), its "
              "span when it is part of the record, and the gap that should "
              "follow it")
        return 1
    target = args.target if args.target is not None \
        else spec.get("target_lufs")
    try:
        manifest = assemble_dialog(game, spec["lines"], args.out,
                                   target_lufs=target, by=args.by or "")
    except (ValueError, DialogError) as exc:
        print(str(exc))
        return 1
    if args.json:
        print(json.dumps(manifest, indent=1))
        return 0
    print(f"{args.out}: {len(manifest['lines'])} line(s), "
          f"{manifest['total_sec']:g}s, target {manifest['target_lufs']:g} "
          f"LUFS ({manifest['target_source']}); manifest beside it")
    for row in manifest["lines"]:
        print(f"  {row['index']}. {row['citation']}"
              f"{(' — ' + row['subject']) if row['subject'] else ''}: "
              f"{row['input_lufs']:g} LUFS in, gain {row['gain_db']:+g} dB, "
              f"measures {row['lufs']:g} LUFS; gap after: "
              f"{row['gap_after']:g}s")
    return 0


def _cmd_dialogcheck(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.dialog import dialogcheck
    try:
        result = dialogcheck(game, args.track, args.manifest,
                             target_lufs=args.target)
    except ValueError as exc:
        print(str(exc))
        return 1
    if args.json:
        print(json.dumps(result, indent=1))
        return 0 if result["ok"] else 1
    print(result["message"])
    if not result["unmeasured"]:
        for row in result["lines"]:
            if row["lufs"] is None:
                print(f"  line {row['index']} ({row['citation']}): "
                      "loudness unmeasured in the render")
            else:
                print(f"  line {row['index']} ({row['citation']}): "
                      f"{row['lufs']:g} LUFS ({row['dev_target']:+g} LU "
                      f"from target, {row['dev_median']:+g} LU from the "
                      "median)")
        for join in result["joins"]:
            bits = []
            if join["jump_lu"] is not None:
                bits.append(f"jump {join['jump_lu']:g} LU"
                            f"{' (scripted)' if join['scripted'] else ''}")
            if join["gap"]["measured"] is not None:
                bits.append(f"gap {join['gap']['measured']:g}s measured, "
                            f"{join['gap']['claimed']:g}s claimed")
            clicks = sum(1 for c in join["clicks"] if c["click"])
            bits.append(f"{clicks} click(s)" if clicks else "no clicks")
            print(f"  join {join['index']} (lines {join['between'][0]} → "
                  f"{join['between'][1]}): " + "; ".join(bits))
        print(f"  judge dialogcheck {result['judge']['code']}")
    return 0 if result["ok"] else 1


def _print_batch_report(report: dict, *, key: str) -> None:
    """The batch report in words: one line per item, one per leg, then
    the tallies — the disposition table, readable at a glance."""
    for item in report["items"]:
        print(f"{item[key]}:")
        for leg, disp in item["legs"].items():
            print(f"  {leg}: {disp['status']} — {disp['detail']}")
    for leg, counts in report["counts"].items():
        words = ", ".join(f"{n} {s}" for s, n in counts.items() if n)
        print(f"{leg}: {words}")


def _cmd_batch(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.audio_batch import run_audio_batch
    try:
        report = run_audio_batch(
            game, args.ids, legs=args.legs or None, cast=args.cast,
            light=args.light, language=args.language or "", by=args.by or "")
    except ValueError as exc:
        print(str(exc))
        return 1
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    _print_batch_report(report, key="id")
    return 0


def _cmd_backfill(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.audio_batch import run_backfill
    try:
        report = run_backfill(
            game, args.ids, legs=args.legs or None, cast=args.cast,
            light=args.light, language=args.language or "", by=args.by or "")
    except ValueError as exc:
        print(str(exc))
        return 1
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    _print_batch_report(report, key="video")
    return 0


def _cmd_remove(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    try:
        remove_audio(game, args.id)
    except ValueError as exc:
        print(str(exc))
        return 1
    print(f"removed {args.id}")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("audio", help="ingest audio as citable source material: measures, transcript, voice")
    vs = p.add_subparsers(dest="audio_command", required=True)

    s = vs.add_parser("ingest", help="ingest one audio file (or a video file's audio leg, or an ingested video's soundtrack): store it with its provenance and measure it")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("file", nargs="?", default=None, help="the audio file (or a video file — its audio leg is stored)")
    s.add_argument("--from-video", default=None, help="the id of an already-ingested video whose soundtrack to promote instead of a file")
    s.add_argument("--id", default=None, help="the stored id (default: from the name or file)")
    s.add_argument("--name", default=None, help="the audio's name (default: the file's name)")
    s.add_argument("--url", default=None, help="where the audio was published, recorded as provenance")
    s.add_argument("--post-id", default=None, help="the post it was published as, recorded as provenance")
    s.add_argument("--date", default=None, help="when it was published, recorded as provenance")
    s.add_argument("--subject", default=None, help="the subject this audio is a take of, when it is one")
    s.add_argument("--kind", default="other", choices=list(KINDS),
                   help="what the audio is: a take, a reference, a dialog line, a field recording, or other (default other)")
    s.add_argument("--by", default=None, help="who is ingesting, written on the record")
    s.set_defaults(fn=_cmd_ingest)

    s = vs.add_parser("list", help="the ingested audio sources of the game")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("--json", action="store_true", help="print the rows as JSON")
    s.set_defaults(fn=_cmd_list)

    s = vs.add_parser("show", help="one ingested audio source's whole record")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the audio's stored id")
    s.add_argument("--json", action="store_true", help="print the record as JSON")
    s.set_defaults(fn=_cmd_show)

    s = vs.add_parser("span", help="the stretch of an ingested audio source standing at a cited time, by citation (audio-id@MM:SS or audio-id@MM:SS-MM:SS)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("citation", help="audio-id@MM:SS, or audio-id@MM:SS-MM:SS for a span")
    s.add_argument("--json", action="store_true", help="print the span row as JSON")
    s.set_defaults(fn=_cmd_span)

    s = vs.add_parser("transcribe", help="run the transcript step for one ingested audio source (needs a transcription provider: the host file's [whisper] command, or --command)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the audio's stored id")
    s.add_argument("--command", default=None, help="the transcription command template for this run ({audio} and {out} are replaced); default: the host file's [whisper] command")
    s.add_argument("--language", default=None, help="the spoken language, when the provider takes one")
    s.set_defaults(fn=_cmd_transcribe)

    s = vs.add_parser("embed", help="run the voice embedding step for one ingested audio source: its speech's speaker embedding lands on the record, with the embedder named (needs an embedding provider: the host file's [embedder] command, or --command)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the audio's stored id")
    s.add_argument("--command", default=None, help="the embedding command template for this run ({audio} and {out} are replaced); default: the host file's [embedder] command")
    s.set_defaults(fn=_cmd_embed)

    s = vs.add_parser("voicecheck", help="the voice consistency read: score a take's span against a profile built from enrolment spans of one voice, both cosines published (needs an embedding provider: the host file's [embedder] command, or --command)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("take", help="the take's span citation (audio-id@MM:SS-MM:SS)")
    s.add_argument("--enrol", action="append", default=None, help="an enrolment span citation of the voice to build the profile from (repeatable; at least two)")
    s.add_argument("--command", default=None, help="the embedding command template for this run ({audio} and {out} are replaced); default: the host file's [embedder] command")
    s.add_argument("--by", default=None, help="who is building the profile, written on it")
    s.add_argument("--json", action="store_true", help="print the whole read as JSON")
    s.set_defaults(fn=_cmd_voicecheck)

    s = vs.add_parser("diarize", help="run the diarization step for one ingested audio source: its speaker turns (spans and labels, never names) land on the record (needs a diarization provider: the host file's [diarizer] command, or --command; or the light diarizer with --light, which needs only the [embedder] command)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the audio's stored id")
    s.add_argument("--command", default=None, help="the diarization command template for this run ({audio} and {out} are replaced); default: the host file's [diarizer] command")
    s.add_argument("--light", action="store_true", help="run the light diarizer instead: the record's own speech spans, embedded and clustered — no diarization provider needed")
    s.add_argument("--embed-command", default=None, help="with --light, the embedding command template for this run ({audio} and {out} are replaced); default: the host file's [embedder] command")
    s.set_defaults(fn=_cmd_diarize)

    s = vs.add_parser("attribute", help="attribute one ingested audio source's diarized turns against a closed cast of established subjects (each named as type/subject): every turn lands as a claim with its basis and confidence — only confirmed voice profiles ground claims, and a turn matching no cast member stays unattributed (needs an embedding provider: the host file's [embedder] command, or --command)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the audio's stored id")
    s.add_argument("--cast", action="append", default=None, help="a cast member, as type/subject (repeatable; at least one)")
    s.add_argument("--command", default=None, help="the embedding command template for this run ({audio} and {out} are replaced); default: the host file's [embedder] command")
    s.add_argument("--by", default=None, help="who is running the attribution, written on the claims' record")
    s.add_argument("--json", action="store_true", help="print the attribution block as JSON")
    s.set_defaults(fn=_cmd_attribute)

    s = vs.add_parser("assemble", help="assemble a dialog track from a line list: each line (a cited span of an ingested audio source, in order, with its speaker and the gap that should follow it) is loudness-normalised to the stated target by a two-pass measure, the gaps are laid in as true silence, the boundaries are de-clicked, and the render lands at 48 kHz beside its dialog manifest — the plan and the assembly's own measurements, citable")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("manifest", help="the line list as a JSON file: {target_lufs?, lines: [{audio (a record id or a span citation), span?, subject?, text?, gap_after?, note?}]}")
    s.add_argument("out", help="the rendered dialog track to write (a WAV); its dialog manifest lands beside it")
    s.add_argument("--target", type=float, default=None, help="the loudness target in LUFS for this assembly, overriding the line list's own target_lufs (default: the provisional -16 — the house target is an open question, voice design Q2)")
    s.add_argument("--by", default=None, help="who is assembling, written on the manifest")
    s.add_argument("--json", action="store_true", help="print the dialog manifest as JSON")
    s.set_defaults(fn=_cmd_assemble)

    s = vs.add_parser("dialogcheck", help="the dialog smoothness read: measure a rendered dialog track against its manifest's claims — each line's loudness against the target and the track's own median, the level jump and the click read at every join, and every gap measured off the render (never the plan re-read); the read states on its face what it cannot judge")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("track", help="the rendered dialog track to read")
    s.add_argument("--manifest", default=None, help="the dialog manifest to measure the render against (default: the manifest beside the track)")
    s.add_argument("--target", type=float, default=None, help="the loudness target in LUFS to measure against, overriding the manifest's stated target")
    s.add_argument("--json", action="store_true", help="print the whole read as JSON")
    s.set_defaults(fn=_cmd_dialogcheck)

    s = vs.add_parser("batch", help="run the voice pipeline's legs over a set of ingested audio sources as one batch: each leg's disposition is reported per source (done / standing / unmeasured / skipped / failed), a leg already standing on a record is not run again — resume reads the records, never a side ledger — and a leg with no provider configured reports its statement, never an invented result")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("--ids", nargs="+", default=None, help="the audio sources to run over (default: every ingested audio source)")
    s.add_argument("--legs", nargs="+", default=None, choices=["transcribe", "embed", "diarize", "attribute", "offer"], help="the legs to run, in pipeline order (default: all five)")
    s.add_argument("--cast", action="append", default=None, help="for the attribute leg, a cast member as type/subject (repeatable); without a cast the leg reports skipped")
    s.add_argument("--light", action="store_true", help="diarize with the light diarizer (the record's own speech spans, embedded and clustered) instead of a diarization provider")
    s.add_argument("--language", default=None, help="the spoken language, passed to the transcription provider when it takes one")
    s.add_argument("--by", default=None, help="who is running the batch, written where a leg records its writer")
    s.add_argument("--json", action="store_true", help="print the whole report as JSON")
    s.set_defaults(fn=_cmd_batch)

    s = vs.add_parser("backfill", help="the canon backfill (issue #1063): run the voice pipeline over the game's ingested video records — each video's soundtrack is promoted to an audio source linked by provenance, the video record's own transcript leg runs, and the voice legs run over the promoted source — with a disposition reported per leg per record, so every record ends carrying content or a plain-words statement")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("--ids", nargs="+", default=None, help="the video records to backfill (default: every ingested video record)")
    s.add_argument("--legs", nargs="+", default=None, choices=["transcribe", "embed", "diarize", "attribute", "offer"], help="the voice legs to run over each promoted source, in pipeline order (default: all five)")
    s.add_argument("--cast", action="append", default=None, help="for the attribute leg, a cast member as type/subject (repeatable); without a cast the leg reports skipped")
    s.add_argument("--light", action="store_true", help="diarize with the light diarizer (the record's own speech spans, embedded and clustered) instead of a diarization provider")
    s.add_argument("--language", default=None, help="the spoken language, passed to the transcription providers when they take one")
    s.add_argument("--by", default=None, help="who is running the backfill, written where a leg records its writer")
    s.add_argument("--json", action="store_true", help="print the whole report as JSON")
    s.set_defaults(fn=_cmd_backfill)

    s = vs.add_parser("remove", help="take one ingested audio source out of the store")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the audio's stored id")
    s.set_defaults(fn=_cmd_remove)
