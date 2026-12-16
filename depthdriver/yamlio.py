"""YAML in and out. PyYAML is the one hard dependency besides Pillow."""
from __future__ import annotations

import codecs
from pathlib import Path

try:
    import yaml
except ImportError as exc:  # pragma: no cover - the message is the point
    raise SystemExit("DepthDriver needs PyYAML: pip install -r requirements.txt") from exc


def _decode(raw: bytes) -> str:
    """File bytes to text, honouring a leading byte-order mark.

    These files are the user's own, and the ordinary Windows tools they get
    edited with (PowerShell's Out-File, older Notepad) write a BOM by
    default — UTF-16 included (issue #1855). Only a mark at the very start
    is a signature; a mark anywhere else is content and decodes as itself.
    Unmarked bytes are UTF-8 (utf-8-sig also lifts a UTF-8 mark); bytes no
    reading fits raise UnicodeDecodeError, which callers report in plain
    words — never a silent guess at some other encoding."""
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return raw.decode("utf-32")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def load(path: Path) -> object:
    return yaml.safe_load(_decode(path.read_bytes()))


def dumps(doc: object) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=140)
