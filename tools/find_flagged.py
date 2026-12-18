#!/usr/bin/env python3
"""Name the exact words in your own text that trip the release check's game-word guard.

    python tools/find_flagged.py FILE [FILE ...]   # files or folders
    python tools/find_flagged.py --text "some words"
    python tools/find_flagged.py --stdin < draft.txt
    python tools/find_flagged.py --all             # everything git would publish

The release check (tools/release_check.py) keeps its game-word list hashed —
tools/denylist.sha256 — so the words themselves are never published, and its
failure can only say that SOME phrase on a line tripped the list, as
`<hashed word #xxxxxxxx>`. On a long line that leaves the writer bisecting
word groups against the hash by hand; it happened twice in one night (PR
#379: a file name whose two halves form a listed pair; PR #396: a smoke note
that named the game).

This tool is that bisect as one command. It runs the guard's own two readings
of a line (lowered, and camelCase split) over your text and reports the spans
— quoted from your text, with file, line and columns — whose words hash to a
list entry, or that appear on your local plain list (.depthdriver-denylist).
It never prints the list: every word it shows came out of the text you
pointed it at.

Exit status: 0 when nothing is flagged, 1 when a span trips the guard,
2 for a usage error (an unknown guard, a missing file). A span on a line
carrying `release-check: allow` is listed but does not fail the run, exactly
as the check itself treats it.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent


def _load_release_check():
    spec = importlib.util.spec_from_file_location("release_check", HERE / "release_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rc = _load_release_check()

RUN = re.compile(r"[A-Za-z0-9]+")


class Hit(NamedTuple):
    start: int  # offset into the line, inclusive
    end: int    # offset into the line, exclusive
    gram: str   # the lowered words, joined by one space, as the guard reads them
    kind: str   # "hashed" (the committed list) or "plain" (the local list)


def _joined_tokens(line: str) -> list[tuple[str, int, int]]:
    """(lowered token, start, end) for the guard's plain reading of a line:
    the whole line lowered, tokens are [a-z0-9]+ runs. Spans are offsets into
    the original line, mapped back character by character so a character
    whose lowercase form is longer cannot shift them."""
    lowered_parts: list[str] = []
    index_map: list[int] = []
    for i, ch in enumerate(line):
        low = ch.lower()
        lowered_parts.append(low)
        index_map.extend([i] * len(low))
    lowered = "".join(lowered_parts)
    return [(m.group(), index_map[m.start()], index_map[m.end() - 1] + 1)
            for m in rc.TOKEN.finditer(lowered)]


def _split_tokens(line: str) -> list[tuple[str, int, int]]:
    """The guard's camelCase reading: a run like MyGame also counts as the
    tokens my + game. Split before an uppercase letter that follows a
    lowercase one — exactly where the guard's regex puts its space."""
    out: list[tuple[str, int, int]] = []
    for m in RUN.finditer(line):
        run = m.group()
        cuts = [0] + [i for i in range(1, len(run))
                      if run[i].isupper() and run[i - 1].islower()] + [len(run)]
        for a, b in zip(cuts, cuts[1:]):
            out.append((run[a:b].lower(), m.start() + a, m.start() + b))
    return out


def line_hits(line: str, hashed: set[str], plain: set[str]) -> list[Hit]:
    """Every span of the line the game-word guard would flag — the same two
    readings and the same 1-3 word groups as release_check.word_hits, but
    keeping the span in the line instead of a hash prefix."""
    hits: dict[tuple[int, int, str], Hit] = {}
    for tokens in (_joined_tokens(line), _split_tokens(line)):
        for n in (1, 2, 3):
            for i in range(len(tokens) - n + 1):
                gram = " ".join(t[0] for t in tokens[i:i + n])
                kind = "plain" if gram in plain else "hashed" if rc._h(gram) in hashed else None
                if kind:
                    start, end = tokens[i][1], tokens[i + n - 1][2]
                    hits[(start, end, gram)] = Hit(start, end, gram, kind)
    return sorted(hits.values(), key=lambda h: (h.start, -(h.end - h.start), h.gram))


def scan_text(text: str, hashed: set[str], plain: set[str]) -> list[tuple[int, str, list[Hit]]]:
    """(line number, line, hits) for each line of text that trips the guard."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        hits = line_hits(line, hashed, plain)
        if hits:
            out.append((n, line, hits))
    return out


GUARDS = ("game-words",)


def _load_guard(name: str) -> tuple[set[str], set[str]]:
    if name == "game-words":
        hashed, plain, _ = rc.load_words()
        return hashed, plain
    raise ValueError(name)


def _display(path: Path) -> str:
    try:
        return path.resolve().relative_to(rc.REPO).as_posix()
    except ValueError:
        return str(path)


def _files_from(path: Path) -> list[Path]:
    if path.is_dir():
        return sorted(p for p in path.rglob("*") if p.is_file() and ".git" not in p.parts)
    return [path]


def main(argv: list[str]) -> int:
    guard = "game-words"
    texts: list[tuple[str, str]] = []
    paths: list[Path] = []
    args = list(argv)
    while args:
        a = args.pop(0)
        if a in ("--guard", "--text"):
            if not args:
                print(f"find_flagged: {a} needs a value")
                return 2
            value = args.pop(0)
            if a == "--guard":
                guard = value
            else:
                texts.append(("<text>", value))
        elif a == "--stdin":
            texts.append(("<stdin>", sys.stdin.read()))
        elif a == "--all":
            paths.extend(rc.files())
        elif a.startswith("--"):
            print(f"find_flagged: unknown option {a}")
            return 2
        else:
            paths.append(Path(a))
    if guard not in GUARDS:
        print(f"find_flagged: unknown guard {guard!r} (known: {', '.join(GUARDS)})")
        return 2
    hashed, plain = _load_guard(guard)

    files: list[Path] = []
    for p in paths:
        if not p.exists():
            print(f"find_flagged: no such file: {p}")
            return 2
        files.extend(_files_from(p))

    flagged = 0
    allowed = 0
    places = 0

    def report(where: str, lineno: int, line: str, hits: list[Hit]) -> None:
        nonlocal flagged, allowed, places
        places += 1
        on_allow_line = rc.ALLOW in line
        for h in hits:
            if on_allow_line:
                allowed += 1
            else:
                flagged += 1
            span = line[h.start:h.end]
            if h.kind == "plain":
                why = f"on your local plain list ({rc.PLAIN.name})"
            else:
                why = "these words hash to an entry on the game-words list the release check keeps hashed"
            note = " (the line carries release-check: allow, so the check lists it but does not fail)" if on_allow_line else ""
            print(f"{where}:{lineno}: {span!r} (columns {h.start + 1}-{h.end}) — {why}{note}")

    for where, text in texts:
        for lineno, line, hits in scan_text(text, hashed, plain):
            report(where, lineno, line, hits)
    for path in files:
        if path.resolve() == rc.HASHES.resolve():
            continue  # the guard never scans its own list
        if _display(path) in rc.GAME_WORD_EXEMPT_FILES:
            print(f"{_display(path)}: exempt from the game-word guard by ruling "
                  f"(release_check.GAME_WORD_EXEMPT_FILES); the guard does not scan it")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # not text; the guard skips it the same way
        for lineno, line, hits in scan_text(text, hashed, plain):
            report(_display(path), lineno, line, hits)

    if flagged:
        print(f"find_flagged: {flagged} flagged span(s) in {places} line(s)")
        return 1
    if allowed:
        print(f"find_flagged: nothing that fails the check ({allowed} span(s) on release-check: allow lines)")
        return 0
    print("find_flagged: nothing flagged")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
