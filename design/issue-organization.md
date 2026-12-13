# Issue organization: born planned, triaged, distributable

Status: current plan

How DepthDriver's issues are organized so that work is planned,
triaged and distributable from the moment an issue is filed — not
sorted afterward by a separate pass. Ordered by Vira 2026-12-13,
ahead of the DD UI Covening, so the plan that session produces
files into this structure from its first item. The motivating
failure is on issue #431: a full board triage written as one
comment, a structure's job done by hand, once.

## Revision — 2026-12-13: the geography axis moves from lane to row

Later the same night this structure stood up, Vira ruled
(main chat, 2026-12-13 03:09 CST): "Actually, fuck the
pilot. Let's just adopt it. It should have probably been set
up this way from the start." — adopting board-wide the
door/row triage proposed jointly by HQ and the GameRight
desk. The pilot she had approved five minutes earlier is
superseded by the adoption; what follows is the adopted
system.

What changed:

- **`lane:` is retired as an axis.** The hand-assigned label
  for the kind of work is replaced by the derived row (see
  Rows in the taxonomy). What the lane fused into one label —
  where the work lives and what it consumes — is separated:
  the row carries the where; what the work consumes is
  carried separately, by the `needs:` label family. One
  amendment, ruled the same night (2026-12-13 03:16 CST):
  GPU-requiring work carries the `needs:gpu` label — the
  first member of the `needs:` label family: one-purpose
  resource labels, issue-level, set at filing, distinct
  from the row axis (which is derived) and from `state:`
  (which is assigned). The batch-level resource qualifier
  the design first described derives FROM the issue-level
  markers a batch's issues carry, not instead of them —
  because the single-GPU-queue serialization rule routes
  on the marker per issue, not only per batch. (The
  `needs:` label family is not the item's `needs:` field:
  that field, in design/roadmap.yaml, names what a roadmap
  item waits on. The two share a word and nothing else;
  both names are settled, and neither is renamed.)
- **The row derivation has two moments.** At filing, a
  PREDICTION from the issue's record, recorded as the birth
  field Predicted row. At the pull request, a MEASUREMENT
  from the diff. A miss between prediction and measurement
  is reported like any other miss — data about the filing,
  not an embarrassment to hide.
- **Six exceptions, named in advance.** Cross-row work takes
  one primary row (the majority of files touched) with
  satellites recorded, never co-primary — and splits when
  the satellite half is independently buildable. Docs- and
  design-only work routes by door: the birth field carries
  `door:<name>`, the doc it amends; pure user-docs are an
  exception class with no row. Programme work is organized
  by its roadmap citation — the birth field carries
  `programme` — and carries no area key. Test-only work
  takes the row of the system its tests prove. A new file
  is UNMAPPED and fails loud: the code-map patch rides the
  same change, and a row is never guessed. Resource need is
  carried as above, by the `needs:` label family —
  `needs:gpu` its first member.
- **`desk:` is re-roled, not retired.** It named the
  per-issue assignee; it now names the batch owner of a
  row's queue. It stays a board label, and the label is its
  source: ownership is an act of assignment by the claiming
  desk — there is nothing to derive it from — so derivation
  renders it, never replaces it.
- **Claims key on the row.** A claim is normally a batch
  claim: one desk holds one row's buildable queue and
  claims each issue in it as part of that batch, so two
  batches cannot hold the same row and overlap is prevented
  structurally. The claim mechanics (the claim convention
  below) are unchanged.
- **`row:` labels are a cache, never the source.** Where a
  `row:` label appears on the board, it caches the
  derivation so the board can be filtered by area; the
  derivation — the code-map and the diff — is the record,
  and a stale cache label is fixed on sight, the rule the
  label layer already carries.

Amendments this revision makes to the standing text: the
two-layers section (the label families on every issue are
two, not three, with the `needs:` family riding where a
resource need applies, and the derived row stands with the
spine); the taxonomy
(the Lanes list is replaced by Rows, and Desks gains the
batch-owner role); the birth rule (field 1 is the predicted
row, and the matching labels at birth are two); the claim
convention (batch claims keyed on the row); and the
plan-filing section (an item's area is its predicted row,
not a lane). The birth rule's other five fields, the gate
rule, the triage rule, the claim mechanics and the reserved
terms stand unamended.

## The two layers

The organization has two layers, and they do different jobs.
Keeping them apart is the whole design.

**The spine is `design/roadmap.yaml`, and it derives.** The
roadmap's items are the plan. GameRight's tooling reads the yaml
and computes each item's state live from the board state of the
issue the item cites — an item is done when its cited issue is
closed, in flight while it is open and claimed, and so on. The
yaml is the only layer that derives anything. An item with no
issue to cite carries a `manual:` field saying why it is tracked
by hand. An issue no item cites yet joins the plan by carrying a
`milestone:<id>` group label: `sync` imports labelled issues into
the roadmap's holding pen, where they wait to be taken up into
items. The shipped item keys are exactly: `id`, `title`,
`milestone`, `pillar`, `issue`, `manual`, `status`, `needs`,
`group`, `stretch`, `want`. (The item's `needs:` field in
that list names what an item waits on; it is a roadmap.yaml
field, not the `needs:` label family of the revision
section — the two share a word and nothing else.)

**The labels filter, and derive nothing.** Two label families
ride on every issue — `state:` and `desk:` — and exist so a
person or an agent can cut the board by readiness or by owner
with one filter. A third family, the `needs:` label family,
rides only where it applies: one-purpose resource labels, set
at filing (see the revision section). They are GitHub-side
filtering only: no
tooling reads them to compute the roadmap, and where a label
and the derivation disagree, the derivation is the record and
the label is stale — fix the label on sight. The third axis,
the area of work, is not a hand label at all: it is the
issue's row, derived from the code-map (see Rows in the
taxonomy), and it stands with the spine. A `row:` label,
where one appears on the board, only caches that derivation
so the board can be filtered by area — the derivation is
the record, never the cache.

## The taxonomy

### Rows — the area of work, derived

An issue's row is the system in design/code-map.md whose
files its work touches. It is derived, never assigned: the
birth field Predicted row records the prediction from the
issue's record, and the pull request's diff is the
measurement. The code-map is CI-checked — UNMAPPED, MISSING
and DUPLICATE all fail — so a derived row cannot drift the
way a hand label does. The rows are the code-map's own rows,
and the code-map is their definition; this doc keeps no
second copy of the list to drift against it. The six
exceptions — cross-row primary and satellites, docs- and
design-only work by door, programme work by citation,
test-only work by the system its tests prove, new files
failing loud, resource need by the `needs:` label family —
are recorded in the revision section above. (Before the
2026-12-13 revision this axis was the `lane:` label family;
those labels are retired, and existing issues keep them
only until the derivation pass records their rows.)

### States — where the work stands

- `state:buildable` — Buildable now: no gate; unclaimed or claimed.
- `state:gated` — Waits on a gate named in the issue's body.
- `state:standing` — A standing tracker, protocol or watch: open by design, not by neglect.
- `state:in-flight` — Claimed and being worked now.

`in-flight` is never a birth state: an issue is born buildable,
gated or standing, and reaches in-flight only by being claimed.

### Desks — who owns it

- `desk:hq` — DepthDriver HQ.
- `desk:timelapse` — The Timelapse desk.
- `desk:video-a` — The Video A — Backup desk.
- `desk:video-b` — The Video B — Backup desk.
- `desk:isekai` — The Isekai desk.
- `desk:cutter` — The Cutter desk.
- `desk:marketing` — The Marketing desk.
- `desk:hub` — The hub desk (the game project's hub).
- `desk:pool` — Buildable and unowned: any desk may claim it.

A `desk:` label names the batch owner of a row's queue: the
desk that holds that queue for a batch pass. The label is
the source of the ownership — an act of assignment by the
claiming desk, not a derivation — so derivation renders it
and never replaces it.

## Reserved terms

Some words are reserved: each names exactly one thing in the
taxonomy, the data model and surface copy, and is never used
loosely for anything else. A name collision on a reserved term
is a defect, filed like any other (Vira's ruling, 2026-12-13).

- **scene** — a story contains multiple scenes; a scene is
  that unit of a story, and nothing else. The word is not a
  synonym for a surface, a step, a shot, a grouping of work or
  a unit of organization, and no other concept in the taxonomy
  or the data model takes the name. The standing item that
  carries this reservation is issue #1744.

## The birth rule

An issue is born with six fields filled — the bug, feature and
work templates in `.github/ISSUE_TEMPLATE/` carry them as
required form fields — and with the two matching labels on:

1. **Predicted row** — the code-map system whose files the
   work is expected to touch, or one of the exception words:
   `door:<name>` for docs- or design-only work, `programme`
   for work the roadmap citation organizes. The prediction
   is made from the record at filing and measured against
   the pull request's diff; a miss is reported, not hidden.
2. **State at birth** — buildable, gated or standing.
3. **Gate** — `none` when buildable. Otherwise the gate itself,
   named in the body: the ruling it waits on, the landing it
   waits on, the hardware it waits on. A name, not a category.
   The `state:gated` label without the gate named in the body
   is not a gated issue; it is an unexamined one.
4. **Owner desk** — one of the nine above; `pool` when the work
   is buildable and deliberately unowned.
5. **Roadmap citation** — exactly one of the spine's three
   routes: (a) the id of the roadmap item that cites this issue
   in its `issue:` field, or will cite it in the same change;
   (b) the `milestone:<id>` group label this issue carries, so
   `sync` imports it into the holding pen; or (c) for a manual
   item, the `manual:` reason it stands on. There is no fourth
   route: an issue with no citation and no milestone label is
   invisible to the derivation, which is a birth defect, not a
   filing style.
6. **Evidence standard** — what proves the work done: the check,
   the measurement, the read, stated so a reviewer can hold the
   work to it.

## The claim convention

Claiming moves three things together, in the same breath: the
`/claim` comment on the issue, the `state:` label to
`state:in-flight`, and the `desk:` label to the claiming desk
(replacing `desk:pool`). Releasing reverses them: the labels go
back to `state:buildable` and the desk the work returns to —
usually `desk:pool`. Closing an issue retires its state label
with it. A claim that moves only the comment leaves the board
lying about who holds what; the three are one act.

Claims key on the row. The normal claim is a batch claim:
the claiming desk holds one row's buildable queue and posts
the claim on each issue in it as part of that batch —
"Claimed by <desk> as part of the <row> batch" — so two
batches cannot hold the same row, and overlap is prevented
structurally rather than by vigilance. A collision on a
single issue yields that issue out of the batch without
unwinding the rest. A lone issue in an otherwise empty queue
is still claimed singly: batching is an efficiency, never a
gate.

## The triage rule

The board is the triage. The claimable pool is a filter —
`state:buildable` with `desk:pool` — not a meeting and not a
pass. Gated work is a filter too (`state:gated`, each gate read
in its body), and standing work is a third (`state:standing`).
A separate triage pass over the open board is therefore a
defect of the birth structure, not a recurring job: when one
seems needed, the finding is that issues were born without
their fields, and the fix is at the birth, not in a new pass.
The one exception is the legacy board — issues filed before
this structure stood are backfilled into it once, and the
backfill is a landing, not a habit.

## How a plan files into the structure

A plan — the DD UI Covening's SPA plan is the first — does not
land as a pool of issues to be sorted later. Each plan item is
born as its own issue, in the structure from its first line:

- its roadmap item is written or amended in `design/roadmap.yaml`
  in the same change, citing the issue in `issue:` — or the item
  is grouped under a `milestone:<id>` label the issues carry,
  so the sequence derives from the spine, never from a comment;
- the predicted row names the item's area (the SPA plan's
  items predict the Studio row), `state:` its readiness, and
  a gated item's gate is the named predecessor, ruling or
  landing it waits on;
- `desk:` names the owning desk, or `pool` where the plan
  deliberately leaves the pick to the claiming desks;
- the evidence standard is the plan's own acceptance for that
  item, in the plan's words.

Sequencing lives in the spine: an item's place in the plan is
its roadmap item's milestone and group, and its dependencies
are its gates, named. Anyone can then read the plan off the
board — what is buildable, what waits on what, who holds what —
without asking the plan's author.
