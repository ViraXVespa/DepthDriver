"""Ingesting video as citable source material (issue #1012).

Source material for subject records increasingly arrives as video — a post, a
clip, a sung appeal — and until now a video had no way in: its frames, its
on-screen text and its spoken words had to be hand-extracted outside
DepthDriver and hand-carried into records, which is the provenance-losing
pattern the store exists to prevent.

A video goes in once, through here, and lands in the game's content folder at
`sources/video/<id>/`, beside the subject records and their still pools:

- `record.json` — the one record of the ingest (schema `dd.video/1`): the
  source's provenance (the file it came from, and the URL / post id / date it
  was published as, when given), the video's own facts, the extraction
  settings, and every artefact the ingest produced.
- `video<ext>` — the source video itself, copied in (a file already inside
  its folder is left where it is).
- `frames/frame-NNNN.png` — the extracted frames, each recorded with the
  timestamp it stands at, so a subject record can cite the video the way it
  cites a comic instance: `the-id@01:23` names one frame of one video.

Frame extraction composes two controls (Vira's design note on #1012): a base
**interval** — a frame is taken at least that often, the floor that
guarantees a sampling cadence — and a **diff threshold** — a frame is also
taken whenever the picture has changed by more than the threshold since the
last taken frame, the trigger that catches a placard or a scene cut between
ticks. Either control can be switched off, never both.

Two further artefacts ride the same record, each behind a provider boundary
so no surface ever has to fake them: the **transcript** (speech, with
timestamps — `depthdriver.video_transcribe`) and the **on-screen text** read
from the kept frames (`depthdriver.video_text`). When a provider is not
available the record says so in plain words; the frames stand either way.

The studio, the CLI (`dd video`) and the MCP server all work through this
module, so every door in agrees on what an ingested video is.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from PIL import Image

from depthdriver.clip import ClipError, edit as _clip_edit
from depthdriver.core.store import now, slug

SCHEMA = "dd.video/1"

DEFAULT_INTERVAL = 5.0        # seconds; a frame at least this often
DEFAULT_DIFF = 0.15           # 0..1 mean picture change since the last kept frame
DEFAULT_SAMPLE_STEP = 1.0     # seconds between candidate frames the controls judge

_CITE = re.compile(r"^(?P<id>[a-z0-9][a-z0-9_-]*)@(?P<at>.+)$")


# ---- where videos live ---------------------------------------------------------

def video_root(game) -> Path:
    """The folder holding every ingested video of the game."""
    return game.content / "sources" / "video"


def video_dir(game, video_id: str) -> Path:
    return video_root(game) / video_id


def record_path(game, video_id: str) -> Path:
    return video_dir(game, video_id) / "record.json"


# ---- times and citations ---------------------------------------------------------

def parse_time(text) -> float:
    """Seconds from a number, or from `MM:SS` / `H:MM:SS` words (a fraction
    may ride the seconds). Plain-words ValueError on anything else."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text)
    words = str(text).strip()
    try:
        return float(words)
    except ValueError:
        pass
    parts = words.split(":")
    if len(parts) not in (2, 3) or any(p == "" for p in parts):
        raise ValueError(f"{text!r} is not a time — give seconds, or MM:SS, or H:MM:SS")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise ValueError(f"{text!r} is not a time — give seconds, or MM:SS, or H:MM:SS") from None
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total


def format_time(sec: float) -> str:
    """A timestamp the way a citation writes it: `01:23.5`, `1:02:03.5` past an hour.

    Rounded to a tenth of a second, and a fraction of 0.95 or more carries
    into the next second (issue #1255)."""
    from decimal import Decimal, ROUND_HALF_UP

    sec = max(0.0, float(sec))
    tenths = int((Decimal(str(sec)) * 10).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    whole, frac_digit = divmod(tenths, 10)
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    tail = f"{s:02d}" + (f".{frac_digit}" if frac_digit else "")
    return f"{h}:{m:02d}:{tail}" if h else f"{m:02d}:{tail}"


def citation(video_id: str, sec: float) -> str:
    """The citable name of one frame of one video: `the-id@01:23.5`."""
    return f"{video_id}@{format_time(sec)}"


def parse_citation(text: str) -> tuple[str, float]:
    """(video id, seconds) from a citation written as `the-id@01:23`."""
    m = _CITE.match(str(text).strip())
    if not m:
        raise ValueError(f"{text!r} is not a video citation — the shape is video-id@MM:SS")
    return m.group("id"), parse_time(m.group("at"))


# ---- frame extraction ---------------------------------------------------------

def _thumb(path: Path) -> Image.Image:
    """A candidate frame shrunk to the size the diff is judged at."""
    with Image.open(path) as im:
        return im.convert("L").resize((64, 36))


def _diff(a: Image.Image, b: Image.Image) -> float:
    """Mean per-pixel change between two thumbnails, 0 (same) to 1 (opposite)."""
    import numpy as np
    x = np.asarray(a, dtype=np.int16)
    y = np.asarray(b, dtype=np.int16)
    return float(np.abs(x - y).mean() / 255.0)


def _shorter_than_step(src: Path, sample_step: float) -> bool:
    """True when the clip's duration is known and shorter than the sample step.

    Unknown or unreadable durations stay False, so the ordinary sampling path
    (and its own refusal) still handles a file that cannot be probed.
    """
    try:
        sec = float(_clip_edit.info(src).get("sec") or 0)
    except (ClipError, OSError, ValueError):
        return False
    return sec > 0 and sec < sample_step


def check_controls(interval: float, diff_threshold, sample_step: float) -> None:
    """The extraction controls, validated in plain words."""
    if interval < 0:
        raise ValueError("the interval cannot be negative — give 0 to switch the interval off")
    if diff_threshold is not None and not (0 < float(diff_threshold) <= 1):
        raise ValueError("the diff threshold is a share of the picture, more than 0 and at most 1")
    if interval <= 0 and diff_threshold is None:
        raise ValueError("both extraction controls are off — give an interval, a diff threshold, or both")
    if not (0.1 <= sample_step <= 10):
        raise ValueError("the sample step is the seconds between candidate frames: 0.1 to 10")


def _frame_index(name: str) -> tuple[int, str]:
    """The trailing integer in a frame file name, then the name.

    `frame-10000.png` is sample 10000, after `frame-9999.png`. A name with
    no digits sorts first, and equal numbers keep the name as a tie-break.
    """
    stem = Path(name).stem
    digits = ""
    for ch in reversed(stem):
        if not ch.isdigit():
            break
        digits = ch + digits
    return (int(digits) if digits else -1, name)


def extract_frames(src: Path, out_dir: Path, *, interval: float = DEFAULT_INTERVAL,
                   diff_threshold: float | None = DEFAULT_DIFF,
                   sample_step: float = DEFAULT_SAMPLE_STEP) -> list[dict]:
    """Extract a video's frames under the composed controls.

    Candidates are sampled every `sample_step` seconds; walking them in time
    order, a candidate is kept when the interval floor is reached (at least
    `interval` seconds since the last kept frame) or when its picture differs
    from the last kept frame by at least `diff_threshold` — whichever fires.
    The first frame is always kept. A clip shorter than `sample_step` has
    no sample on that grid — the filter emits nothing — so extraction keeps
    its opening frame at time 0 instead of refusing a readable file. Kept
    frames land in `out_dir` as
    frame-NNNN.png; each returned row names its file, its timestamp in
    seconds, which control fired (`first` / `interval` / `diff`), and the
    measured difference from the previous kept frame (None for the first).
    """
    check_controls(interval, diff_threshold, sample_step)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # A clip shorter than the sample step yields no candidates from the fps
    # filter: ffmpeg emits a frame every `step` seconds, and a clip that ends
    # first emits none. Those files are readable (a short GIF-form post is
    # ordinary source material). Take the opening frame instead of refusing
    # them (issue #1046).
    first_only = _shorter_than_step(src, sample_step)
    # Candidates are staged on the same disk as the kept frames, and removed
    # once the selection is copied out. The system temp directory is often a
    # small tmpfs; a multi-minute video's full candidate set overflows it
    # before a single kept frame is chosen (issue #1045).
    with tempfile.TemporaryDirectory(prefix="dd-video-candidates-", dir=out_dir) as tmp:
        if first_only:
            names = _clip_edit.frames(src, Path(tmp), at=[0.0])
        else:
            names = _clip_edit.frames(src, Path(tmp), every=sample_step)
        if not names:
            raise ValueError(f"{src} produced no frames — is it a readable video?")
        kept: list[dict] = []
        last_thumb: Image.Image | None = None
        last_t = 0.0
        # ffmpeg's frame-%04d pattern widens past four digits, and a raw
        # string sort then puts frame-10000 before frame-9999. The index in
        # the name is the sample's place in time.
        for i, name in enumerate(sorted(names, key=_frame_index)):
            t = round(i * sample_step, 3)
            thumb = _thumb(Path(tmp) / name)
            change = None if last_thumb is None else round(_diff(thumb, last_thumb), 4)
            why = None
            if last_thumb is None:
                why = "first"
            elif diff_threshold is not None and change is not None and change >= diff_threshold:
                why = "diff"
            elif interval > 0 and (t - last_t) >= interval - 1e-9:
                why = "interval"
            if why is None:
                continue
            dest = out_dir / f"frame-{len(kept) + 1:04d}.png"
            shutil.copyfile(Path(tmp) / name, dest)
            kept.append({"n": len(kept) + 1, "t": t, "file": dest.name,
                         "why": why, "diff": change})
            last_thumb, last_t = thumb, t
    return kept


# ---- the ingest ---------------------------------------------------------------

def ingest_video(game, file, *, name: str | None = None, video_id: str | None = None,
                 url: str = "", post_id: str = "", date: str = "",
                 interval: float = DEFAULT_INTERVAL,
                 diff_threshold: float | None = DEFAULT_DIFF,
                 sample_step: float = DEFAULT_SAMPLE_STEP,
                 by: str = "") -> dict:
    """Ingest one video file into the game's store and return its record.

    The record carries the provenance it was given (the source file's name,
    plus URL / post id / publication date when supplied), the video's facts,
    the extraction settings, and the extracted frames. Transcription and
    on-screen text are separate steps over the same record (see
    `depthdriver.video_transcribe` / `depthdriver.video_text`); a fresh
    ingest's record names both as not run yet, never as empty results.

    A failed ingest leaves nothing behind: the copied video and any
    partial frames are removed before the error propagates, so the
    store never holds unrecorded bytes under an uningested id.
    """
    src = Path(file)
    if not src.is_file():
        raise ValueError(f"no file {src}")
    try:
        facts = _clip_edit.info(src)
    except ClipError as exc:
        raise ValueError(str(exc)) from None
    vid = video_id or slug(name or src.stem)
    folder = video_dir(game, vid)
    if record_path(game, vid).is_file():
        raise ValueError(f"a video named {vid} is already ingested — "
                         f"remove it first (dd video remove {vid}) or pick another id")
    folder.mkdir(parents=True, exist_ok=True)
    stored = folder / f"video{src.suffix.lower()}"
    copied = src.resolve() != stored.resolve()
    try:
        if copied:
            shutil.copyfile(src, stored)
        frames = extract_frames(src, folder / "frames", interval=interval,
                                diff_threshold=diff_threshold, sample_step=sample_step)
        record = {
            "schema": SCHEMA,
            "id": vid,
            "name": name or src.stem,
            "provenance": {"file": src.name, "url": url, "post_id": post_id, "date": date,
                           "ingested_at": now(), "ingested_by": by},
            "video": {"stored": stored.name, "w": facts["w"], "h": facts["h"],
                      "fps": facts["fps"], "sec": facts["sec"], "codec": facts["codec"],
                      "audio": facts["audio"]},
            "extraction": {"interval": interval, "diff_threshold": diff_threshold,
                           "sample_step": sample_step},
            "frames": frames,
            "transcript": {"provider": None, "segments": [],
                           "problem": "transcription has not been run for this video yet"},
            "screen_text": {"provider": None, "entries": [], "frames_read": 0,
                            "problem": "on-screen text has not been read for this video yet"},
        }
        _save(game, record)
    except BaseException:
        # A failed ingest leaves nothing behind (issue #1260). No
        # record was written — the duplicate check above guarantees
        # none existed — so every byte in the folder is unrecorded:
        # the copy and any partial frames. list_videos skips
        # record-less folders, so leftovers would grow the store
        # invisibly under an id every surface calls uningested.
        # When the source already lived in the folder (no copy was
        # made) it is the caller's file, not ours: only the frames
        # this attempt extracted are removed.
        if copied:
            shutil.rmtree(folder, ignore_errors=True)
        else:
            shutil.rmtree(folder / "frames", ignore_errors=True)
        raise
    return record


def _save(game, record: dict) -> None:
    """Write record.json by temp file and rename.

    A reader always opens a complete old or new file. The in-place
    rewrite this replaces could be read mid-write as a torn record,
    and one torn record used to break the whole list."""
    path = record_path(game, record["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record, indent=1) + "\n"
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _load_record(path: Path) -> dict:
    """The record at path. A torn or unreadable file is a ValueError
    in plain words, naming the file, never a raw decode error."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path} could not be read ({exc})") from None
    if not isinstance(doc, dict):
        raise ValueError(f"{path} could not be read (it is not a record)")
    return doc


def load_video(game, video_id: str) -> dict:
    """One ingested video's whole record. Plain-words refusal when absent
    or when the record is torn."""
    path = record_path(game, video_id)
    if not path.is_file():
        known = ", ".join(v["id"] for v in list_videos(game)) or "none yet"
        raise ValueError(f"no ingested video named {video_id} (ingested: {known})")
    return _load_record(path)


def list_videos(game) -> list[dict]:
    """Every ingested video of the game, as summary rows (no frame lists).

    A torn record is a row with `problem` set. The other videos are
    still listed."""
    root = video_root(game)
    rows = []
    if root.is_dir():
        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            rec_file = folder / "record.json"
            if not rec_file.is_file():
                continue
            try:
                rec = _load_record(rec_file)
            except ValueError as exc:
                rows.append({"id": folder.name, "name": folder.name,
                             "sec": None, "frames": 0, "url": "", "post_id": "",
                             "date": "", "has_transcript": False,
                             "has_screen_text": False, "problem": str(exc)})
                continue
            rows.append({"id": rec["id"], "name": rec["name"],
                         "sec": rec["video"]["sec"], "frames": len(rec["frames"]),
                         "url": rec["provenance"].get("url", ""),
                         "post_id": rec["provenance"].get("post_id", ""),
                         "date": rec["provenance"].get("date", ""),
                         "has_transcript": rec["transcript"].get("provider") is not None,
                         "has_screen_text": rec["screen_text"].get("provider") is not None})
    return rows


def frame_at(game, video_id: str, at) -> dict:
    """The extracted frame standing nearest a cited time: its record row plus
    its file's path, and the citation of the frame actually returned (the
    nearest extraction, never a silent stand-in — its own timestamp is on
    the row and in the citation)."""
    rec = load_video(game, video_id)
    t = parse_time(at)
    row = min(rec["frames"], key=lambda f: (abs(f["t"] - t), f["t"]))
    return {**row, "path": str(video_dir(game, video_id) / "frames" / row["file"]),
            "citation": citation(video_id, row["t"]), "asked": t}


def remove_video(game, video_id: str) -> dict:
    """Take one ingested video (record, source copy and frames) out of the store."""
    load_video(game, video_id)  # refuses in plain words when absent
    shutil.rmtree(video_dir(game, video_id))
    return {"removed": video_id}


# ---- CLI: dd video --------------------------------------------------------------

def _game_or_none(args):
    """The game the command names (or the one found upward), or None + a printed word."""
    from depthdriver.config.find import GameNotFound, find_game
    from depthdriver.config.load import load_game
    try:
        root, _how = find_game(getattr(args, "game", None))
    except GameNotFound as exc:
        print(str(exc))
        return None
    return load_game(root)


def _cmd_ingest(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    try:
        rec = ingest_video(game, args.file, name=args.name, video_id=args.id,
                           url=args.url or "", post_id=args.post_id or "",
                           date=args.date or "",
                           interval=args.interval,
                           diff_threshold=None if args.no_diff else args.diff,
                           sample_step=args.sample_step, by=args.by or "")
    except (ValueError, ClipError) as exc:
        print(str(exc))
        return 1
    print(f"ingested {rec['id']} — {rec['video']['sec']:g}s, "
          f"{len(rec['frames'])} frame(s) extracted "
          f"(interval {rec['extraction']['interval']:g}s, "
          f"diff {rec['extraction']['diff_threshold']})")
    for row in rec["frames"]:
        print(f"  {citation(rec['id'], row['t'])}  frame {row['n']} ({row['why']})")
    print("transcription and on-screen text are separate steps over this record; "
          "neither has run yet")
    return 0


def _cmd_list(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    rows = list_videos(game)
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    if not rows:
        print("no videos ingested yet")
        return 0
    for row in rows:
        if row.get("problem"):
            print(f"{row['id']} — {row['problem']}")
            continue
        print(f"{row['id']} — {row['name']}: {row['sec']:g}s, {row['frames']} frame(s)"
              f"{', transcript' if row['has_transcript'] else ''}"
              f"{', on-screen text' if row['has_screen_text'] else ''}")
    return 0


def _cmd_show(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    try:
        rec = load_video(game, args.id)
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
          + (f", {prov['date']}" if prov["date"] else ""))
    print(f"  video: {rec['video']['w']}x{rec['video']['h']}, {rec['video']['sec']:g}s, "
          f"{rec['video']['codec']}{', with audio' if rec['video']['audio'] else ''}")
    print(f"  frames: {len(rec['frames'])}")
    for row in rec["frames"]:
        print(f"    {citation(rec['id'], row['t'])}  ({row['why']})")
    tr = rec["transcript"]
    print(f"  transcript: {len(tr['segments'])} segment(s) via {tr['provider']}"
          if tr["provider"] else f"  transcript: {tr['problem']}")
    st = rec["screen_text"]
    print(f"  on-screen text: {len(st['entries'])} frame(s) with text via {st['provider']}"
          if st["provider"] else f"  on-screen text: {st['problem']}")
    return 0


def _cmd_frame(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    try:
        video_id, at = (parse_citation(args.citation) if "@" in args.citation
                        else (args.citation, None))
        if at is None:
            raise ValueError(f"{args.citation!r} is not a video citation — the shape is video-id@MM:SS")
        row = frame_at(game, video_id, at)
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
    from depthdriver.video_transcribe import (CommandTranscriber,
                                              TranscriptionError,
                                              transcribe_video)
    provider = CommandTranscriber(args.command) if args.command else None
    try:
        rec = transcribe_video(game, args.id, transcriber=provider,
                               language=args.language or "")
    except (ValueError, TranscriptionError) as exc:
        print(str(exc))
        return 1
    tr = rec["transcript"]
    if tr["provider"] is None:
        print(f"{rec['id']}: {tr['problem']}")
        return 0
    print(f"{rec['id']}: {len(tr['segments'])} segment(s) via {tr['provider']}")
    for seg in tr["segments"]:
        print(f"  [{format_time(seg['start'])} - {format_time(seg['end'])}] {seg['text']}")
    return 0


def _cmd_screen_text(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.video_text import read_screen_text
    try:
        rec = read_screen_text(game, args.id)
    except ValueError as exc:
        print(str(exc))
        return 1
    st = rec["screen_text"]
    if st["provider"] is None:
        print(f"{rec['id']}: {st['problem']}")
        return 0
    print(f"{rec['id']}: read {st['frames_read']} frame(s) via {st['provider']}, "
          f"{len(st['entries'])} with text")
    for entry in st["entries"]:
        print(f"  {entry['citation']}  {entry['text']}")
    return 0


def _cmd_ingest_batch(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    from depthdriver.video_batch import run_batch
    try:
        report = run_batch(game, args.manifest, state_path=args.state,
                           interval=args.interval,
                           diff_threshold=None if args.no_diff else args.diff,
                           sample_step=args.sample_step, by=args.by or "")
    except ValueError as exc:
        print(str(exc))
        return 1
    for vid in report["landed"]:
        print(f"ingested {vid}")
    for vid in report["skipped"]:
        print(f"skipped {vid} — already ingested, standing in the store")
    for row in report["failed"]:
        print(f"FAILED {row['file']} — {row['problem']}")
    print(f"batch: {len(report['landed'])} ingested, {len(report['skipped'])} skipped, "
          f"{len(report['failed'])} failed (state: {report['state']})")
    return 1 if report["failed"] else 0


def _cmd_remove(args) -> int:
    game = _game_or_none(args)
    if game is None:
        return 1
    try:
        remove_video(game, args.id)
    except ValueError as exc:
        print(str(exc))
        return 1
    print(f"removed {args.id}")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("video", help="ingest video as citable source material: frames, transcript, on-screen text")
    vs = p.add_subparsers(dest="video_command", required=True)

    s = vs.add_parser("ingest", help="ingest one video file: store it with its provenance and extract its frames")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("file", help="the video file")
    s.add_argument("--id", default=None, help="the stored id (default: from the name or file)")
    s.add_argument("--name", default=None, help="the video's name (default: the file's name)")
    s.add_argument("--url", default=None, help="where the video was published, recorded as provenance")
    s.add_argument("--post-id", default=None, help="the post it was published as, recorded as provenance")
    s.add_argument("--date", default=None, help="when it was published, recorded as provenance")
    s.add_argument("--interval", type=float, default=DEFAULT_INTERVAL,
                   help=f"a frame at least every N seconds (default {DEFAULT_INTERVAL:g}); 0 switches it off")
    s.add_argument("--diff", type=float, default=DEFAULT_DIFF,
                   help=f"also a frame when the picture changes by this share since the last frame (default {DEFAULT_DIFF:g})")
    s.add_argument("--no-diff", action="store_true", help="switch the diff trigger off; the interval alone decides")
    s.add_argument("--sample-step", type=float, default=DEFAULT_SAMPLE_STEP,
                   help=f"seconds between candidate frames the controls judge (default {DEFAULT_SAMPLE_STEP:g})")
    s.add_argument("--by", default=None, help="who is ingesting, written on the record")
    s.set_defaults(fn=_cmd_ingest)

    s = vs.add_parser("ingest-batch", help="ingest a manifest of videos (JSONL, one item per line), resumably: landed items are skipped, one failure never stops the batch (issue #1082)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("manifest", help="the manifest file: one JSON item per line, each naming its file")
    s.add_argument("--state", default=None, help="the batch state file (default: <manifest>.batch-state.jsonl beside the manifest)")
    s.add_argument("--interval", type=float, default=DEFAULT_INTERVAL,
                   help=f"a frame at least every N seconds (default {DEFAULT_INTERVAL:g}); an item's own interval overrides it")
    s.add_argument("--diff", type=float, default=DEFAULT_DIFF,
                   help=f"also a frame when the picture changes by this share (default {DEFAULT_DIFF:g}); an item's own diff overrides it")
    s.add_argument("--no-diff", action="store_true", help="switch the diff trigger off for items that do not name their own")
    s.add_argument("--sample-step", type=float, default=DEFAULT_SAMPLE_STEP,
                   help=f"seconds between candidate frames the controls judge (default {DEFAULT_SAMPLE_STEP:g})")
    s.add_argument("--by", default=None, help="who is ingesting, written on the records")
    s.set_defaults(fn=_cmd_ingest_batch)

    s = vs.add_parser("list", help="the ingested videos of the game")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("--json", action="store_true", help="print the rows as JSON")
    s.set_defaults(fn=_cmd_list)

    s = vs.add_parser("show", help="one ingested video's whole record")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the video's stored id")
    s.add_argument("--json", action="store_true", help="print the record as JSON")
    s.set_defaults(fn=_cmd_show)

    s = vs.add_parser("frame", help="the extracted frame standing at a cited time, by citation (video-id@MM:SS)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("citation", help="video-id@MM:SS — the frame extracted nearest that time is returned")
    s.add_argument("--json", action="store_true", help="print the frame row as JSON")
    s.set_defaults(fn=_cmd_frame)

    s = vs.add_parser("transcribe", help="run the transcript step for one ingested video (needs a transcription provider: the host file's [whisper] command, or --command)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the video's stored id")
    s.add_argument("--command", default=None, help="the transcription command template for this run ({audio} and {out} are replaced); default: the host file's [whisper] command")
    s.add_argument("--language", default=None, help="the spoken language, when the provider takes one")
    s.set_defaults(fn=_cmd_transcribe)

    s = vs.add_parser("screen-text", help="run the on-screen text step for one ingested video: read the words its kept frames show (needs Tesseract)")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the video's stored id")
    s.set_defaults(fn=_cmd_screen_text)

    s = vs.add_parser("remove", help="take one ingested video out of the store")
    s.add_argument("--project", "--game", dest="game", default=None, help="the project folder (default: search upward from here)")
    s.add_argument("id", help="the video's stored id")
    s.set_defaults(fn=_cmd_remove)
