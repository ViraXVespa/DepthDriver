#!/usr/bin/env python3
"""Fail when a VRAM figure restated in the hardware profiles or docs/VRAM.md
disagrees with workflows/catalog.yaml.

The catalog is the one place a setup's peak lives: `vram_mib` when a real run
measured it, `vram_est_mib` (the top of the estimate) while it is still an
estimate. The profiles' why lines and docs/VRAM.md restate those numbers in
prose, and the restatements drifted once already — the 12 GB and 24 GB
profiles quoted a pre-int8 Direct3D peak long after the catalog moved on.
This guard is the check that keeps the copies honest:

- Every figure is paired with the setup named nearest before it on the same
  line (the alias table below is how prose names map to catalog ids).
- A `N,NNN MiB` figure must equal the catalog number exactly.
- A `N.N GB` figure passes when either reading of "GB" (MiB/1000 or
  MiB/1024 — the prose has used both) lands within 3% of the catalog number.
  That absorbs the rounding in a two-decimal GB figure; the drift this guard
  exists to catch is far larger.
- A `N-N GB` range is an estimate: its top end is compared the same way (the
  catalog's estimate is the top of the range by convention).
- A MiB figure on a line that names no known setup fails: a peak that does
  not travel with its setup's name is exactly how the drift hid. A figure
  paired with a setup the catalog carries no number for fails too — the
  number was invented, or the catalog row is missing its measurement.

Run by tools/check_pr.py; run it by hand with `python tools/vram_check.py`.
"""
from __future__ import annotations

import re
import sys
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
}

MIB_RE = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)\s*MiB")
RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*GB")
GB_RE = re.compile(r"(\d+\.\d+)\s*GB")


def catalog_numbers() -> dict[str, int | None]:
    """Catalog id -> the number prose must agree with: the measured peak, or
    the estimate's top end while nothing is measured, or None."""
    doc = yamlio.load(REPO / "workflows" / "catalog.yaml")
    out: dict[str, int | None] = {}
    for row in doc["workflows"]:  # type: ignore[index]
        out[row["id"]] = row.get("vram_mib") or row.get("vram_est_mib")
    return out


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


def _gb_agrees(gb: float, catalog_mib: int) -> bool:
    """Either reading of a prose GB figure within tolerance of the catalog."""
    return any(abs(gb * per - catalog_mib) <= GB_TOLERANCE * catalog_mib
               for per in (1000, 1024))


def check_line(line: str, numbers: dict[str, int | None],
               table: list[tuple[str, str]]) -> list[str]:
    """The problems on one line (empty list = the line agrees with the catalog)."""
    problems: list[str] = []
    named = _named_before(line, table)

    def setup_for(pos: int) -> str | None:
        before = [(end, wid) for end, wid in named if end <= pos]
        return max(before)[1] if before else None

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


def check_file(path: Path, numbers: dict[str, int | None],
               table: list[tuple[str, str]]) -> list[str]:
    out: list[str] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for problem in check_line(line, numbers, table):
            out.append(f"{path.relative_to(REPO)}:{lineno}: {problem}")
    return out


def main() -> int:
    numbers = catalog_numbers()
    table = _alias_table(numbers)
    files = sorted((REPO / "profiles").glob("*.toml")) + [REPO / "docs" / "VRAM.md"]
    problems: list[str] = []
    for path in files:
        problems += check_file(path, numbers, table)
    for problem in problems:
        print(f"vram_check: {problem}")
    if problems:
        print(f"vram_check: {len(problems)} figure(s) disagree with workflows/catalog.yaml")
        return 1
    print("vram_check: every VRAM figure in the profiles and docs/VRAM.md agrees with the catalog")
    return 0


if __name__ == "__main__":
    sys.exit(main())
