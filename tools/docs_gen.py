#!/usr/bin/env python3
"""Generate the docs copies tools/docs_check.py guards, from their sources.

The copies were kept by hand as if derived: a source change obliged the
worker to find and update every copy in the same PR, and the copies
silently lagged until the guard was written (the style lock's `DD:lora`
titles had no row in the WORKFLOWS.md table; the docs said 13 starter
types while the templates shipped 14). Now each copy is rendered from
the place that owns the fact (issue #2109):

- **Starter-type counts.** The digits of every numbered claim the check
  guards, rewritten from the templates (`docs_check.starter_facts`).
  The numbers are the whole copy; the prose around them is untouched.
- **The shipped checklist's fixture copy.** A byte copy of the template,
  written instead of hand-copied.
- **Field-notes routes.** `docs/field-notes/routes.yaml` rendered from
  the notes folder: each note's own `Status:` / `Read when:` header is
  the source its route mirrors. Standing entries keep their order; a
  new note joins the end of its area's group; a vanished note's route
  goes.
- **Membership copies.** The WORKFLOWS.md title table, the TELEMETRY.md
  What-is-sent list, the MODELS.md model rows and the field-notes
  README index carry authored prose that lives nowhere else (what fills
  a title, what a report carries, a model's license). The generator
  owns those copies' set membership: it drops a row whose key left the
  source and adds a row for a key the source gained, and the prose
  already written, keyed by that key, is preserved untouched. A key
  with no prose yet gets a stub row naming itself a `docs-gen stub`,
  and tools/docs_check.py refuses a stub on sight — so the copy can no
  longer lag silently: the carry fails in the open until a person
  writes the prose in a pull request (the cli-table precedent).

The workflow-notes guard in docs_check is a prohibition on authored
text, not a copy; there is nothing to generate for it.

- `python tools/docs_gen.py` checks every copy against its render and
  fails when one differs.
- `python tools/docs_gen.py --write` rewrites the copies in place.

Regenerated in the change's own commit whenever a source moves (the
commit-time form, issue #2478); tools/docs_check.py adjudicates
every pull request.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import docs_check  # noqa: E402
from depthdriver import yamlio  # noqa: E402

STUB = docs_check.STUB_MARK

WORKFLOWS_MD = REPO / "docs" / "WORKFLOWS.md"
TELEMETRY_MD = REPO / "docs" / "TELEMETRY.md"
MODELS_MD = REPO / "docs" / "MODELS.md"
NOTES_DIR = REPO / "docs" / "field-notes"
ROUTES_YAML = NOTES_DIR / "routes.yaml"
NOTES_INDEX = NOTES_DIR / "README.md"

TITLES_HEADER = "| Title | Filled with |"
MODELS_HEADER = "| Model | Used for | License | Watch out for |"
INDEX_HEADER = "| Doc | Covers | Status |"
NOTE_PATH_RE = re.compile(r"`([\w.-]+/[\w./-]+\.md)`")
ENTRY_RE = re.compile(r"^- `([a-z_]+)`")


# ---------------------------------------------------------------- sources

def catalog() -> dict:
    return yamlio.load(REPO / "workflows" / "catalog.yaml")


def catalog_families() -> list[str]:
    return sorted({row.get("family") for row in catalog()["workflows"]  # type: ignore[index]
                   if row.get("family")})


def declared_title_families() -> set[str]:
    return {docs_check._title_family(t) for row in catalog()["workflows"]  # type: ignore[index]
            for t in (row.get("inputs") or [])
            if isinstance(t, str) and t.startswith("DD:")}


def telemetry_kinds() -> set[str]:
    """The event kinds the code sends — docs_check.check_telemetry's read."""
    sent: set[str] = set()
    for path in sorted((REPO / "depthdriver").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        sent |= set(re.findall(r'telemetry\.report\(\s*"([a-z_]+)"', text))
        if path.name == "telemetry.py":
            sent |= set(re.findall(r'report\(\s*"([a-z_]+)"', text))
    return sent


def note_files() -> list[str]:
    return sorted(
        {p.relative_to(NOTES_DIR).as_posix() for p in NOTES_DIR.rglob("*.md")}
        - {"README.md"})


def note_header(name: str) -> tuple[str, str]:
    """(read_when, status) from a note's own header lines."""
    head = (NOTES_DIR / name).read_text(encoding="utf-8").splitlines()[:6]
    read_when = next((line.split(":", 1)[1].strip() for line in head
                      if line.startswith("Read when:")), "")
    status = next((line.split(":", 1)[1].strip() for line in head
                   if line.startswith("Status:")), "")
    return read_when, status


def count_files() -> list[Path]:
    """The files docs_check.check_starters reads for numbered claims."""
    return [REPO / "README.md", REPO / "CONTRIBUTING.md",
            *sorted((REPO / "docs").rglob("*.md"))]


# ------------------------------------------------------- pure text renders

def _splice_groups(m: re.Match, values: tuple[tuple[int, int], ...]) -> str:
    """The match's text with the named groups' spans replaced by values."""
    text = m.group(0)
    out: list[str] = []
    last = 0
    for group, value in values:
        start, end = m.span(group)
        out.append(text[last:start - m.start()])
        out.append(str(value))
        last = end - m.start()
    out.append(text[last:])
    return "".join(out)


def render_counts(text: str, total: int, with_pixel: int) -> str:
    """The numbered starter-type claims in one document, at the truth."""
    text = docs_check.PAIR_RE.sub(
        lambda m: _splice_groups(m, ((1, with_pixel), (2, total))), text)
    return docs_check.COUNT_RE.sub(
        lambda m: _splice_groups(m, ((1, total),)), text)


def render_titles(text: str, declared: set[str]) -> str:
    """The WORKFLOWS.md title table at the catalog's declared families.

    A row survives while any title in its Title cell is still declared;
    a mention whose family left the catalog is dropped from the cell.
    A declared family no row names gets a stub row."""
    lines = text.split("\n")
    try:
        head = next(i for i, line in enumerate(lines)
                    if line.strip() == TITLES_HEADER)
    except StopIteration:
        return text
    indent = lines[head][:len(lines[head]) - len(lines[head].lstrip())]
    end = head + 1
    while end < len(lines) and lines[end].lstrip().startswith("|"):
        end += 1
    documented: set[str] = set()
    rows: list[str] = []
    for line in lines[head + 1:end]:
        if line.strip() == "|---|---|":
            rows.append(line)
            continue
        cells = line.split("|", 2)
        if len(cells) < 3:
            rows.append(line)
            continue
        mentions = re.findall(r"DD:[a-z0-9_]+", cells[1])
        if not mentions:
            rows.append(line)
            continue
        chunks = [c for c in cells[1].strip().split(", ") if c]
        kept = [c for c in chunks
                if any(docs_check._title_family(t) in declared
                       for t in re.findall(r"DD:[a-z0-9_]+", c))]
        if not kept:
            continue  # every title this row names left the catalog
        documented |= {docs_check._title_family(t) for c in kept
                       for t in re.findall(r"DD:[a-z0-9_]+", c)}
        if len(kept) == len(chunks):
            rows.append(line)
        else:
            rows.append(f"{cells[0]}| {', '.join(kept)} |{cells[2]}")
    for family in sorted(declared - documented):
        rows.append(f"{indent}| `DD:{family}` | {STUB} — what fills this "
                    f"title is not written yet |")
    lines[head + 1:end] = rows
    return "\n".join(lines)


def render_telemetry(text: str, sent: set[str]) -> str:
    """The TELEMETRY.md What-is-sent list at the kinds the code sends.

    An entry (its `- \\`kind\\`` line and indented continuations) survives
    while the code sends the kind; a kind the code gained gets a stub
    entry. Prose outside the entries is untouched."""
    head, sep, rest = text.partition("## What is sent")
    if not sep:
        return text
    section, sep2, tail = rest.partition("\n## ")
    lines = section.split("\n")
    starts = [i for i, line in enumerate(lines) if ENTRY_RE.match(line)]
    if not starts:
        return text
    # The entries stand contiguously: every line from the first entry to
    # the last entry's end is an entry line or an indented continuation.
    stop = starts[-1] + 1
    while stop < len(lines) and lines[stop].startswith("  "):
        stop += 1
    if any(not (ENTRY_RE.match(line) or line.startswith("  "))
           for line in lines[starts[0]:stop]):
        return text
    kept: list[str] = []
    listed: set[str] = set()
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else stop
        kind = ENTRY_RE.match(lines[start]).group(1)  # type: ignore[union-attr]
        if kind in sent:
            kept.extend(lines[start:end])
            listed.add(kind)
    for kind in sorted(sent - listed):
        kept.append(f"- `{kind}` — {STUB} — what this report carries is "
                    f"not written yet")
    lines[starts[0]:stop] = kept
    return head + sep + "\n".join(lines) + (sep2 + tail if sep2 else "")


def render_models(text: str, families: list[str]) -> str:
    """The MODELS.md table at the catalog's families: a family whose
    alias no row names gets a stub row. Rows are never dropped — the
    table also documents models no catalog family names."""
    lines = text.split("\n")
    try:
        head = next(i for i, line in enumerate(lines)
                    if line.strip() == MODELS_HEADER)
    except StopIteration:
        return text
    end = head + 1
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    rows = lines[head + 1:end]
    for family in families:
        alias = docs_check.MODEL_ROWS.get(family)
        if alias is None:
            continue  # no alias: docs_check names it; no row can be keyed
        if any(alias.lower() in row.lower() for row in rows):
            continue
        rows.append(f"| {alias} | {STUB} — what this model is used for "
                    f"is not written yet | {STUB} — the license is not "
                    f"written yet | |")
    lines[head + 1:end] = rows
    return "\n".join(lines)


def _yaml_scalar(value: str) -> str:
    """A YAML scalar for a header value: plain where plain is safe (the
    standing form), double-quoted where a plain scalar would misread."""
    if (value and "\n" not in value and "  " not in value
            and not re.search(r": | #|\t", value)
            and value[0] not in "-?:,[]{}#&*!|>'\"%@`"
            and not value.endswith((" ", ":"))):
        return value
    return json.dumps(value, ensure_ascii=False)


ROUTES_BANNER = (
    "# Machine-readable index of the field notes. One entry per note; the README\n"
    "# in this folder is the human index, grouped by area. Generated by\n"
    "# tools/docs_gen.py from the notes' own headers — do not edit by hand.\n"
    "# tools/docs_check.py fails when the routes, the index, and the files\n"
    "# disagree in any direction; tools/field_notes.py prints the list and one\n"
    "# note's card from this file.")


def order_routes(standing: list[str], found: list[str]) -> list[str]:
    """Standing routes keep their order; a new note joins the end of its
    area's group (a new area's group goes last); vanished notes go."""
    ordered = [name for name in standing if name in set(found)]
    placed = set(ordered)
    for name in sorted(set(found) - placed):
        area = name.split("/", 1)[0]
        group = [i for i, other in enumerate(ordered)
                 if other.split("/", 1)[0] == area]
        ordered.insert(group[-1] + 1 if group else len(ordered), name)
        placed.add(name)
    return ordered


def render_routes(standing: list[str],
                  headers: dict[str, tuple[str, str]]) -> str:
    """routes.yaml rendered from the notes' headers, in standing order."""
    out = [ROUTES_BANNER, "version: 1\n", "notes:"]
    for name in order_routes(standing, sorted(headers)):
        read_when, status = headers[name]
        out.append(f"  - file: {name}")
        out.append(f"    read_when: {_yaml_scalar(read_when)}")
        out.append(f"    status: {_yaml_scalar(status)}")
    return "\n".join(out) + "\n"


def render_notes_index(text: str, status_by_file: dict[str, str]) -> str:
    """The field-notes README's area tables at the routed notes.

    A row survives while its note is routed, with its Status cell at the
    route's status; its Covers prose is preserved. A routed note with
    no row gets a stub row in its area's table (a new area gets a new
    section, before 'Adding a note')."""
    lines = text.split("\n")
    seen: set[str] = set()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip() != INDEX_HEADER:
            out.append(line)
            i += 1
            continue
        out.append(line)
        i += 1
        while i < len(lines) and lines[i].startswith("|"):
            row = lines[i]
            i += 1
            if row.strip() == "|---|---|---|":
                out.append(row)
                continue
            cells = row.split("|")
            m = NOTE_PATH_RE.search(cells[1]) if len(cells) > 3 else None
            if m is None:
                out.append(row)
                continue
            name = m.group(1)
            if name not in status_by_file:
                continue  # the note left the routes; its row goes
            seen.add(name)
            if cells[3].strip() == status_by_file[name]:
                out.append(row)
            else:
                out.append(f"| {cells[1].strip()} | {cells[2].strip()} "
                           f"| {status_by_file[name]} |")
        # (stub rows for this table are added by the area pass below)
    lines = out
    missing = {name: status for name, status in status_by_file.items()
               if name not in seen}
    for name in sorted(missing):
        area = name.split("/", 1)[0]
        stub = (f"| `{name}` | {STUB} — what this note covers is not "
                f"written yet | {missing[name]} |")
        heading = next((i for i, line in enumerate(lines)
                        if line.startswith("## ")
                        and f"(`{area}/`)" in line), None)
        if heading is not None:
            head = next(i for i in range(heading, len(lines))
                        if lines[i].strip() == INDEX_HEADER)
            end = head + 1
            while end < len(lines) and lines[end].startswith("|"):
                end += 1
            lines[end:end] = [stub]
            continue
        block = [f"## {area.capitalize()} (`{area}/`)", "", INDEX_HEADER,
                 "|---|---|---|", stub, ""]
        anchor = next((i for i, line in enumerate(lines)
                       if line.startswith("## Adding a note")), len(lines))
        lines[anchor:anchor] = block
    return "\n".join(lines)


# ------------------------------------------------------------- file level

def renders() -> list[tuple[Path, bytes]]:
    """(path, rendered bytes) for every copy docs_check guards."""
    out: list[tuple[Path, bytes]] = []
    total, with_pixel = docs_check.starter_facts()
    for path in count_files():
        rendered = render_counts(path.read_text(encoding="utf-8"),
                                 total, with_pixel)
        out.append((path, rendered.encode("utf-8")))
    out.append((WORKFLOWS_MD, render_titles(
        WORKFLOWS_MD.read_text(encoding="utf-8"),
        declared_title_families()).encode("utf-8")))
    out.append((TELEMETRY_MD, render_telemetry(
        TELEMETRY_MD.read_text(encoding="utf-8"),
        telemetry_kinds()).encode("utf-8")))
    out.append((MODELS_MD, render_models(
        MODELS_MD.read_text(encoding="utf-8"),
        catalog_families()).encode("utf-8")))
    standing = [entry.get("file") for entry in
                (yamlio.load(ROUTES_YAML).get("notes") or [])
                if isinstance(entry, dict)]
    headers = {name: note_header(name) for name in note_files()}
    out.append((ROUTES_YAML, render_routes(standing, headers).encode("utf-8")))
    out.append((NOTES_INDEX, render_notes_index(
        NOTES_INDEX.read_text(encoding="utf-8"),
        {name: status for name, (_rw, status) in headers.items()}
    ).encode("utf-8")))
    template = REPO / docs_check.CHECKS_TEMPLATE
    out.append((REPO / docs_check.CHECKS_FIXTURE, template.read_bytes()))
    return out


def stale() -> list[tuple[Path, bytes]]:
    """The copies whose standing bytes differ from their render."""
    return [(path, data) for path, data in renders()
            if not path.is_file() or path.read_bytes() != data]


def check() -> int:
    behind = stale()
    for path, _data in behind:
        print(f"docs_gen: {path.relative_to(REPO)} differs from the "
              f"render of its source")
    if behind:
        print("docs_gen: run `python tools/docs_gen.py --write` to "
              "regenerate the copies")
        return 1
    print("docs_gen: every docs copy matches the render of its source "
          "(starter counts, the checklist copy, the field-notes routes "
          "and index, the title table, the telemetry list, the model rows)")
    return 0


def write() -> int:
    behind = stale()
    for path, data in behind:
        path.write_bytes(data)
        print(f"docs_gen: wrote {path.relative_to(REPO)}")
    if not behind:
        print("docs_gen: every docs copy already matches its render; "
              "nothing written")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Check (or --write) the generated docs copies "
                    "tools/docs_check.py guards.")
    ap.add_argument("--write", action="store_true",
                    help="rewrite the copies from their sources instead "
                         "of checking them")
    args = ap.parse_args()
    return write() if args.write else check()


if __name__ == "__main__":
    sys.exit(main())
