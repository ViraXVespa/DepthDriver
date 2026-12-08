#!/usr/bin/env python3
"""Print the field notes' route cards: the list, one note's card, a digest.

docs/field-notes/routes.yaml is the machine-readable index of the field
notes, and this is its reader — so a worker (human or agent) can find the
note that matches the work in front of them without opening the YAML raw:

    python tools/field_notes.py                  # every note, by area
    python tools/field_notes.py practice/traps   # one note's card
    python tools/field_notes.py traps            # a bare name works when it is unambiguous
    python tools/field_notes.py practice/traps --digest   # that note's headings, with line numbers
    python tools/field_notes.py --digest         # every note's read-when and section count

The pattern follows GameRight's route-card reader (its look route
command): routes name the docs, a card says what to read and when, and a
topic with no card is a new or undocumented one — plan it, do not guess.
The guard that keeps the routes, the index, and the folder in agreement
is check_field_notes() in tools/docs_check.py (the load-graph counterpart).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from depthdriver import yamlio  # noqa: E402

NOTES_DIR = Path("docs") / "field-notes"


def entries(root: Path = REPO) -> list[dict]:
    """The routes entries, in routes order: file, read_when, status."""
    routes = yamlio.load(root / NOTES_DIR / "routes.yaml")
    return [e for e in (routes.get("notes") or []) if isinstance(e, dict)]


def _name(entry: dict) -> str:
    """A note's card name: its area path without the .md (practice/traps)."""
    return str(entry.get("file") or "").removesuffix(".md")


def _find(name: str, all_entries: list[dict]) -> dict | None:
    for entry in all_entries:
        if _name(entry) == name:
            return entry
    matches = [e for e in all_entries if Path(str(e.get("file") or "")).stem == name]
    return matches[0] if len(matches) == 1 else None


def _header(root: Path, entry: dict) -> tuple[str, str, int]:
    """(status, read_when, section count) read from the note itself."""
    path = root / NOTES_DIR / str(entry.get("file") or "")
    if not path.is_file():
        return "", "", 0
    status = read_when = ""
    sections = 0
    in_fence = False
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("##"):
            sections += 1
        elif line.startswith("Status:"):
            status = line.partition(":")[2].strip()
        elif line.startswith("Read when:"):
            read_when = line.partition(":")[2].strip()
    return status, read_when, sections


def listing_lines(root: Path = REPO) -> list[str]:
    all_entries = entries(root)
    lines = ["# field notes in docs/field-notes/routes.yaml"]
    area = None
    for entry in all_entries:
        entry_area = _name(entry).partition("/")[0]
        if entry_area != area:
            area = entry_area
            lines.append(f"area\t{area}")
        lines.append(f"note\t{_name(entry)}\t{entry.get('read_when') or ''}")
    lines.append("next\tpass a note name for its card, or --digest for every note's outline")
    return lines


def card_lines(name: str, root: Path = REPO) -> tuple[list[str], bool]:
    all_entries = entries(root)
    entry = _find(name, all_entries)
    if entry is None:
        known = ", ".join(sorted(_name(e) for e in all_entries))
        return [
            f'No note "{name}" in routes.yaml.',
            f"Notes: {known or 'none'}",
            "A note with no route is a new or undocumented topic: plan it, do not guess.",
        ], False
    status, _read_when, sections = _header(root, entry)
    rel = (NOTES_DIR / str(entry.get("file") or "")).as_posix()
    lines = [
        f"note\t{_name(entry)}\t{rel}",
        f"status\t{status or entry.get('status') or ''}",
        f"read_when\t{entry.get('read_when') or ''}",
        f"sections\t{sections} sections",
        f"read\t{rel} now (this note)",
    ]
    siblings = [
        Path(str(e.get("file") or "")).stem
        for e in all_entries
        if e is not entry and _name(e).partition("/")[0] == _name(entry).partition("/")[0]
    ]
    if siblings:
        lines.append(
            "also\tsibling notes in this area only if the task names them: "
            + ", ".join(siblings))
    return lines, True


def digest_lines(name: str | None = None, root: Path = REPO) -> tuple[list[str], bool]:
    all_entries = entries(root)
    if name is None:
        lines = []
        for entry in all_entries:
            _status, read_when, sections = _header(root, entry)
            rel = (NOTES_DIR / str(entry.get("file") or "")).as_posix()
            lines.append(f"{rel}\t{read_when or 'Read when: (none)'}\t{sections} sections")
        return lines, True
    entry = _find(name, all_entries)
    if entry is None:
        return card_lines(name, root)[0], False
    path = root / NOTES_DIR / str(entry.get("file") or "")
    if not path.is_file():
        return [f"{(NOTES_DIR / str(entry.get('file') or '')).as_posix()}\t(missing)"], False
    lines = [(NOTES_DIR / str(entry.get("file") or "")).as_posix()]
    in_fence = False
    for number, line in enumerate(
            path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("#") or line.startswith(("Status:", "Read when:")):
            lines.append(f"  L{number}\t{line.strip()[:110]}")
    return lines, True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="field_notes",
        description="Print the field notes' route cards from docs/field-notes/routes.yaml.")
    parser.add_argument("note", nargs="?", help="A note's card name (practice/traps) or bare name (traps).")
    parser.add_argument("--digest", action="store_true",
                        help="With a note: its headings with line numbers. "
                             "Without: every note's read-when and section count.")
    args = parser.parse_args(argv)
    if args.digest:
        lines, ok = digest_lines(args.note)
    elif args.note:
        lines, ok = card_lines(args.note)
    else:
        lines, ok = listing_lines(), True
    for line in lines:
        print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
