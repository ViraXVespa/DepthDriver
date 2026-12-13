"""The size store: this machine's record of the batches it ran. It lives
beside the host file (never in a repo — it names a machine and its card),
in the benchmark store's style: one JSON document with a schema id,
written atomically, holding only real entries.

The document holds every batch (`batches`, oldest first); a batch holds,
per pair and ask, every run (seed, verdict, wall time, peak VRAM, the
judge's measurements, the draw-size quality reading, the verbatim
request, and the kept pictures' references) plus the ask's aggregated
scores. The shape is declared in schemas/sizes.schema.json and checked
on write and on read through the one validator below; the schema is
additive, so a store written by a later DepthDriver with more fields
still loads here.

Kept pictures live in size-artifacts/<batch>/<pair>/<ask>/ beside the
store — each run's made picture and its finished draw-size picture, kept
for side-by-side comparison. Entries reference them by paths relative
to the store's home; a batch whose folder was deleted by hand reads as
a note, not an error.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from depthdriver.config.host import host_path
from depthdriver.config.schema import validate

SCHEMA = "dd.sizes/1"


def store_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("DD_SIZES_FILE"):
        return Path(env["DD_SIZES_FILE"]).expanduser()
    return host_path(env).parent / "sizes.json"


def artifacts_root(path: Path | None = None) -> Path:
    path = path or store_path()
    return path.parent / "size-artifacts"


def validate_doc(doc: dict) -> list[str]:
    return validate(doc, "sizes")


def load(path: Path | None = None) -> dict:
    path = path or store_path()
    if not path.is_file():
        return {"schema": SCHEMA, "batches": []}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name}: not a size store (schema {SCHEMA})") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("batches"), list):
        raise ValueError(f"{path.name}: not a size store (schema {SCHEMA})")
    doc.setdefault("schema", SCHEMA)
    problems = validate_doc(doc)
    if problems:
        raise ValueError(f"{path.name}: " + "; ".join(problems[:3]))
    return doc


def record(batch: dict, path: Path | None = None) -> dict:
    """Append one finished batch and save. Returns the saved batch. The
    batch is checked against the schema before anything is written, so a
    bad verdict word fails here, at the write, in plain words.

    A store that will not load is left untouched. The finished batch is
    not written over a file a person can still repair."""
    path = path or store_path()
    doc = load(path)
    doc["batches"] = [b for b in doc["batches"] if b.get("id") != batch.get("id")]
    doc["batches"].append(batch)
    problems = validate_doc(doc)
    if problems:
        raise ValueError("size batch: " + "; ".join(problems[:3]))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return batch


def latest(doc: dict) -> dict | None:
    batches = (doc or {}).get("batches") or []
    return batches[-1] if batches else None
