# Issue organization: born planned, triaged, distributable

Status: current plan

How DepthDriver's issues are organized so that work is planned,
triaged and distributable from the moment an issue is filed — not
sorted afterward by a separate pass. Ordered by Vira 2026-12-13,
ahead of the DD UI Covening, so the plan that session produces
files into this structure from its first item. The motivating
failure is on issue #431: a full board triage written as one
comment, a structure's job done by hand, once.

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
`group`, `stretch`, `want`.

**The labels filter, and derive nothing.** Three label families
ride on every issue — `lane:`, `state:`, `desk:` — and exist so
a person or an agent can cut the board by kind of work, by
readiness, or by owner with one filter. They are GitHub-side
filtering only: no tooling reads them to compute the roadmap,
and where a label and the derivation disagree, the derivation
is the record and the label is stale — fix the label on sight.

## The taxonomy

### Lanes — the kind of work

- `lane:gpu` — GPU-lane work: live generation, the laptop.
- `lane:cpu` — CPU code work.
- `lane:smoke` — The Smoke system and its judges.
- `lane:studio` — Studio UI and SPA surfaces.
- `lane:mesh` — Mesh generation and judging.
- `lane:voice` — The voice and audio programme.
- `lane:store` — Data stores and subject records.
- `lane:ci` — CI, harness and tooling.
- `lane:front-door` — Public surfaces and copy.
- `lane:program` — Programme structure and tracking itself.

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
required form fields — and with the three matching labels on:

1. **Lane** — one of the ten above.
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
- `lane:` names the item's kind (the SPA plan's items are
  `lane:studio`), `state:` its readiness, and a gated item's
  gate is the named predecessor, ruling or landing it waits on;
- `desk:` names the owning desk, or `pool` where the plan
  deliberately leaves the pick to the claiming desks;
- the evidence standard is the plan's own acceptance for that
  item, in the plan's words.

Sequencing lives in the spine: an item's place in the plan is
its roadmap item's milestone and group, and its dependencies
are its gates, named. Anyone can then read the plan off the
board — what is buildable, what waits on what, who holds what —
without asking the plan's author.
