# Issue organization: born planned, triaged, distributable

Status: current plan

How DepthDriver's issues are organized so that work is planned,
triaged and distributable from the moment an issue is filed —
the birth fields below, held by a sorting step after filing whose
mechanical half runs automatically and whose judgment half runs
on the Author's ask (the sorting revision below). Ordered by Vira 2026-12-13,
ahead of the DD UI Covening, so the plan that session produces
files into this structure from its first item. The motivating
failure is on issue #431: a full board triage written as one
comment, a structure's job done by hand, once.

## Revision — 2026-12-13: the geography axis moves from lane to row

Vira ruled the same night (main chat, 2026-12-13 03:09
CST): "Actually, fuck the pilot. Let's just adopt it. It
should have probably been set up this way from the start."
— adopting board-wide the HQ + GameRight door/row proposal;
the pilot approved five minutes earlier is superseded.
What changed:

- **`lane:` is retired as an axis**, replaced by the derived
  row (see Rows in the taxonomy). What the lane fused — where
  the work lives, what it consumes — is separated: the row
  carries the where, the `needs:` label family the rest.
- **The row derivation has two moments**: a PREDICTION at
  filing, from the issue's record, recorded as the birth
  field Predicted row; and a MEASUREMENT at the pull request,
  from the diff. A miss between them is reported like any
  other miss.
- **Six exceptions, named in advance.** Cross-row: one
  primary row (majority of files), satellites recorded,
  never co-primary; split when the satellite half is
  independently buildable. Docs/design-only: routes by
  door — `door:<name>`, the doc it amends; pure user-docs
  have no row. Programme: organized by its roadmap citation
  (`programme`), no area key. Test-only: the row of the
  system its tests prove. New files: UNMAPPED fails loud —
  the code-map patch rides the same change; a row is never
  guessed. Resource: the `needs:` label family.
- **The `needs:` label family** (amendment, ruled the same
  night, 2026-12-13 03:16 CST): one-purpose resource labels,
  issue-level, set at filing — distinct from the row axis
  (derived) and from `state:` (assigned). Its first member
  is `needs:gpu`, for GPU / laptop-queue work; a batch's
  resource qualifier derives FROM its issues' markers, not
  instead of them — the single-GPU-queue rule routes on the
  marker per issue too. Not the item's `needs:`
  field (see the spine section): the two share a word and
  nothing else; neither name is renamed.
- **`desk:` is re-roled, not retired**: from per-issue
  assignee to batch owner of a row's queue. The label stays,
  and the label is its source — ownership is an act of
  assignment, so derivation renders it, never replaces it.
- **Claims key on the row**: the normal claim is a batch
  claim (one desk holds one row's queue), so two batches
  cannot hold the same row. The claim mechanics below are
  unchanged.
- **`row:` labels are a cache, never the source**: where one
  appears, it caches the derivation for filtering; the
  code-map and the diff are the record, and a stale cache
  label is fixed on sight.

Amendments to the standing text: two-layers (families on
every issue: two, plus `needs:` where it applies; the row
stands with the spine); taxonomy (Lanes replaced by Rows;
Desks: batch-owner role); birth rule (field 1 is the
predicted row; labels at birth are two); claim convention
(batch claims); plan filing (an item's area is its
predicted row). The other five birth fields, the gate rule,
the triage rule, the claim mechanics and the reserved terms
stand unamended.

## Revision — 2026-12-13: sorting after filing is a standing step

Ruled the same day, on issue #1901's thread, after an evidence
review (filer-chosen rows ran about 17% wrong; a row guessed from
file paths was right about 70% of the time; 91 of 92 recent issues
carried no roadmap citation; the intake sort that had run by hand
stopped 13–23 minutes after the filings it covered). What changed:

- **A sorting step after filing is accepted.** The triage rule
  below no longer calls a separate pass a defect: issues are born
  with the fields the filer supplies, and sorting holds every
  filing to the structure afterward.
- **The split is mechanical / judgment.** The mechanical half
  runs automatically — on each new issue, plus a periodic sweep
  for misses: the default `state:` and `desk:` labels where no
  form supplied them, the form's answers copied into the
  `state:`/`desk:`/`needs:` labels, and a suggested row and door
  posted on the issue. The machinery is the issue sorter
  (tools/issue_sort.py, run by .github/workflows/issue-sort.yml;
  settings in .github/issue-sort.yml). The judgment half —
  confirming suggested rows, spotting exceptions, naming gates —
  runs whenever the Author asks an agent.
- **A machine-guessed row is a suggestion, never the record.**
  It is posted as a suggestion until someone confirms it; the
  derivation record (the birth field, or a board-finish derivation comment)
  remains the only record of a row.
- **Blank issues are off** (`blank_issues_enabled: false`):
  every issue goes through a template in the chooser. Filings
  that bypass forms anyway — `gh issue create`, the API — are
  sorted on arrival like everything else.
- **The roadmap citation's timing moves to plan intake.** It is
  added when the issue is taken into the plan, not at filing;
  field 5 below keeps its three routes, and an issue not yet
  cited is unplanned, not mis-born.
- **Community templates are sorted on arrival** under fixed
  per-template defaults (style pack → Style, benchmark → Bench,
  and the rest as declared in .github/issue-sort.yml), instead
  of carrying the birth fields themselves.
- **What an agent or CLI filer supplies** is what proves the
  work done, any known gate, and the file or area involved —
  the full six-field body block is not imposed at filing.

## Revision — 2026-12-16: the state axis consolidates onto the cross-repo vocabulary

Ruled by Vira and routed by main (2026-12-16 04:23 CST): the
state axis speaks the cross-repo vocabulary, and no private
`state:*` spelling survives. What changed:

- **The state labels are the cross-repo spellings** —
  `blocked`, `needs-design-decision`, `awaiting-verdict`,
  `waiting-external` — plus the claim's own `claimed`. The
  retired spellings fold as follows: `state:blocked` reconciles
  into `blocked` per issue (the label stands only where a
  blocker is named on the face or in a native blocked-by
  relationship; a spelling with no blocker anywhere comes off
  as stale, the reason posted on the issue);
  `state:design-owed` is governed by the design-review pass's
  determinations, not a rename — `needs-design-decision`
  stands on exactly the issues the pass sustained;
  `state:decision-owed` and `state:gated` fold into
  `awaiting-verdict` (approval-gated work waits on the
  Author's verdict); `state:in-flight` retires (`claimed` is
  the word); `state:buildable` and `state:standing` retire as
  spellings, below.
- **Buildable is a derivation, never a label.** An open issue
  carrying none of the state labels and no claim derives
  buildable by query — tools/route.py's `derive_state` is the
  derivation's home, and the sorter derives states through
  it. Where several state labels stand together, the first in
  the order blocked, needs-design-decision, awaiting-verdict,
  waiting-external, claimed is the operative state: a wait
  outranks a claim.
- **Standing is the residue the vocabulary does not express.**
  A standing tracker's nature stands on its face; no label
  carries it, and no filter derives it. That is named here
  rather than kept as a private spelling.
- **The sorter stops writing state labels**, except one: the
  form's `gated` State at birth answer takes `awaiting-verdict`
  on an issue no state label stands on yet. The settings lose
  their state default — the desk default stands alone.
- **Claims move the `claimed` label**, as the claims machinery
  already had it; the claim convention below is amended to say
  so, and the triage rule's filters are restated as the
  derivation's queries.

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
`group`, `stretch`, `want`. (The item's `needs:` field there
names what an item waits on — a roadmap.yaml field, not the
`needs:` label family of the revision section.)

**The labels filter, and derive nothing.** The `desk:` family
and the state labels — the consolidated vocabulary: `blocked`,
`needs-design-decision`, `awaiting-verdict`,
`waiting-external`, `claimed` — ride on issues so a person or
an agent can cut the board by readiness or by owner with one
filter. They are GitHub-side filtering only: no tooling reads
them to compute the roadmap, and where a label and the
derivation disagree, the derivation is the record and the
label is stale — fix the label on sight. Two states carry no
label at all: buildable is derived by query (an issue with no
state label and no claim), and a standing tracker's nature
stands on its face. The area axis is not a hand label: it is
the issue's row, derived from the code-map (see Rows) and
standing with the spine; a `row:` label only caches it for
filtering.

## The taxonomy

### Rows — the area of work, derived

An issue's row is the system in design/code-map.md whose
files its work touches. It is derived, never assigned: the
birth field Predicted row records the prediction, and the
pull request's diff is the measurement. The code-map is
CI-checked — UNMAPPED, MISSING and DUPLICATE all fail — so
a derived row cannot drift the way a hand label does. The
code-map is the rows' definition; this doc keeps no second
copy of the list to drift against it. The six
exceptions are recorded in the revision section above.
(Before this revision the axis was the `lane:` family;
existing issues keep those labels until the derivation pass
records their rows.)

### States — where the work stands

The state axis speaks the cross-repo vocabulary (the
2026-12-16 consolidation, above). The labels:

- `blocked` — A blocker is named on the issue's face or in a
  native blocked-by relationship.
- `needs-design-decision` — A design question genuinely
  awaits the Author's ruling.
- `awaiting-verdict` — The work waits on the Author's
  verdict: an approval gate named in the body, or a decision
  the record awaits.
- `waiting-external` — The work waits on something outside
  the house.
- `claimed` — Claimed and being worked now (the claims
  machinery's label, never a birth state).

And two states no label carries:

- **buildable** — derived by query: an open issue carrying
  none of the labels above. Never written, by anything.
- **standing** — a standing tracker, protocol or watch: open
  by design, not by neglect. Its nature stands on its face;
  the vocabulary does not express it, and that residue is
  named rather than spelled privately.

An issue is born buildable, gated (it takes
`awaiting-verdict`) or standing, and is claimed only after
birth. Where several state labels stand together, the
derivation's precedence (tools/route.py's `derive_state`)
names the operative one.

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

A `desk:` label names the batch owner of a row's queue; the
label is the source of that ownership (see the revision
section).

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
   work is expected to touch, or an exception word:
   `door:<name>` (docs/design-only), `programme`
   (citation-organized). Predicted from the record at filing,
   measured against the pull request's diff; a miss is
   reported, not hidden.
2. **State at birth** — buildable, gated or standing.
3. **Gate** — `none` when buildable. Otherwise the gate itself,
   named in the body: the ruling it waits on, the landing it
   waits on, the hardware it waits on. A name, not a category.
   An issue standing `awaiting-verdict` without the gate
   named in the body is not a gated issue; it is an
   unexamined one. The gate's
   record is three names, not one: the gate, the expiry
   condition that ends the wait, and the watcher who reads
   for it (the deferral record, below).
4. **Owner desk** — one of the nine above; `pool` when the work
   is buildable and deliberately unowned.
5. **Roadmap citation** — exactly one of the spine's three
   routes: (a) the id of the roadmap item that cites this issue
   in its `issue:` field, or will cite it in the same change;
   (b) the `milestone:<id>` group label this issue carries, so
   `sync` imports it into the holding pen; or (c) for a manual
   item, the `manual:` reason it stands on. There is no fourth
   route. The citation's timing is plan intake, not filing
   (the sorting revision above): an issue with no citation yet
   is unplanned, not mis-born — but once it is taken into the
   plan, an issue with no citation and no milestone label is
   invisible to the derivation, which is a defect, not a
   filing style.
6. **Evidence standard** — what proves the work done: the check,
   the measurement, the read, stated so a reviewer can hold the
   work to it.

The labels are put on by the sorter, not by the filer's
hand: the mechanical half of sorting (the sorting revision
above) reads the fields above when the issue lands and applies
the matching `desk:` label — and `awaiting-verdict` when the
State at birth answer is gated, and `needs:gpu` when the GPU
field is ticked — or the standing desk default where a filing
supplied no answer. Buildable and standing births take no
state label: the one is derived, the other stands on the
issue's face. A filer without label rights is held to the
same structure as one with them, because the labels were
never the filer's to apply.

## The deferral record

A gate is a deferral, and a deferral is only recorded with
three names in its own record: the gate, its expiry
condition, and its watcher. The gate is what the work waits
on (birth field 3). The expiry condition is what ends the
wait — a date, an event, or the word of the person who
parked it. The watcher is who reads for that condition: a
desk, an owner, a standing check. A deferral missing any of
the three is not recorded at all: it is filed as a finding
against itself, and the finding stands as its record until
the three names stand.

The rule is dated 2026-12-13 and ordered by Vira, out of the
deferral sweep HQ ran that day. The sweep's findings were
mechanism gaps — deferrals whose expiry nobody could have
seen expire. The type specimen is #305: its ground was the
video work, the entry window closed on 2026-12-11, and the
deferral stood two more days because its record carried the
ruling but no expiry date and no owner; it surfaced only
because Vira asked.

One carve-out, ruled the same day: a pending privacy or
security cleanup never gets a public tracking item. A public
item announcing it advertises the very thing the cleanup
exists to quietly remove. Its home is the local record only,
and the rule applies to it there instead — the expiry
condition and the watcher named in the local record, and
the watcher reads for it there.

The rule binds deferrals recorded from its date. The
templates carry the expiry and watcher fields beside the
gate, so a gated issue is born with the three names or is
not born gated.

## The claim convention

Claiming moves three things together, in the same breath: the
`/claim` comment on the issue, the `claimed` label on, and
the `desk:` label to the claiming desk (replacing
`desk:pool`). Releasing reverses them: the `claimed` label
comes off (the issue derives buildable again, or whichever
wait its labels name) and the desk returns to the desk the
work returns to — usually `desk:pool`. Closing an issue
retires its claim with it. A claim that moves only the
comment leaves the board lying about who holds what; the
three are one act.

Claims key on the row: the normal claim is a batch claim —
"Claimed by <desk> as part of the <row> batch" — one desk
holding the row's buildable queue, so two batches cannot
hold the same row. A collision yields the one issue out of
the batch; a lone issue is claimed singly. Batching is an
efficiency, never a gate.

## The triage rule

The board is the triage. The claimable pool is a derivation —
the buildable query (no state label, no claim) with
`desk:pool` — not a meeting and not a pass. Gated work is a
filter too (`awaiting-verdict`, each gate read in its body).
Standing work has no filter: it is read off the issues' faces,
the residue the vocabulary does not express.
Sorting after filing is a standing step, not a defect (the
sorting revision above): the mechanical half runs on its own —
the sorter on each new issue, and in its sweep for misses —
and the judgment half runs when the Author asks an agent.
What remains a defect is an issue whose sorting neither half
can settle sitting unnamed: the sorter names what it could not
settle in its comment, in plain words, at the moment it can
still be cured. The legacy board — issues filed before this
structure stood — is backfilled into it once, and the backfill
is a landing, not a habit.

## How a plan files into the structure

A plan — the DD UI Covening's SPA plan is the first — does not
land as a pool of issues to be sorted later. Each plan item is
born as its own issue, in the structure from its first line:

- its roadmap item is written or amended in `design/roadmap.yaml`
  in the same change, citing the issue in `issue:` — or the item
  is grouped under a `milestone:<id>` label the issues carry,
  so the sequence derives from the spine, never from a comment;
- the predicted row names the item's area (the SPA plan's
  items predict the Studio row), its state its readiness (a
  consolidated label, or the buildable derivation), and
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
