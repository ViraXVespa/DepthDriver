"""The record grammar: the pure vocabulary every layer speaks.

An id built from a name (`slug`), the record timestamp (`now`),
the moment words a citation writes (`format_time`, `parse_time`),
and the citation itself (`citation`, `parse_citation`) — pure
functions, no state, no I/O, nothing imported from the package.

This module is the layer table's foundation row (issue #1794):
the store and the machinery both name records in these words, so
the grammar stands in neither layer. Any layer may import it; it
imports no layered module, and the import-direction guard
(tools/layer_check.py) judges an edge out of it as a violation.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

_CITE = re.compile(r"^(?P<id>[a-z0-9][a-z0-9_-]*)@(?P<at>.+)$")


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def slug(name: str) -> str:
    """An id from a name. Accents fold to ASCII (NFKD, combining marks
    dropped) and anything outside a-z and 0-9 becomes a dash.

    A name that still has letters or digits, but none that fold to
    ASCII, cannot build an id — pass one. A name with no letter or
    digit at all is refused as empty."""
    folded = unicodedata.normalize("NFKD", name.strip())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    if text:
        return text[:64]
    if any(unicodedata.category(ch).startswith(("L", "N")) for ch in name):
        raise ValueError("name has no ASCII letters or digits to build an id from. "
                         "Pass --id to choose one.")
    raise ValueError("name must contain a letter or number")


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


def citation(source_id: str, start: float, end: float | None = None) -> str:
    """The citable name of a moment (`the-id@01:23.5`) or a span of one
    source (`the-id@01:23.5-01:40`)."""
    if end is None:
        return f"{source_id}@{format_time(start)}"
    return f"{source_id}@{format_time(start)}-{format_time(end)}"


def parse_citation(text: str) -> tuple[str, float, float | None]:
    """(source id, start, end-or-None) from `the-id@MM:SS` or a span
    citation `the-id@MM:SS-MM:SS`."""
    m = _CITE.match(str(text).strip())
    if not m:
        raise ValueError(f"{text!r} is not a citation — the shape is "
                         "source-id@MM:SS, or source-id@MM:SS-MM:SS for a span")
    at = m.group("at")
    if "-" in at:
        start_s, end_s = at.split("-", 1)
        start, end = parse_time(start_s), parse_time(end_s)
        if end < start:
            raise ValueError(f"{text!r} names a span that ends before it starts")
        return m.group("id"), start, end
    return m.group("id"), parse_time(at), None
