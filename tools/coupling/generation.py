# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
from __future__ import annotations
import re
from pathlib import Path
from .gitops import _git


# The generated copy's mark (DD #3183): the coupling tool's one
# home is the coupled GameRight tree; every other coupled tree
# carries a copy the pull's own machinery generates from that
# source — setup writes it, advance refreshes it when the source
# moved, status reads its drift. The mark is the copy's whole
# declaration: one comment line naming the source partner,
# inserted by the generation and read back by it. A tree whose
# entry carries no mark is a source standing (the home tree
# itself, or a tree not yet re-homed) and is never generated over.
_MARK = ("# GENERATED from the coupled {partner} tree — written by "
         "tools/coupling.py setup, refreshed by advance; never edit "
         "this copy. The tool's one home is the {partner} tree "
         "(DD #3183).")
_MARK_RE = re.compile(
    r"^# GENERATED from the coupled (?P<partner>\S+) tree — ", re.M)

ENTRY = Path("tools") / "coupling.py"
PIECES = Path("tools") / "coupling"


def mark_line(partner: str) -> str:
    return _MARK.format(partner=partner)


def source_partner(root: Path) -> str | None:
    """The partner this tree's tool copy is generated from, read
    from the entry's mark — or None where no mark stands."""
    entry = root / ENTRY
    if not entry.is_file():
        return None
    try:
        text = entry.read_text(encoding="utf-8")
    except OSError:
        return None
    match = _MARK_RE.search(text)
    return match.group("partner") if match else None


def source_carries_form(source_tree: Path) -> bool:
    """Whether the source tree carries the generated form itself
    — this piece standing in its tools/coupling/, with the
    generation wiring standing in its setup and partners pieces.
    The wiring is part of the form's substance, and the gate
    reads the whole form, not its marker piece: a source carrying
    this piece alone would open the gate, and the first refresh
    would render the wiring away — after which no verb could
    refresh the copy or read its drift, a silent one-way
    degradation. A source that predates the form is not generated
    from: the copy stands as committed and the verbs name the
    standing, the same shape as the package derivation's
    unchecked case. Generation from a formless source would
    write the form away."""
    pieces = source_tree / PIECES
    if not (pieces / "generation.py").is_file():
        return False
    for name in ("setup.py", "partners.py"):
        try:
            text = (pieces / name).read_text(encoding="utf-8")
        except OSError:
            return False
        if "from .generation import" not in text:
            return False
    return True


def _marked(text: str, partner: str) -> str:
    """The source content with the mark inserted: after the
    shebang where one stands, else at the head of the file."""
    mark = mark_line(partner) + "\n"
    if text.startswith("#!"):
        head, _, rest = text.partition("\n")
        return head + "\n" + mark + rest
    return mark + text


def _source_files(source_tree: Path) -> list[Path]:
    """The tool's files in the source tree, as paths relative to
    it: the entry, then the pieces in name order."""
    files = []
    if (source_tree / ENTRY).is_file():
        files.append(ENTRY)
    pieces = source_tree / PIECES
    if pieces.is_dir():
        files += [PIECES / path.name
                  for path in sorted(pieces.glob("*.py"))]
    return files


def render_generated(source_tree: Path,
                     partner: str) -> dict[str, str]:
    """The generated copy's content, by repo-relative path: each
    of the source's tool files with the mark applied. This is the
    comparison's one form — the drift read and the write render
    the same bytes, so a copy the machinery wrote reads current
    until the source moves."""
    rendered = {}
    for rel in _source_files(source_tree):
        text = (source_tree / rel).read_text(encoding="utf-8")
        rendered[rel.as_posix()] = _marked(text, partner)
    return rendered


def generated_drift(root: Path, source_tree: Path,
                    partner: str) -> list[str]:
    """The generated copy's drift: the repo-relative paths whose
    standing content differs from the source's current render —
    a differing file, a missing file, or a piece the source no
    longer carries. Empty is current."""
    rendered = render_generated(source_tree, partner)
    drift = []
    for rel, text in rendered.items():
        path = root / rel
        if not path.is_file() or \
                path.read_text(encoding="utf-8") != text:
            drift.append(rel)
    pieces = root / PIECES
    if pieces.is_dir():
        for path in sorted(pieces.glob("*.py")):
            rel = (PIECES / path.name).as_posix()
            if rel not in rendered:
                drift.append(rel)
    return drift


def write_generated(root: Path, source_tree: Path,
                    partner: str) -> list[str]:
    """Write the generated copy: the render, file by file, where
    the standing content differs (and remove a piece the source
    no longer carries). Returns the paths written or removed —
    empty when the copy already stands current."""
    rendered = render_generated(source_tree, partner)
    written = []
    for rel, text in rendered.items():
        path = root / rel
        if not path.is_file() or \
                path.read_text(encoding="utf-8") != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            written.append(rel)
    pieces = root / PIECES
    if pieces.is_dir():
        for path in sorted(pieces.glob("*.py")):
            rel = (PIECES / path.name).as_posix()
            if rel not in rendered:
                path.unlink()
                written.append(rel)
    return written


def source_head(source_tree: Path) -> str:
    _, head = _git(source_tree, "rev-parse", "--short", "HEAD")
    return head
