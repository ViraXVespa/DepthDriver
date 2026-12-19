# The smoke fingerprint records

**The pins are a deliberate lock (issue #859, design-lock item 2).**
A case's fingerprint is the exact composition of what the case tests;
when a change moves one, the case's recorded verdicts go stale, and
staleness must be a *recorded decision*, never an accident and never
a silent re-record. So the pins are pinned on purpose: a red pin test
is the suite asking for the move to be recorded here, with its
reasons — not an obstacle to delete, and not untouchable law either.
Re-recording without the record is the one move this directory
exists to prevent.

The home of the smoke action-fingerprint pins (issue #1239). Until this
directory, the baseline and one `PRE_*` dict per deliberate fingerprint
move stood as one shared block of dicts inside
`tests/unit/test_smoke.py` (`TerritoryCaseTests`), under a prose
re-record history. Every judge-closure change moves a fingerprint, so
every judge PR edited that one block — and two judge PRs in flight at
once collided on it and paid a renumbering merge round (the 21st/22nd/
23rd moves needed a three-way reconciliation; the 24th and 25th each
cost an extra merge round). The record now lives here: **one JSON file
per move, append-only**. A judge PR records its move by adding one
file and editing nothing shared, so two in flight at once merge
without either renumbering the other's record. Two moves that touch
the *same* case still reconcile — the second one's record fails the
chain check below until it is re-recorded on the merged tree, which is
the designed read: that case's record was written against a base that
has moved.

The file's number is the chain's order, so it is assigned the same
way the changelog's version is (issue #2212, the labelled mode of
issue #2180): **never in flight, always at landing — and the
landing is the change's own**. In flight a record is
`next-<slug>.json` with its `seq` null, and the in-flight form's
lifetime is the branch's: before the change lands, its landing
act runs `python tools/fingerprint_records.py land` on the
branch — it reads the standing chain's highest number from the
branch's merge-base with main, assigns the next, renames the
file, writes the record's `seq`, and commits the assignment as
one mechanical commit of the landing pull request itself, the
way the changelog's assignment commit rides its landing. The
gate reads that assignment exactly (issue #2470): the numbers
must be the ones `land` computes over the base's standing chain,
a numbered record for a move whose in-flight record stands at
the base must carry that record's authored half (its mechanical
half may stand re-recorded on the merged tree in the same act —
the vehicle for a record that merged in flight against a moved
base), and a change that numbers adds no in-flight record
alongside. A pure numbering standing alone in a pull request
(the shape issue #2238 built) remains lawful under the same
read, as a rescue, but it is no longer the route: the route this
replaced left records standing in flight on main as a
prescribed debt, and two moves landing in flight in one window
wrote the later record against the wrong base with no lawful
cure (issue #2470). Numbering in flight is what interposed
PR #2203's records: two branches each took 071 off their own bases, a third forked behind
one of them and took 072, and the second 071 landing under that 072
broke the chain on the next branch's tree — the failure surfacing
in a branch that had written none of the three records. An
unnumbered record folds after the standing chain (below), where
its number will put it, so a record written against a moved base
is refused on its own branch instead. The gate
(`tools/fingerprint_records.py check`, run by tools/check_pr.py)
names a record added with a number the landing does not assign
over the base, and a standing record edited or removed. One
discipline the route cannot read for you: a fingerprint-moving
pull request's landing act includes standing current with main
and reading the fold on the prospective merge tree before
merging — main's protection does not require branches up to
date, so a sibling landing does not stale a green read by
itself, and the pair that merges on a stale green is the pair
that breaks the chain (issue #2470, its second half).

## Recording a move

1. Make the change that moves the fingerprint(s). (The
   `TerritoryCaseTests` pin test names the tracked cases it
   moved: it fails, listing each case whose live fingerprint
   differs from the folded baseline.)
2. Draft the record with `python tools/fingerprint_records.py
   draft <slug>`, where `<slug>` is the issue number (or a short
   word for a multi-issue move: `next-currency.json`). Draft
   folds the records standing in the tree, derives the live
   fingerprints, and writes the move's files with their
   mechanical half filled — seq null, and the pin, supersedes
   and values read from the fold and the derivations (the
   unrecorded views' supersedes from the derivation on the
   change's base tree). A move with several pin views gets one
   file per view — `next-<slug>.json`,
   `next-<slug>-territory.json`, `next-<slug>-workflow.json` —
   and the landing gives the move's files one shared number, as
   the standing companions share theirs. Draft numbers nothing,
   commits nothing, and leaves `issues` and `note` empty: the
   record is a decision, so author those two fields yourself —
   a drafted record with its prose unwritten is not yet a
   record. Cases draft cannot record (a case the change itself
   declares, a case that no longer derives) are named in its
   output and are authored by hand, as they always were. Push
   your change with the record unnumbered; then, as the last
   step before it lands, number it inside the same pull
   request: stand current with main (rebase if main moved),
   run `python tools/fingerprint_records.py land` on your
   branch (it assigns the next standing number over the
   merge-base's chain, renames the file to `NNN-<slug>.json`,
   writes the record's `seq`, and commits the assignment as
   its own mechanical commit on your branch), and push again.
   Never number a record by hand: the gate reads the assignment
   exactly, and a number the plan does not assign over the base
   is refused with the plan's number named. If the gate refuses
   the assignment — another move landed first, so it was
   computed against a stale base — rebase onto the moved main,
   run `land` again, and push again; the cure is inside your
   own pull request, never a follow-up. If another move landed
   while yours was in flight and the two touch the same case,
   the chain check below arbitrates it on the merged tree:
   re-record your move there (draft again on the merged tree)
   before numbering it.
3. The record carries:
   - `seq`: null in flight; the landing assigns the next integer
     in landing order.
   - `pin`: the `PRE_*` view name the move feeds
     (`PRE_<issue>_ACTION_FINGERPRINTS`; `_WORKFLOW_` for a workflow
     case).
   - `issues`: the issue(s) the move belongs to.
   - `note`: the move's prose — what changed, why the fingerprint
     moved, and the read an entry under the old values is owed. This
     replaces the old practice of appending a paragraph to the class
     docstring in `test_smoke.py`; that docstring is the history of
     the first thirty-seven moves and is not extended.
   - `supersedes`: the fingerprint each moved case carried *before*
     the move, as recorded against the base the change forked from.
   - `values`: the fingerprint each moved case carries *after* the
     move, read on the merged tree. Exactly the `supersedes` key set,
     and never equal to it case by case — a move that changes nothing
     is not a move.
4. Nothing else is edited. The class attributes in `test_smoke.py`
   gain one line per pin (`PRE_<issue>_... =
   _PRE_PINS["PRE_<issue>_..."]` — draft prints each one) and the
   move's stale-read test is written against that attribute,
   as the existing ones are.

Two declared exceptions, both with standing examples in the set:

- `values_unrecorded: true` — the move's case is one the baseline
  never tracked (the piece territory case, move 4; the frames-2d
  workflow case, move 8). Its current fingerprint is derived live and
  never pinned, so the record carries only `supersedes` (with an
  empty `values`): the old value's only home.
- `forked_from: <seq>` — the move was recorded against the same base
  as an earlier move because both changes were in flight at once
  (move 10, #628, forked with move 9, #683; move 31, #1375, forked
  with move 30, #1372). For the cases the earlier move also touched,
  `supersedes` holds the fork point's values, not the fold's; for
  every other case it chains normally. `values` are the merged
  derivation, read once both changes stood on the tree. The
  declaration names the earlier move's standing number, so it is
  written when the two are reconciled — by then the earlier move
  has landed and its number stands.

## How the pins are derived

`_load_fingerprint_records` and `_fold_fingerprint_records` in
`test_smoke.py` read this directory at import. Records fold in
landing order: the standing records by `seq` (ties by pin), then
any in-flight records by pin — an unnumbered record folds where
its landing number will put it, after the standing chain. Each
record's `values` overwrite the running
fold; the final fold is `BASELINE_ACTION_FINGERPRINTS`, and each
record's `supersedes` is its `PRE_*` view. The load refuses in plain
words, naming the file, when a record is malformed (not JSON, a
duplicate `pin`, key sets that differ, a value that is not a
fingerprint, a no-op move), when a landed record's `seq` is not
the number its name carries or an in-flight record carries a
number at all, and when the chain breaks —
a record whose `supersedes` are not the values the fold held for
those cases (its declared fork aside). A broken record therefore
stops the suite loudly instead of reading as a pin.

## Provenance of the migrated set

The first thirty-four records were migrated from the dict block by
script and verified mechanically before the block was removed: the
fold of the migrated records equals the old
`BASELINE_ACTION_FINGERPRINTS` exactly, and every record's
`supersedes` equals the old `PRE_*` dict it is named for. Two more
moves (#1230, #1235) landed in the old style while the migration
was in flight; they were absorbed as records 035 and 036 when the
migration merged them in, verified the same way against the merged
tree's baseline. A third (#1007) landed the same way and was
absorbed as record 037. Two things the migration surfaced, recorded on the
records themselves (`migration_note`): move 9's branch-only values
were never kept (moves 9 and 10 carry the one merged derivation, as
the old baseline comment stated), and moves 30/31 are a second,
previously undocumented fork — the #1372 and #1375 re-pins were in
flight at once on 2026-12-11; #1372 landed first, and #1375's pin had
been recorded against the pre-#1372 base. Move 30's `values` are the
baseline values at its re-pin commit (`7c223bb5`), the state that
stood on main between the two landings.

The comment that stood over the old baseline dict, kept verbatim as
the baseline's provenance:

> The current fingerprint of every action case, re-recorded from
> the derivation after the judge joined the fingerprint (and
> re-recorded once more on the merged tree when this branch took
> in the main that had moved action:cutout's inputs again under
> it; the three card-feeding cases were re-recorded again for the
> #618 card redraw; tile and wang were re-recorded twice more —
> for the #683 recipe rewording and the #628 lock declaration,
> which landed on the same two recipe files and are pinned here
> as the one merged derivation; the five body-family cases were
> re-recorded again for the #721 starter facets, which landed on
> the character type file those cases run through; the five were
> re-recorded once more for the #724 shape-neutral starter, which
> landed on the same character type file; and every case was
> re-recorded once more for the #717 judge identity, which grew
> the judge part of every fingerprint from the judge's name to
> the judge itself; and the eleven reviewed cases were
> re-recorded once more for the #877 review fix, which changed
> what the VL review is sent and so the review identity those
> cases' judge parts carry; and action:flatanim was
> re-recorded once more for the #864 anim-qa scene
> configuration, which changed the strip judge's code its
> judge part carries; and action:body and action:smooth were
> re-recorded once more for the #1301 ear-lobe read, which
> changed the proportion measure the mesh judge and the check
> judge both reach; and the eleven reviewed cases were
> re-recorded once more for the #1375 frame sampler, which
> drops leftover pngs before it samples — video_frames reaches
> that function, so the review identity those cases carry
> moved; and action:body and action:smooth were
> re-recorded once more for the #1372 mesh check, which leaves
> an unmeasured piece count absent; and action:body and
> action:smooth were re-recorded once more for the #1371 mesh
> check, which refuses a mesh with no triangles at all): an entry the
> laptop records under one of these reads fresh.
