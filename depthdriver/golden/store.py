"""The golden archive: the checked-in record of the golden flows' live
runs on the reference PC. Unlike the bench and smoke stores — machine
records that live beside the host file and name their machine — this
one is a curated repo artifact: small, reviewed, and committed, so CI
can hold practice mode against it. It holds shapes only (suite.py says
what a shape is), never output files and never a picture's bytes.

Written atomically and checked against schemas/golden.schema.json on
write and on read, in the other stores' idiom. `DD_GOLDEN_FILE`
overrides the path (tests, and a capture that writes elsewhere before
the file is committed).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from depthdriver import PKG_DIR
from depthdriver.config.schema import validate

SCHEMA = "dd.golden/1"


def archive_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("DD_GOLDEN_FILE"):
        return Path(env["DD_GOLDEN_FILE"]).expanduser()
    return PKG_DIR / "golden" / "archive.json"


def validate_doc(doc: dict) -> list[str]:
    return validate(doc, "golden")


def load(path: Path | None = None) -> dict | None:
    """The archive document, or None when no capture has been committed
    yet — a state the check reports plainly rather than failing as a
    broken file."""
    path = path or archive_path()
    if not path.is_file():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("flows"), dict):
        raise ValueError(f"{path.name}: not a golden archive (schema {SCHEMA})")
    doc.setdefault("schema", SCHEMA)
    problems = validate_doc(doc)
    if problems:
        raise ValueError(f"{path.name}: " + "; ".join(problems[:3]))
    return doc


def record(doc: dict, path: Path | None = None) -> dict:
    """Write a captured archive. Checked against the schema before
    anything is written, so a malformed shape fails here, at the
    write, in plain words."""
    path = path or archive_path()
    problems = validate_doc(doc)
    if problems:
        raise ValueError("golden archive: " + "; ".join(problems[:3]))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return doc
