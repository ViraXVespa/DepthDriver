# Storage: where subject records live

Every subject record — its facets, tags, typed links, step sections and
"Might need a look" flags — lives in a **store**. DepthDriver has two stores
(backends) and a game picks one in `depthdriver.toml`:

```toml
[storage]
backend = "sqlite"   # or "files"
# file = "subjects.sqlite"   # optional: the SQLite file's name
```

Everything that reads or writes game data — `dd data`, the phone studio, the
MCP server, `dd check` — goes through the one data layer and the one `Store`
seam, so the choice changes nothing above it: the same commands, the same
record shapes, the same answers. (This revises the earlier decision that
files would be the only store with at most a derived index beside them;
Vira reopened it on 2026-12-07 and chose a first-class SQLite store.)

## The two backends

| | files | sqlite |
|---|---|---|
| Shape | one JSON file per subject under `depthdriver/subjects/<type>/<id>.json`, plus `subjects/index.json` | one database file, `depthdriver/subjects.sqlite` (name it with `[storage] file`) |
| Reading by hand | open the file | `dd data get` / `dd data find`, or any SQLite browser |
| Git | every record diffs line by line | the database is one binary file; diffs say "the store changed", not what |
| Writes | each save rewrites the record file and the index | each save is one transaction: record and index can never disagree |
| Finding things | a find reads every record | a find still reads every record today (records are whole JSON documents in the table); listings and single-record reads come from the table directly |
| Needs | nothing | nothing extra — Python's standard `sqlite3` |

Pick **sqlite** (the default) when the store is getting big enough that
hundreds of little files are a nuisance, or when the studio and agents write
at the same time and you want each write to land whole or not at all. Pick
**files** when you want to read, diff and hand-edit records in git.

## Two writers at once

The studio, an agent working through the MCP server, and the command line
are separate programs, and they may save the same subject at the same
time. The store's rule for that (on both backends) is: edits that touch
different fields are merged, and only a true clash — both writers changed
the same field to different values — is refused, with a message naming the
field and asking the later writer to reload the subject and make its
change again. No save ever silently overwrites another writer's change.
Each record carries a revision number (shown as `rev` in its file or
record) that rises by one on every save; that number is how the store
tells whether the record moved since you read it.

## Which backend a game uses

- `[storage] backend` set: that backend, always.
- Not set, and the game already has subject records as files: **the files** —
  an existing store is never silently cut off from its data by a default.
- Not set, and the game already has a SQLite store: that store.
- Not set, and the store is empty (a new game): **SQLite**. `dd init` writes
  `backend = "sqlite"` into a new game's config so the choice is on paper.

An unknown backend name is refused in plain words; DepthDriver never falls
back to a different store than the one a game picked.

## Moving a store: `dd data migrate-store`

```
dd data migrate-store --to sqlite    # files -> SQLite
dd data migrate-store --to files     # SQLite -> files
```

The copy is lossless — every record moves as the exact document it was, and
the marks document moves with them (refused, rather than merged, when both
stores hold marks) — and deliberately conservative:

- the source store is only read, never changed;
- the target must be **empty**: a copy into a store that already holds
  subjects is refused, so two stores are never silently merged;
- afterwards, set `[storage] backend` to the target so the game uses it
  (the command prints the line to add). Until then, the rule above keeps the
  game on the store that already holds its records.

## The readable changelog (SQLite)

The files store's change history is free: every record is a file, and git
diffs it. A database diffs as "the store changed" — so the SQLite backend
keeps an **append-only change record** of its own: every save lands with a
plain-words summary of what changed (facet fields, links, flags, steps), when,
and by whom where the writer was named (`--by`, the host file's `[me]`, the
MCP server's name). Nothing rewrites or deletes a record row.

`dd data changelog` renders that record as markdown in
`depthdriver/changelog/` — one file per month (`2026-12.md`), deterministic:
the same record always renders the same bytes, with no generated-at
timestamp, so committing a regenerated file diffs only when something really
changed. A team that wants the readable history in git commits those files
next to the database.

Two companions keep that tidy:

- **Roll-up.** `dd data changelog --roll-up` folds every year that ended at
  least `[storage] changelog_keep_months` (default 12) ago into a single
  `archive-<year>.md` and removes its monthly files, so a long-lived game
  holds a year or so of monthly files plus one archive per year — not
  hundreds of files. The change record itself is never rolled up; only the
  rendering is.
- **The opt-in hook.** `dd data install-changelog-hook` installs a git
  pre-commit hook (only when you ask — nothing installs it for you) that
  regenerates the changelog whenever a commit stages the database, and
  stages the result. Delete its marked block in `.git/hooks/pre-commit` to
  stop.

The files backend refuses `dd data changelog` in plain words: its history is
already readable, in git.

## The marks live in the store too

The Working / Broken marks and notes (one document, schema `dd.status/1`)
are held by the same backend, behind a marks-shaped face of the seam — the
seam is shaped for per-subject records and marks are five flat scopes, so
they are a second document kind in the store, not bent into subject
records. (Marks were their own file store beside the seam until 2026-12-07,
when Vira folded them in for one storage system; the assessment that
recommended against it is issue #188, the decision and build are #193.)

- **Files backend:** the marks document is `depthdriver/status.json`, the
  same readable file it has always been — now reached through the seam.
- **SQLite backend:** the marks document sits in the database, and every
  marks save appends to the change record, so the changelog above covers
  marks too: who marked what working or broken, and when. That export is
  the readable history the marks would otherwise lose by leaving their
  file.

Moving between backends (`dd data migrate-store`) carries the marks with
the records, and refuses when both stores hold marks rather than merging
them.

**A pre-unification `status.json` moves itself in.** The first time a
SQLite store opens and finds no marks in the database but a `status.json`
beside it, the document is copied in, read back and compared; only then is
the original renamed to `status.json.bak` — kept as a backup, never
deleted. A damaged file is reported and left exactly where it was. The
move runs once and reports itself through `dd migrate`. A files store
needs no move: its `status.json` is already home.

## Schema versions and the migration registry

Every versioned document a project carries stamps its shape —
`schema = "dd.config/1"` in depthdriver.toml, `schema: dd.type/1` in
each type file, the same stamp on the lists, relations and recipe
documents, and `dd.status/1` on the marks document. The shipped JSON
schema for each kind pins the current version, so the schemas are the
one list of record for what "current" means.

From the January 1, 2027 release, a shape change that renames or
reshapes a document registers an upgrade step in the migration
registry (`depthdriver/core/migrations.py`), in the same change that
bumps its kind's schema. Before that release there are no steps:
renames remove the old names outright and each change updates project
files itself.

- `dd migrate --dry-run` lists the upgrades a project needs, each
  step named with the versions it carries between.
- `dd migrate` applies them. The run computes every upgrade before
  writing anything: a document written by a newer DepthDriver, a
  missing step in a chain, or a step that fails refuses the whole run
  and names where it stopped — nothing is written. When a run does
  apply, every document it changes is first copied into
  `migration-backups/<stamp>/` in the game folder, its path mirrored
  from the game root (the marks document is backed up as
  `store/status.json`), and the report names that folder.
- `dd check` offers pending upgrades as notes and names too-new
  documents as problems. It never applies an upgrade.

The config document is the one special case: depthdriver.toml is only
ever edited surgically in this house, never rewritten, so a config
step works on the file's text (a key rename that leaves comments and
every other line exactly as they are) and the registry bumps its
`schema =` line in place.

## What is not in the store

Whichever backend a game picks, these stay plain files, because they are
assets and generated artifacts, not records:

- approved asset files, under `subjects/<type>/<id>/`, and an uploaded
  lore file's source, at `subjects/lore/<id>.md`;
- the export files (`dd data export` and the art export), the generated
  Build list, and the GPU lock.

## Checking the speed yourself

The backend test suite runs one shared set of operations against both
stores and demands identical answers. It can also report timings side by
side — reported, never asserted, so nothing flakes:

```
DD_BENCH_BACKENDS=1 python -m unittest tests.unit.test_storage_backends.BackendTiming
```
