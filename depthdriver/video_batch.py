"""Batch video ingest: a manifest of videos, ingested resumably (issue #1082).

Single ingest (`dd video ingest`) takes one file. A harvest — a creator's
whole posting history, an archive being brought in — is dozens to hundreds
of videos, and a run that long gets interrupted: a file that will not read,
a machine that sleeps, a person who stops it. Without state, the only
resume is starting over or hand-tracking which items landed — the failure
the harvest driver in the Isekai tooling was hand-built against, and the
shape this module takes from it.

The batch takes a **manifest**: a JSONL file, one item per line, each item
an object naming its `file` and optionally its stored `id`, `name`, and
provenance (`url`, `post_id`, `date`), plus per-item extraction controls
(`interval`, `diff`, `sample_step`) that override the batch's own. Blank
lines and `#` comments are skipped. A malformed line refuses the run in
plain words, naming the line — a manifest is an instruction, and a wrong
one is read before any video is touched.

Beside the run sits its **state file** (JSONL, append-only; default
`<manifest>.batch-state.jsonl` next to the manifest): one row per attempt,
written and flushed as each item finishes, so an interrupted run loses
nothing it had landed. A row names the item's file, the id it landed (or
tried) under, its status (`done` / `failed`), the attempt count, and — for
a failure — the problem in the words single ingest refused with. The
latest row per item is its standing.

**Resume** is the default, not a mode: an item whose latest row is `done`
and whose record still stands in the store is skipped, named as skipped.
A failed item is retried (its attempt count climbs). A `done` item whose
record has since been removed is ingested again — the state claims a
landing the store no longer holds, and the store is the truth. One item's
failure never stops the batch; the run's report counts landed, skipped and
failed, and names every failure with its problem.

Every landed item lands through `ingest_video` itself, so a batch record
is a single-ingest record — the same citable artefact, the same refusal
words — never a batch-shaped variant of one.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from depthdriver.clip import ClipError
from depthdriver.video_ingest import (DEFAULT_DIFF, DEFAULT_INTERVAL,
                                      DEFAULT_SAMPLE_STEP, ingest_video,
                                      record_path)

_ITEM_KEYS = {"file", "id", "name", "url", "post_id", "date",
              "interval", "diff", "sample_step"}



def _now() -> str:
    """The run report's row stamp, read from the clock directly: the
    store's timestamp expression, carried at the site the way the
    store layer itself carries it (core/backends) rather than
    importing the store for a clock (issue #1794)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

def default_state_path(manifest: Path) -> Path:
    """The state file a manifest's runs keep, when none is named."""
    return manifest.with_name(manifest.stem + ".batch-state.jsonl")


def load_manifest(path: Path) -> list[dict]:
    """The manifest's items, in file order. Plain-words ValueError on a
    line that is not an item object naming a file, or a key the batch
    does not know — read whole before anything is ingested."""
    items = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        try:
            item = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path} line {n} is not JSON ({exc})") from None
        if not isinstance(item, dict) or not item.get("file"):
            raise ValueError(f"{path} line {n} is not an item naming its file: {text[:80]}")
        unknown = sorted(set(item) - _ITEM_KEYS)
        if unknown:
            raise ValueError(f"{path} line {n} names {', '.join(unknown)}, which a batch "
                             f"item does not carry (it carries: {', '.join(sorted(_ITEM_KEYS))})")
        items.append(item)
    if not items:
        raise ValueError(f"{path} names no items — nothing to ingest")
    return items


def load_state(path: Path) -> dict[str, dict]:
    """The standing row per item file, from the append-only state file.
    A torn last line (a run killed mid-write) is ignored, never fatal:
    the item it belonged to simply reads as not landed and is retried."""
    standing: dict[str, dict] = {}
    if not Path(path).is_file():
        return standing
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            row = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("file"):
            standing[row["file"]] = row
    return standing


def _append_state(path: Path, row: dict) -> None:
    """One attempt's row, flushed to disk before the run moves on — the
    state's whole value is that it survives the run being killed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
        fh.flush()
        import os
        os.fsync(fh.fileno())


def run_batch(game, manifest_path, *, state_path=None,
              interval: float = DEFAULT_INTERVAL,
              diff_threshold: float | None = DEFAULT_DIFF,
              sample_step: float = DEFAULT_SAMPLE_STEP,
              by: str = "") -> dict:
    """Ingest a manifest's items into the game, resuming from state.

    Returns the run's report: `landed` (ids ingested this run), `skipped`
    (ids already landed and still standing), `failed` (rows of
    {file, problem}), and the state path used. Per-item controls in the
    manifest override the batch's; an item's `diff: null` switches its
    diff trigger off."""
    manifest_path = Path(manifest_path)
    items = load_manifest(manifest_path)
    state_path = Path(state_path) if state_path else default_state_path(manifest_path)
    standing = load_state(state_path)
    attempts: dict[str, int] = {}
    if state_path.is_file():
        for line in state_path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("file"):
                attempts[row["file"]] = attempts.get(row["file"], 0) + 1
    report: dict = {"landed": [], "skipped": [], "failed": [], "state": str(state_path)}
    base = manifest_path.parent
    for item in items:
        key = item["file"]
        prior = standing.get(key)
        if prior and prior.get("status") == "done" and prior.get("id") \
                and record_path(game, prior["id"]).is_file():
            report["skipped"].append(prior["id"])
            continue
        src = Path(key)
        if not src.is_absolute():
            src = base / src
        attempt = attempts.get(key, 0) + 1
        try:
            rec = ingest_video(
                game, src,
                name=item.get("name"), video_id=item.get("id"),
                url=item.get("url", ""), post_id=item.get("post_id", ""),
                date=item.get("date", ""),
                interval=item.get("interval", interval),
                diff_threshold=(item["diff"] if "diff" in item else diff_threshold),
                sample_step=item.get("sample_step", sample_step),
                by=by)
        except (ValueError, ClipError, OSError) as exc:
            problem = str(exc)
            _append_state(state_path, {"file": key, "id": item.get("id"),
                                       "status": "failed", "at": _now(),
                                       "attempts": attempt, "problem": problem})
            report["failed"].append({"file": key, "problem": problem})
            continue
        _append_state(state_path, {"file": key, "id": rec["id"], "status": "done",
                                   "at": _now(), "attempts": attempt,
                                   "frames": len(rec["frames"])})
        report["landed"].append(rec["id"])
    return report
