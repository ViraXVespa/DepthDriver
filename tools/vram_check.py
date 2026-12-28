#!/usr/bin/env python3
"""Keep the VRAM figures restated in the hardware profiles and docs/VRAM.md
equal to workflows/catalog.yaml — written by machine, not restated by hand.

The catalog is the one place a setup's peak lives: `vram_mib` when a real run
measured it, `vram_est_mib` (the top of the estimate) while it is still an
estimate. The profiles' why lines and docs/VRAM.md restate those numbers in
prose, and the restatements drifted once already — the 12 GB and 24 GB
profiles quoted a pre-int8 Direct3D peak long after the catalog moved on.
Until issue #2110 the copies were maintained by hand, with this guard as the
only thing keeping them honest; now the figures are generated:

- `python tools/vram_check.py --write` rewrites every restated MiB figure in
  the profiles and docs/VRAM.md to the catalog's number, and recomputes the
  Fits cells of the VRAM.md table (below). It then runs the check, so one
  command leaves the tree agreeing, or names what it could not fix.
- `python tools/vram_check.py` on its own is the check, and it runs on
  every PR: it fails when a restated figure disagrees with the catalog, or
  a Fits cell disagrees with the fit computation.

Change the catalog, run the write, commit both — never restate a figure by
hand. What the write owns, and what stays prose:

- A `N,NNN MiB` figure is a restatement of the catalog integer: the write
  renders it exactly and the check demands the exact number. Every figure is
  paired with the setup named nearest before it on the same line (the alias
  table below is how prose names map to catalog ids). A MiB figure on a line
  that names no known setup fails: a peak that does not travel with its
  setup's name is exactly how the drift hid. A figure paired with a setup
  the catalog carries no number for fails too — the number was invented, or
  the catalog row is missing its measurement. (Peak claims belong in MiB:
  the profiles once stated Klein's peak as a GB figure in their still lines
  while their multi-ref lines stated the same fact in MiB, and only the MiB
  form is a restatement the write can own.)
- A `N.N GB` figure is a prose reading, not a restatement: the write leaves
  it alone, and the check passes it when either reading of "GB" (MiB/1000 or
  MiB/1024 — the prose has used both) lands within 3% of the catalog number.
  That absorbs the rounding in a two-decimal GB figure; the drift this guard
  exists to catch is far larger. VRAM.md writes Qwen3-VL as 12.5 GB, the
  decimal reading of 12,502 MiB — a canonical render would falsify readings
  like that, so they stay hand prose under the tolerance.
- A `N-N GB` range is an estimate: its top end is compared the same way (the
  catalog's estimate is the top of the range by convention). The bottom end
  has no catalog source, so the write leaves ranges alone too.
- The VRAM.md table's Fits cells are the one derived verdict on the page:
  docs/VRAM.md is the 16 GB page, so the cell after a row's peak figure must
  read as profiles/16gb.toml's fit for that setup, computed by
  depthdriver.core.profiles.fit — the runner's own computation, whose
  TIGHT_SHARE exists to reproduce this table's labels (fits -> "Yes",
  tight -> "Yes, tight", too_big -> "No"). A fit state with no word in the
  table (a profile override naming one) exempts its row: the override is
  the profile saying it in the open, and the cell stays editorial.
"""
from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from depthdriver import yamlio  # noqa: E402

GB_TOLERANCE = 0.03

# How the prose names each setup (lowercase; matched case-insensitively).
# The longest name that ends nearest before a figure wins, so "Klein 4B edit"
# beats "Klein 4B". Every workflow id is also its own alias (docs name the
# tile and frames rows by id).
ALIASES: dict[str, list[str]] = {
    "qwen-int8": ["qwen image 2.1 int8", "qwen int8"],
    "qwen-bf16": ["qwen image bf16", "qwen bf16", "bf16 qwen"],
    "qwen-bf16-edit": ["qwen image bf16 edit"],
    "klein-base-4b": ["flux 2 klein base 4b", "flux 2 klein", "flux klein 4b",
                      "flux klein", "klein 4b", "klein"],
    "klein-base-4b-edit": ["klein 4b edit", "klein edit"],
    "flux3-klein": ["flux 3 image klein 5.6b", "flux 3 klein 5.6b", "flux 3 klein"],
    "flux3-klein-edit": ["flux 3 klein 5.6b edit", "flux 3 klein edit"],
    "zimage-turbo": ["z-image turbo", "z-image"],
    "krea2-turbo": ["krea 2 turbo", "krea"],
    "sdxl": ["stable diffusion xl", "sdxl"],
    "sdxl-turbo": ["stable diffusion xl turbo"],
    "sd15": ["stable diffusion 1.5"],
    "sd3": ["stable diffusion 3.5 medium", "stable diffusion 3.5"],
    "hunyuan-2.1": ["hunyuan3d 2.1", "hunyuan 2.1"],
    "hunyuan-2.0-mv": ["hunyuan3d 2.0 multi-view", "hunyuan3d 2.0"],
    "hunyuan-2.0-mv-turbo": ["hunyuan3d 2.0 turbo"],
    "pixal3d-mv": ["pixal3d"],
    "hi3d-int8": ["hi3d"],
    "direct3d-v3-1536": ["direct3d-v3", "direct3d"],
    "scunet-denoise": ["scunet"],
    "qwen3-vl-int8": ["qwen3-vl"],
    "wan2.2-ti2v-5b": ["wan 2.2 ti2v 5b", "wan 2.2 5b", "wan 2.2"],
    "stable-audio-3": ["stable audio 3", "stable audio"],
    "ace-step-1.5-turbo": ["ace-step 1.5 turbo", "ace-step"],
    "sam3-segment": ["sam 3.1", "sam 3", "sam3"],
    "ssd-1b": ["ssd-1b"],
}

MIB_RE = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)\s*MiB")
RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*GB")
GB_RE = re.compile(r"(\d+\.\d+)\s*GB")

# The VRAM.md table's words for the 16 GB profile's fit states.
FIT_CELLS = {"fits": "Yes", "tight": "Yes, tight", "too_big": "No"}


def catalog_numbers() -> dict[str, int | None]:
    """Catalog id -> the number prose must agree with: the measured peak, or
    the estimate's top end while nothing is measured, or None."""
    doc = yamlio.load(REPO / "workflows" / "catalog.yaml")
    out: dict[str, int | None] = {}
    for row in doc["workflows"]:  # type: ignore[index]
        out[row["id"]] = row.get("vram_mib") or row.get("vram_est_mib")
    return out


def catalog_rows() -> dict[str, dict]:
    """Catalog id -> its row, as the fit computation reads it."""
    doc = yamlio.load(REPO / "workflows" / "catalog.yaml")
    return {row["id"]: row for row in doc["workflows"]}  # type: ignore[index]


def baseline_profile() -> dict:
    """profiles/16gb.toml parsed: docs/VRAM.md is the 16 GB page, so its
    table's Fits cells judge against the baseline profile."""
    with open(REPO / "profiles" / "16gb.toml", "rb") as fh:
        return tomllib.load(fh)


def _alias_table(numbers: dict[str, int | None]) -> list[tuple[str, str]]:
    """(name, catalog id) pairs, longest name first so a longer name wins a
    shared start. Ids are their own aliases."""
    pairs = [(name, wid) for wid, names in ALIASES.items() for name in names]
    pairs += [(wid, wid) for wid in numbers]
    return sorted(pairs, key=lambda p: -len(p[0]))


def _named_before(line: str, table: list[tuple[str, str]]) -> list[tuple[int, str]]:
    """Every (end position, catalog id) where a known name occurs in the line."""
    low = line.lower()
    hits: list[tuple[int, str]] = []
    for name, wid in table:
        start = low.find(name)
        while start != -1:
            hits.append((start + len(name), wid))
            start = low.find(name, start + 1)
    return hits


def _setup_lookup(line: str, table: list[tuple[str, str]]):
    """setup_for(pos): the catalog id named nearest before a position."""
    named = _named_before(line, table)

    def setup_for(pos: int) -> str | None:
        before = [(end, wid) for end, wid in named if end <= pos]
        return max(before)[1] if before else None

    return setup_for


def _gb_agrees(gb: float, catalog_mib: int) -> bool:
    """Either reading of a prose GB figure within tolerance of the catalog."""
    return any(abs(gb * per - catalog_mib) <= GB_TOLERANCE * catalog_mib
               for per in (1000, 1024))


def check_line(line: str, numbers: dict[str, int | None],
               table: list[tuple[str, str]]) -> list[str]:
    """The problems on one line (empty list = the line agrees with the catalog)."""
    problems: list[str] = []
    setup_for = _setup_lookup(line, table)

    def compare(wid: str | None, shown: str, agrees: bool) -> None:
        if wid is None:
            problems.append(f"{shown} names no setup, so it cannot be checked "
                            "against the catalog — name the setup on the line")
            return
        want = numbers.get(wid)
        if want is None:
            problems.append(f"{shown} is given for {wid}, but the catalog carries "
                            "no peak for it — measure it and record it in the catalog, "
                            "or drop the figure")
        elif not agrees:
            problems.append(f"{shown} disagrees with the catalog: {wid} is {want:,} MiB there")

    claimed: list[tuple[int, int]] = []
    for m in RANGE_RE.finditer(line):
        claimed.append(m.span())
        top = float(m.group(2))
        wid = setup_for(m.start())
        if wid is None:
            continue  # a range naming no setup (a card size, Blender) is not a peak claim
        want = numbers.get(wid)
        compare(wid, f"the range {m.group(0)!r}", want is not None and _gb_agrees(top, want))
    for m in GB_RE.finditer(line):
        if any(s <= m.start() < e for s, e in claimed):
            continue
        claimed.append(m.span())
        wid = setup_for(m.start())
        if wid is None:
            continue  # a GB mention naming no setup is prose, not a peak claim
        want = numbers.get(wid)
        compare(wid, f"{m.group(0)!r}", want is not None and _gb_agrees(float(m.group(1)), want))
    for m in MIB_RE.finditer(line):
        value = int(m.group(1).replace(",", ""))
        wid = setup_for(m.start())
        compare(wid, f"{m.group(0)!r}", numbers.get(wid or "") == value)
    return problems


def sync_line(line: str, numbers: dict[str, int | None],
              table: list[tuple[str, str]]) -> tuple[str, int]:
    """The line with every restated MiB figure rendered from the catalog, and
    how many figures were rewritten. GB figures and ranges are prose readings
    and stay as written; a figure whose setup carries no catalog number stays
    too — the check names it, the write cannot invent its number."""
    setup_for = _setup_lookup(line, table)
    edits: list[tuple[int, int, str]] = []
    for m in MIB_RE.finditer(line):
        want = numbers.get(setup_for(m.start()) or "")
        if want is None:
            continue
        canon = f"{want:,}"
        if m.group(1) != canon:
            edits.append((m.start(1), m.end(1), canon))
    out: list[str] = []
    last = 0
    for start, end, text in edits:
        out.append(line[last:start])
        out.append(text)
        last = end
    out.append(line[last:])
    return "".join(out), len(edits)


def _fits_expectation(line: str, numbers: dict[str, int | None],
                      table: list[tuple[str, str]], profile: dict,
                      rows: dict[str, dict]) -> tuple[int, str, str] | None:
    """(Fits cell index, expected word, catalog id) for a VRAM.md table row,
    or None when the line is not a judged row: not a table row, no MiB peak
    figure, the peak's setup carries no catalog number, or its fit state has
    no word in the table (an override naming one exempts the row)."""
    if not line.lstrip().startswith("|"):
        return None
    m = MIB_RE.search(line)
    if m is None:
        return None
    wid = _setup_lookup(line, table)(m.start())
    if wid is None or numbers.get(wid) is None:
        return None
    from depthdriver.core import profiles as profile_mod

    word = FIT_CELLS.get(profile_mod.fit(profile, rows[wid])["state"])
    if word is None:
        return None
    return line[:m.start()].count("|") + 1, word, wid


def check_fits(lines: list[str], numbers: dict[str, int | None],
               table: list[tuple[str, str]], profile: dict,
               rows: dict[str, dict]) -> list[str]:
    """The Fits-cell problems in docs/VRAM.md's table (empty = every cell
    reads as the 16 GB profile's fit for its row's setup)."""
    out: list[str] = []
    for lineno, line in enumerate(lines, 1):
        exp = _fits_expectation(line, numbers, table, profile, rows)
        if exp is None:
            continue
        idx, word, wid = exp
        cells = line.split("|")
        if idx >= len(cells):
            continue
        got = cells[idx].strip()
        if got != word:
            out.append(f"docs/VRAM.md:{lineno}: the Fits cell for {wid} reads "
                       f"{got!r}, but the 16 GB profile's fit is {word!r} — "
                       "run python tools/vram_check.py --write")
    return out


def sync_fits_cell(line: str, numbers: dict[str, int | None],
                   table: list[tuple[str, str]], profile: dict,
                   rows: dict[str, dict]) -> tuple[str, bool]:
    """The line with its Fits cell recomputed, and whether it changed."""
    exp = _fits_expectation(line, numbers, table, profile, rows)
    if exp is None:
        return line, False
    idx, word, _wid = exp
    cells = line.split("|")
    if idx >= len(cells) or cells[idx].strip() == word:
        return line, False
    cells[idx] = f" {word} "
    return "|".join(cells), True


def check_file(path: Path, numbers: dict[str, int | None],
               table: list[tuple[str, str]]) -> list[str]:
    out: list[str] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for problem in check_line(line, numbers, table):
            out.append(f"{path.relative_to(REPO)}:{lineno}: {problem}")
    return out


def numbers_for(path: Path, numbers: dict[str, int | None], rows: dict[str, dict]) -> dict[str, int | None]:
    """The figures one file restates: a profile with peaks = "mps" restates
    the catalog's mps_mib where a setup has one (issue #3035)."""
    if path.suffix != ".toml":
        return numbers
    with open(path, "rb") as fh:
        doc = tomllib.load(fh)
    if doc.get("peaks") != "mps":
        return numbers
    return {wid: (rows.get(wid) or {}).get("mps_mib") or n for wid, n in numbers.items()}


def restating_files() -> list[Path]:
    return sorted((REPO / "profiles").glob("*.toml")) + [REPO / "docs" / "VRAM.md"]


def all_problems(numbers: dict[str, int | None], table: list[tuple[str, str]],
                 profile: dict, rows: dict[str, dict]) -> list[str]:
    problems: list[str] = []
    for path in restating_files():
        problems += check_file(path, numbers_for(path, numbers, rows), table)
    vram_lines = (REPO / "docs" / "VRAM.md").read_text(encoding="utf-8").splitlines()
    problems += check_fits(vram_lines, numbers, table, profile, rows)
    return problems


def sync_text(text: str, numbers: dict[str, int | None],
              table: list[tuple[str, str]], profile: dict,
              rows: dict[str, dict], fits: bool) -> tuple[str, int, int]:
    """The text with every restated figure rendered from the catalog (and,
    when fits is set, the table's Fits cells recomputed): the regenerated
    text, how many figures were rewritten, how many Fits cells."""
    figures = cells = 0
    out: list[str] = []
    for line in text.split("\n"):
        line, n = sync_line(line, numbers, table)
        figures += n
        if fits:
            line, changed = sync_fits_cell(line, numbers, table, profile, rows)
            cells += 1 if changed else 0
        out.append(line)
    return "\n".join(out), figures, cells


def write_all(numbers: dict[str, int | None], table: list[tuple[str, str]],
              profile: dict, rows: dict[str, dict]) -> list[str]:
    """Rewrite the restated figures (and VRAM.md's Fits cells) in place;
    returns one note per file that changed."""
    notes: list[str] = []
    for path in restating_files():
        text = path.read_text(encoding="utf-8")
        new, figures, cells = sync_text(text, numbers_for(path, numbers, rows), table, profile, rows,
                                        fits=path.name == "VRAM.md")
        if figures or cells:
            path.write_text(new, encoding="utf-8")
            parts = []
            if figures:
                parts.append(f"{figures} figure(s)")
            if cells:
                parts.append(f"{cells} Fits cell(s)")
            notes.append(f"rewrote {' and '.join(parts)} in {path.relative_to(REPO)}")
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check the restated VRAM figures against the catalog, "
                    "or rewrite them from it.")
    parser.add_argument("--write", action="store_true",
                        help="rewrite the restated MiB figures and docs/VRAM.md's "
                             "Fits cells from the catalog, then run the check")
    args = parser.parse_args()
    numbers = catalog_numbers()
    table = _alias_table(numbers)
    profile = baseline_profile()
    rows = catalog_rows()
    if args.write:
        for note in write_all(numbers, table, profile, rows):
            print(f"vram_check: {note}")
    problems = all_problems(numbers, table, profile, rows)
    for problem in problems:
        print(f"vram_check: {problem}")
    if problems:
        print(f"vram_check: {len(problems)} figure(s) disagree with workflows/catalog.yaml")
        return 1
    print("vram_check: every VRAM figure in the profiles and docs/VRAM.md agrees with the catalog")
    return 0


if __name__ == "__main__":
    sys.exit(main())
