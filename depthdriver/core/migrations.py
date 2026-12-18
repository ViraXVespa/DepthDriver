"""The migration registry (issue #1948): how a project's versioned
documents are carried forward when a shape changes after release.

Every document a project carries stamps its shape: `schema: dd.type/1`
in a type file, `schema = "dd.config/1"` in depthdriver.toml, the marks
document's `dd.status/1`. The shipped JSON schema for each kind pins
the current version (the `const` on its `schema` property), so the
schemas are the one list of record for what "current" means. Until
this module there was no shared mechanism keyed on those stamps — only
one-off movers (the marks move-in, `dd data migrate-store`, the lists
rewrite in compat.py), each written for its one case.

The ruling the registry serves (Vira, 2026-12-13): before the January
1, 2027 release, renames remove the old names outright and no registry
step may exist for them — a change updates the project's files itself.
From release, an old shape keeps working only while supporting it
causes no friction, and is then converted by this one-time upgrade
path. So the registry ships empty: the first post-release rename
registers its step here, in the same change that bumps its kind's
schema const, and no step is ever written for a pre-release rename.

A step is a named function carrying one document of one kind from
version n to n+1. For the YAML/JSON documents it takes and returns the
parsed document (a dict) and transforms the body; the registry owns
the schema stamp and sets it after the step runs. For the config
document — depthdriver.toml, which this house only ever edits
surgically, never rewrites — a step takes and returns the file's text
(`rename_config_key` below is the surgical rename such a step is built
from), and the registry bumps the `schema =` line's id in place.

A run is all-or-nothing, by construction: every pending document's
whole chain is computed in memory before anything is written. A
document newer than its kind's current version refuses the run in
plain words; a missing link in a chain refuses it; a step that raises
refuses it and names the step it stopped at. A refused run writes
nothing and takes no backup — a project is never left half-upgraded
for a reader to mistake for current. When a run does apply, every
document it changes is first copied into
`<game root>/migration-backups/<stamp>/`, its path mirrored from the
game root (the marks document, which lives behind the store seam, is
backed up as `store/status.json` — its pre-upgrade body as JSON), and
the report names that folder.

`dd migrate --dry-run` lists what a run would do; `dd migrate` applies
it (then runs the legacy one-off movers, which are not version
upgrades and are not previewed). `dd check` offers pending upgrades
as notes and names too-new documents as problems; it never applies.
"""
from __future__ import annotations

import copy
import json
import re
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from depthdriver import yamlio
from depthdriver.config.load import CONFIG_NAME, Game
from depthdriver.config.schema import schema as _schema_doc

_ID = re.compile(r"^dd\.([a-z][a-z0-9-]*)/(\d+)$")
_CONFIG_STAMP = re.compile(r"^(\s*schema\s*=\s*[\"'])dd\.config/\d+([\"'])", re.M)


# ---- the registry -----------------------------------------------------------

@dataclass(frozen=True)
class Step:
    """One named upgrade: a document of `kind` from version
    `from_version` to `from_version + 1`. `fn` transforms the body —
    the parsed document (a dict) for YAML/JSON kinds, the file's text
    for the config kind; the registry owns the schema stamp either way."""
    kind: str
    from_version: int
    name: str
    fn: Callable


_STEPS: dict[tuple[str, int], Step] = {}


def register_step(kind: str, from_version: int, name: str, fn: Callable) -> Callable:
    """Register the upgrade carrying `kind` documents from `from_version`
    to `from_version + 1`, under a plain-words name that states what it
    does (the name rides every report line, so it is written for the
    person reading the report, not the person writing the step).
    Returns `fn`, so it can be used as a decorator. One step per
    (kind, from_version): a second registration for the same seat is a
    programming error and raises."""
    key = (kind, from_version)
    if key in _STEPS:
        raise ValueError(f"a migration step is already registered for "
                         f"dd.{kind}/{from_version} ({_STEPS[key].name!r})")
    _STEPS[key] = Step(kind, from_version, name, fn)
    return fn


def registered_steps() -> list[Step]:
    return [_STEPS[k] for k in sorted(_STEPS)]


def parse_schema_id(value: object) -> tuple[str, int] | None:
    """A `dd.<kind>/<n>` stamp as (kind, n), or None when the value is
    not a DepthDriver schema id."""
    if not isinstance(value, str):
        return None
    m = _ID.match(value.strip())
    if m is None:
        return None
    return m.group(1), int(m.group(2))


def current_version(kind: str) -> int | None:
    """The current version of a document kind: the version its shipped
    JSON schema pins on the `schema` property. None when the kind has
    no shipped schema — it is not a registry kind."""
    try:
        doc = _schema_doc(kind)
    except (OSError, ValueError, KeyError):
        return None
    prop = (doc.get("properties") or {}).get("schema") or {}
    parsed = parse_schema_id(prop.get("const"))
    return parsed[1] if parsed and parsed[0] == kind else None


def _chain(kind: str, version: int, current: int) -> list[Step] | str:
    """The ordered steps carrying a document from `version` to
    `current`, or the refusal in plain words when there is no path."""
    steps: list[Step] = []
    v = version
    while v < current:
        step = _STEPS.get((kind, v))
        if step is None:
            return (f"no upgrade path: nothing registered carries dd.{kind}/{v} "
                    f"to dd.{kind}/{v + 1}, so this document cannot be upgraded "
                    f"to dd.{kind}/{current}")
        steps.append(step)
        v += 1
    return steps


# ---- config text steps --------------------------------------------------------

def rename_config_key(text: str, section: str, old: str, new: str) -> str:
    """Surgically rename one assignment in one section of a
    depthdriver.toml text: the line's value and every other line —
    comments included — stay exactly as they are (the discipline
    `depthdriver.config.load._edit_toml_key` keeps). A section or key
    that is not there leaves the text unchanged: a rename of a key the
    project does not use is a no-op, not a failure. The result must
    still parse as TOML or the rename raises."""
    lines = text.splitlines(keepends=True)
    header = re.compile(r"^\s*\[" + re.escape(section) + r"\]\s*(#.*)?$")
    entry = re.compile(r"^(\s*)" + re.escape(old) + r"(\s*=.*)$")
    start = next((i for i, ln in enumerate(lines) if header.match(ln.rstrip("\n"))), None)
    if start is None:
        return text
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].lstrip().startswith("[")), len(lines))
    for i in range(start + 1, end):
        m = entry.match(lines[i].rstrip("\n"))
        if m:
            newline = "\n" if lines[i].endswith("\n") else ""
            lines[i] = f"{m.group(1)}{new}{m.group(2)}{newline}"
            out = "".join(lines)
            tomllib.loads(out)
            return out
    return text


def _stamp_config_text(text: str, version: int) -> str:
    out, n = _CONFIG_STAMP.subn(rf"\g<1>dd.config/{version}\g<2>", text, count=1)
    if not n:
        raise ValueError("depthdriver.toml carries no schema stamp to bump")
    return out


def _config_version(text: str) -> int | None:
    m = _CONFIG_STAMP.search(text)
    if m is None:
        return None
    full = re.search(r"dd\.config/(\d+)", m.group(0))
    return int(full.group(1)) if full else None


# ---- documents ------------------------------------------------------------------

@dataclass
class Document:
    """One versioned document in a project: where it lives, what shape
    it is at, and the seams to read, write and back it up. `value` is
    the parsed document (a dict) — except the config document, whose
    value is its file's text."""
    kind: str
    version: int
    label: str                      # the report name (a path from the game root, or "the marks document")
    value: object = None
    _write: Callable | None = None  # (new value) -> None
    _backup: Callable | None = None  # (backup dir) -> Path written

    def stamped(self, value: object, version: int) -> object:
        """The value with its schema stamp set to `version` — the
        registry's half of every step, so a step only transforms."""
        if self.kind == "config":
            return _stamp_config_text(value, version)  # type: ignore[arg-type]
        out = dict(value)  # type: ignore[arg-type]
        out["schema"] = f"dd.{self.kind}/{version}"
        return out


def _rel(path: Path, root: Path) -> str:
    """A document's report name: its path from the game root, or the
    full path when a game's paths put it outside the root."""
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _file_backup(path: Path, root: Path) -> Callable:
    def back_up(backup_dir: Path) -> Path:
        dest = backup_dir / _rel(path, root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(path.read_bytes())
        return dest
    return back_up


def documents(game: Game, store=None) -> tuple[list[Document], list[str]]:
    """Every versioned document in the project, in a stable order
    (config, then the content documents by path, then the marks
    document), with the warnings for documents that carry a stamp this
    read cannot judge. A document with no stamp is not a registry
    document and is passed over in silence — the loaders name missing
    stamps in their own words."""
    docs: list[Document] = []
    warnings: list[str] = []
    root = game.root

    config_path = root / CONFIG_NAME
    if config_path.is_file():
        try:
            # utf-8-sig, as read_config reads it (issue #1855): an editor's
            # byte-order mark is tolerated; a file in another encoding is a
            # warning here, not the decode traceback it once escaped as.
            text = config_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            warnings.append(f"{CONFIG_NAME}: could not be read ({exc}); not upgraded")
        else:
            version = _config_version(text)
            if version is not None:
                def write_config(new: object, path: Path = config_path) -> None:
                    path.write_text(new, encoding="utf-8")  # type: ignore[arg-type]
                docs.append(Document("config", version, CONFIG_NAME, text,
                                     write_config, _file_backup(config_path, root)))

    if game.content.is_dir():
        for path in sorted(game.content.rglob("*.yaml")):
            try:
                raw = yamlio.load(path)
            except Exception:
                continue  # the loaders name unreadable content; not this read's verdict
            if not isinstance(raw, dict):
                continue
            parsed = parse_schema_id(raw.get("schema"))
            if parsed is None:
                if isinstance(raw.get("schema"), str) and raw["schema"].startswith("dd."):
                    warnings.append(f"{_rel(path, root)}: its schema stamp "
                                    f"{raw['schema']!r} is not a version this tool reads; not upgraded")
                continue
            kind, version = parsed

            def write_yaml(new: object, path: Path = path) -> None:
                path.write_text(yamlio.dumps(new), encoding="utf-8")
            docs.append(Document(kind, version, _rel(path, root), raw,
                                 write_yaml, _file_backup(path, root)))

    if store is not None:
        try:
            # The backend read, never Store.load_marks: that seam moves a
            # pre-unification status.json into the store as a side effect
            # of reading, and an enumeration must change nothing — a dry
            # run that moved the marks would lie, and dd migrate's own
            # report of the move belongs to the mover, which runs after
            # the registry. A store holding no marks yet (the legacy file
            # unmoved) simply has no marks document for the registry.
            marks = store.backend.read_marks()
        except Exception as exc:
            warnings.append(f"the marks document: could not be read ({exc}); not upgraded")
        else:
            if marks is not None:
                parsed = parse_schema_id(marks.get("schema"))
                if parsed is not None and parsed[0] == "status":
                    def write_marks(new: object, store=store) -> None:
                        store.save_marks(new)

                    def back_up_marks(backup_dir: Path, marks: dict = marks) -> Path:
                        dest = backup_dir / "store" / "status.json"
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_text(json.dumps(marks, indent=1, sort_keys=True),
                                        encoding="utf-8")
                        return dest
                    docs.append(Document("status", parsed[1], "the marks document",
                                         marks, write_marks, back_up_marks))
    return docs, warnings


# ---- planning and applying -------------------------------------------------------

@dataclass
class Pending:
    doc: Document
    steps: list[Step] = field(default_factory=list)

    @property
    def target(self) -> int:
        return self.doc.version + len(self.steps)


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    applied: list[str] = field(default_factory=list)   # labels upgraded
    refused: list[str] = field(default_factory=list)   # refusal lines; non-empty = nothing was written
    backup: Path | None = None
    dry_run: bool = False


def _refusal(doc: Document, why: str) -> str:
    return f"{doc.label}: {why} — nothing was upgraded"


def pending_upgrades(game: Game, store=None) -> tuple[list[Pending], list[str], list[str]]:
    """(pending, refusals, warnings): the documents an upgrade run
    would carry, each with its ordered steps; the refusals that stop a
    run before it starts (a document newer than its kind's current
    version, or a chain with a missing link); and the enumeration
    warnings. `dd check` reads this and only ever offers."""
    docs, warnings = documents(game, store)
    pending: list[Pending] = []
    refusals: list[str] = []
    for doc in docs:
        current = current_version(doc.kind)
        if current is None:
            warnings.append(f"{doc.label}: dd.{doc.kind} has no shipped schema, "
                            f"so its version cannot be judged; not upgraded")
            continue
        if doc.version > current:
            refusals.append(_refusal(doc, f"it is stamped dd.{doc.kind}/{doc.version}, "
                                          f"which is newer than this DepthDriver knows "
                                          f"(dd.{doc.kind}/{current}) — it was written by a "
                                          f"newer DepthDriver; upgrade DepthDriver, do not "
                                          f"downgrade the document"))
            continue
        if doc.version == current:
            continue
        chain = _chain(doc.kind, doc.version, current)
        if isinstance(chain, str):
            refusals.append(_refusal(doc, chain))
        else:
            pending.append(Pending(doc, chain))
    return pending, refusals, warnings


def _step_line(p: Pending) -> str:
    names = "; ".join(f"dd.{s.kind}/{s.from_version} → dd.{s.kind}/{s.from_version + 1}: {s.name}"
                      for s in p.steps)
    return f"{p.doc.label}: dd.{p.doc.kind}/{p.doc.version} → dd.{p.doc.kind}/{p.target} — {names}"


def apply_upgrades(game: Game, store=None, dry_run: bool = False) -> Report:
    """The one-time upgrade run over a project. With `dry_run`, lists
    what would be upgraded and writes nothing. Otherwise computes
    every chain first (a step that fails refuses the whole run and
    names the step it stopped at), backs every changed document up,
    then writes. The report's lines are written for the person running
    it, in plain words."""
    report = Report(dry_run=dry_run)
    pending, refusals, warnings = pending_upgrades(game, store)
    report.lines += warnings
    if refusals:
        report.refused = refusals
        report.lines += refusals
        return report
    if not pending:
        return report

    if dry_run:
        report.lines += [f"would upgrade {_step_line(p)}" for p in pending]
        return report

    # Compute everything before writing anything: a chain that cannot
    # complete refuses the run with the store untouched.
    computed: list[tuple[Pending, object]] = []
    for p in pending:
        value = p.doc.value if p.doc.kind == "config" else copy.deepcopy(p.doc.value)
        for step in p.steps:
            try:
                value = step.fn(value)
            except Exception as exc:
                line = (f"{p.doc.label}: the upgrade stopped at "
                        f"dd.{step.kind}/{step.from_version} → dd.{step.kind}/{step.from_version + 1} "
                        f"({step.name}): {exc} — nothing was upgraded")
                report.refused = [line]
                report.lines.append(line)
                return report
            if p.doc.kind == "config":
                if not isinstance(value, str):
                    line = (f"{p.doc.label}: the upgrade step {step.name!r} did not return "
                            f"the config text — nothing was upgraded")
                    report.refused = [line]
                    report.lines.append(line)
                    return report
            elif not isinstance(value, dict):
                line = (f"{p.doc.label}: the upgrade step {step.name!r} did not return "
                        f"a document — nothing was upgraded")
                report.refused = [line]
                report.lines.append(line)
                return report
            value = p.doc.stamped(value, step.from_version + 1)
        computed.append((p, value))

    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    backup_dir = game.root / "migration-backups" / stamp
    for p, _value in computed:
        assert p.doc._backup is not None
        p.doc._backup(backup_dir)
    report.backup = backup_dir
    report.lines.append(f"backed up {len(computed)} document(s) to "
                        f"{backup_dir.relative_to(game.root)}/ before upgrading")
    for p, value in computed:
        assert p.doc._write is not None
        p.doc._write(value)
        report.applied.append(p.doc.label)
        report.lines.append(f"upgraded {_step_line(p)}")
    return report
