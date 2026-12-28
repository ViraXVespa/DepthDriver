# Changelog mechanics

DepthDriver keeps its changelog in the scheme GameRight prescribes
(adopted in issue #585; the mechanics are `gameright doc changelog`
from the coupled GameRight tooling — see `docs/GAMERIGHT.md`). This
file is the working summary for this repo.

## Entries

Every change — code, docs, CI, anything; there are no exempt changes —
adds exactly **one entry file** to `changelog/unreleased/`, in the same
PR as the change:

- **Filename in flight:** `next-<slug>.md` — the versionless
  working name, where `<slug>` is a short distinguishing phrase.
  This repo declares the **weekly** derivation mode
  (`changelog/mode`; GameRight issue #1994, adopted here in issue
  #2799 on the Author's ruling of 2026-12-25: "The second number
  should increment weekly."): an entry's label reads
  `0.<week>.<count>` — the week in 7-day spans from the epoch
  declared in `changelog/epoch` (week 1 is the week of the
  changelog discipline's adoption, the 0.2.0 release,
  2026-12-08), the count the landing's order within its week.
  A landing position exists only at landing, so no author
  assigns one. An entry may instead be written carrying a label
  (`M.m.p-<slug>.md`), but the machinery treats a carried label
  as provisional: the check judges the entry by its position-to-be
  and never refuses the label, and the merge act replaces it
  with the assigned one.
- **Filename at landing:** `0.<week>.<count>-<slug>.md`, assigned
  by the merge act after the merge (see *Landing*, below): the
  merge week's next count, read from the merged chain itself —
  so the next number is the merge week's next count, never a
  hand-taken minor.
- **Format:** three header lines, a blank line, then a plain-words
  summary of the change:

  ```
  bump: minor
  kind: changed
  ship: yes

  What changed, in plain words.
  ```

- **bump** is `major`, `minor`, or `patch`.
- **kind** is the entry's Keep-a-Changelog category — `added`,
  `changed`, `deprecated`, `removed`, `fixed`, or `security` —
  the group its summary stands under in the assembled file.
- **reset** (optional, rare) declares a version-line restart: an entry
  carrying `reset: M.m.p` makes its release take exactly that version
  instead of the derived one. It exists for renames and new lineages,
  and every reset declaration in a release must agree. The weekly
  scheme carries no resets: its line restarts only by a new epoch
  declared in `changelog/epoch`, and an entry carrying `reset:`
  under the weekly mode is refused by name.
- **Choosing a bump:** `patch` is the default. Routine work —
  fixes, docs, incremental additions of the ordinary kind — declares
  `patch`. Minors and majors are incremented only on demand: a new
  version line (0.3.0 was opened this way) is a deliberate act, not a
  habit. Since the derived version takes the largest pending bump,
  one stray minor pulls the whole release up with it.
- **ship** says whether the change affects DepthDriver's behaviour
  or outputs for the people and projects that use it: `ship: yes`
  for tool behaviour, `ship: no` for repo-internal changes (docs,
  CI, release machinery, tooling adoption). It never affects the
  version; it only decides what a release *does* (see below).

## Corrections

An entry is the record of its change as reviewed: a merged
entry is never edited or deleted to fix what it says. When an
entry asserts something that did not land, the correction is a
new entry — the correcting change's one entry — that names the
false entry by filename, states what it claimed, and points at
what actually landed (the issue, the PR, and the name the work
carries in the tree). The false entry stands; the correction
supersedes its claim. (First use: issue #1710.)

## The version is derived, not stamped

No tooling writes the current version into the tree between releases.
The next version is computed from the newest version heading in
`CHANGELOG.md` — the reviewed, ordered record of releases — raised
by the largest bump among the pending entries (or set outright by a
`reset:` declaration, above). The `v*` tags are the fallback only
while the changelog has no version heading yet; this repo has no
`v*` tags, so the changelog record governs from the start.

The headings derivation recognizes are the common shapes —
`## 1.2.3`, `## v1.2.3`, `## [1.2.3]`, `## [v1.2.3]` — read as
written, never rewritten. A heading that looks like a version but
parses as none makes derivation refuse, naming it.

```
gameright doc changelog next --root .
```

## Checking a change

CI runs the check on every PR once wired (issue #593); run it
locally the same way, with the coupled GameRight tooling:

```
gameright doc changelog check --range origin/main...HEAD --base-ref origin/main --root .
```

A change set fails if it adds no entry, adds more than one, or adds a
malformed one (missing bump, missing `ship`, empty summary). Under
the weekly mode the check judges a new entry by its position-to-be:
a working name is lawful, and a carried label is lawful only as the
landing-head assignment (see Landing) — the label the planner
recomputes over the base chain, on a head containing the base tip;
any other carried label is refused. On a landed tree
(the local check, with no change set) the same check judges the
standing labels against the chain the standing entries themselves
form, and names any label no merge act assigned — a versionless
entry standing on a landed tree among them.

## Landing

A change lands in this order: the branch passes the pre-PR gate;
the PR is merged up to current main, so its head — the **landing
head** — contains the base tip and is the tree that lands; the
**merge act** runs on the landing head; its mechanical commit rides
the PR as the landing's final commit; the PR's CI reads the landing
head green whole; and the PR merges, its entry already numbered.

```
gameright doc changelog land --merged --root .
```

The act runs on the landing head's tree. It reads the chain from
the tree itself — at the landing head the tree's chain is the
merged chain in every entry respect, because the head contains the
base tip and the merge adds nothing to it — and assigns the
change's versionless entry its number: the merge week's next count,
its prose and bump byte-identical, verified against the weekly
judge before anything is written, committed as one mechanical
commit whose whole content is the rename. The change check judges
that shape by recomputation — it re-runs the planner over the base
chain and requires the carried label to be exactly that assignment
— and the shape stands only at the serializing point: a head that
does not contain the base tip, or a label the base's movement has
overtaken, is refused, the refusal naming the assignment the
standing base expects. Its cure is the landing act re-run: return
the entry to its working name and run the act again on the new
landing head. The number is always the machinery's output, never a
hand's choice.

There is no other branch-side step under the weekly derivation:
the branch step refuses under this repo's mode, naming the merge
act — a branch-side assignment reads a base that can move before
the merge, and the count it took can be taken again by a landing
that slips in between, the taken-twice counts the old form produced
(issue #2903's history). Nobody renumbers an entry by hand — a red
changelog check is never cured by renaming the file. An entry that
stands versionless on main is a pool the merge act has not numbered,
and the landed-tree check names it as one; a catch-up over such a
pool still travels as an assignment-only PR (a **pool assignment**,
judged by the same recomputation) — the lapse's vehicle, never the
course: a landing under this form leaves none standing.

## Releases

Cutting a release is a deliberate PR, assembled with the tool:

```
gameright doc changelog assemble --root .
```

Assemble derives the version, writes the pending entries into
`CHANGELOG.md` under a `## M.m.p — YYYY-MM-DD` heading, stamps that
version into every version file it discovers in the tree (this
repo's is `pyproject.toml`'s `version`; `depthdriver/__init__.py`
reads the installed package metadata, so no second stamp exists),
and deletes the entry files. All of that rides in the release PR,
reviewed like any other change — the version enters the tree *with*
the release, never in a bot commit after it.

A release made only of `ship: no` entries is still versioned; the
`ship` lines are how a reader knows nothing changed for the tool's
users.

The release's version evidence is the release test pass
(`.github/workflows/release.yml`): dispatch it by hand, as part of
cutting the release, from the main the release assembles from. It
runs the full unit suite on 3.11 (the floor) and 3.13 (the
standing line) in one pass, and its green is the release's proof
that the version spread holds. No other CI tests those versions:
per-PR, push and nightly runs carry the working version only and
no version matrix (issue #2692), so a red release pass is the
release's to cure before it ships, not a surprise to meet after.
