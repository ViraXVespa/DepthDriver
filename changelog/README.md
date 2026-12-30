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
  (`M.m.p-<slug>.md`), but a carried label is a form problem,
  not a ride: at a head containing the base tip the check
  claims it only where it is exactly the number the merge act
  will assign (see *Checking a change*), and anywhere else it
  is refused. Its cure is the return to the working name —
  the assignment is then the machinery's at the merge.
- **Filename at landing:** `0.<week>.<count>-<slug>.md`, assigned
  at the merge by the machinery, on the merged tree (see
  *Landing*, below): the merge week's next count, read from
  the merged chain itself — so the next number is the merge
  week's next count, never a hand-taken minor.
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
on an ordinary head the working name is the entry's lawful ride and
no number is judged; at a head containing the base tip — a landing
head — an unnumbered entry is the expected state, judged against
the number the merge act will assign it, which the verdict records
as its position-to-be; a carried label is claimed only where it is
exactly that assignment, and any other carried label is refused —
its cure is the return to the working name, the assignment then
the machinery's at the merge (see Landing). On a landed tree
(the local check, with no change set) the same check judges the
standing labels against the chain the standing entries themselves
form, and names any label no merge act assigned — a versionless
entry standing on a landed tree among them.

## Landing

A change lands in this order: the branch passes the pre-PR gate;
the PR's checks read its settled set green; and the PR merges, its
entry still under its working name. The number is assigned at the
merge, by the machinery, as part of the merge itself: the landing
step (`gameright doc changelog land`) runs on the merged tree and
assigns the standing working entry its number — the merge week's
next count, in landing order over the one ordering (GameRight
issue #2129), read from the merged chain itself, its prose and
bump byte-identical — as one mechanical commit on the base
branch, pushed under a lease naming the tree it was computed on.
The assignment commit is the machinery's: it never rides the PR,
and no seat's hand runs the step on any head. The number is
always the machinery's output, never a hand's choice.

The step's invoker is the landing course, in two seats of one
act. In-course, where the LandingConsumer drives the merge, the
assignment runs on the merged tree as the landing's second half.
On every other path — GitHub auto-merge, a surface's own merge —
the LandingConsumer's post-merge leg opens its cycle with the
same act: it reads each repo at its base branch's standing tip
and assigns any working entry still standing there, in landing
order, before judging further landings. A base that moves under
the act refuses the push, and the entries still standing
versionless on the moved tree are the leg's work on its next
cycle. An entry that stands versionless on main is likewise the
leg's work item, standing for its next cycle — no assignment-only
PR travels as a catch-up vehicle, and no standing entry is a red
for a hand to cure.

The live form, as it stands: the post-merge leg's live form is
the GameRight deployment's standing-up act — the deployment's
LandingConsumer construction gaining a checkout root, named as
the remainder on issue #3131's landing record. Until that wiring
lands, the consumer's leg stands down by name in its cycle record
and the in-course seat stands ready for any act configured with a
root; through the interval the assignment's home is the merge act
itself, in the machinery, never a seat's hand.

There is no branch-side step under the weekly derivation:
the branch step refuses under this repo's mode, naming the merge
act — a branch-side assignment reads a base that can move before
the merge, and the count it took can be taken again by a landing
that slips in between, the taken-twice counts the old form produced
(issue #2903's history). Nobody renumbers an entry by hand — a red
changelog check is never cured by renaming the file.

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
