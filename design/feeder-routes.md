# Feeder routes

Status: record

What a staged entry's route denomination is — the route-form
question (issue #2473), collected whole. This document is the
question's input record: the substance that stood on the
issue's face, re-homed here under the design-documentation
re-homing sweep (unit DD-A, item DD-1(a1)) so the decision,
when it lands, lands on a document, not a thread. Its
standing purpose is to carry that decision's record when it
is made (item DD-1(a2)); under one of the candidate forms it
would also stand beside the registry that form creates
(item DD-1(b)).

This document decides nothing. The decision is plan step
49's, owed by the route form's owner; what follows is the
question and its collected substance, in the order the
Gather act on the issue's face assembled them (the
denomination statement, 2026-12-18).

## The denomination as it stands

Every entry staged into the GPU feeder declares a route:
`stage --route <name>` (protocol/laptop-queue.md). The
route is the key that scopes failure on the GPU channel —
a failed or refused job flags its route broken, the feeder
holds every entry on that route, and promotes the next
entry on a different route (issue #2394, as amended by the
Author 2026-12-17). The protocol's standing definition of
what the name declares is one sentence: the route declares
"the driver / workflow identity the entry runs". The
feeder's own docstring (tools/gpu_feeder.py) says the same.

The name itself is a free-text string, declared at staging
time. Both the queue client's stage check and the feeder's
entry check validate only that it is a non-blank string;
the feeder resolves the name against nothing — it reads
neither design/routes.yaml nor design/code-map.md at any
point. The route names in live use are per-line coinages.
Two stagings of the same line under two spellings are two
routes, and a misspelled route silently un-holds a broken
line's successors. That is the defect as filed (issue
#2473): the denomination does the job the address exists
to do — naming which line of work a job belongs to, so
failure lands on that line and the channel moves on — in a
local form no map carries and no check can judge.

## What stands settled

Three parts of the record are not in question, and the
decision does not reopen them:

- **The failure semantics stand untouched** — the Author's
  (#2394, as amended 2026-12-17): a failed or refused job
  flags its route broken; the feeder holds every entry on
  that route and promotes the next promotable entry on a
  different route; a route re-enters on a same-route
  success or on a re-stage after the failure. Only the
  denomination's form is in question.
- **The class vocabulary stands entire** — `class:
  cpu|gpu`, the closed touches list, the client's
  class_effective stamp (issue #2353): a resource axis,
  like the `needs:` family, not the work address.
- **A stage-time resolution refusal is a form this
  machinery already speaks**: the same queue client
  resolves an entry's release-condition references against
  the registry and the queue's records before any write
  (#2394), so resolving a staged route against a carried
  registry at stage time has a standing precedent at the
  same boundary.

## The specimen

The live specimen is the tuning line's route on the #2340
chain: `vl-tune-2340-mesh-v2`. Read as encoded facts, the
name carries three:

- the programme — issue #2340;
- the surface — mesh, against the same programme's smoke
  line;
- the corpus version — v2, part of the name, not
  decoration.

The grain the chain actually uses is the line at that
fineness: a mesh kit failure holds the mesh line, not the
smoke line, though both stand under #2340. And #2340 is a
programme — citation-organized, no area key, the standing
spine exception in design/issue-organization.md — so its
work has no door.job to give.

## Why the offered forms do not reach the specimen

The reassessment's filing (issue #2473) offered the
re-derived route two forms: the job's own `door.job`, or a
named standing line the map carries. The Gather act's
collected analysis records why neither, on the standing
record, denominates the routes actually in use:

1. **The protocol defines the route as a different thing
   than the address.** The address denominates the staged
   issue's work; the route, by the protocol's sentence,
   denominates the pipeline the entry runs. A line of
   work and an issue's address are the same only where
   one issue's work is one pipeline.
2. **The specimen fits neither offered form.** No
   door.job anywhere names a surface or a version, and
   the specimen's programme has no door.job at all (the
   specimen section above).
3. **The map carries no standing lines.**
   design/routes.yaml's top level is code_roots /
   file_types / doors / doorless_systems — the carried
   schema as adopted (plan step 27, issue #2463) has no
   lines section, and GameRight's carried form names none
   for this tree. "A named standing line the map carries"
   therefore names a registry that does not exist.
4. **The resolution's mechanics are undecided** (the fork
   stated below).
5. **The acceptance cannot be stated until the form
   is.** "The standing routes' failure-scoping behaviour
   identical" is checkable only once each standing
   route's re-derived name is denominated — and the
   registry's contents are part of the undecided design,
   not a list a Gather may coin.

## The candidate forms

**What is a route, in the carried form?** The candidate
forms, with their failure-scoping grain, as collected:

- **(a) The address** — the route is the door.job (or the
  standing exception word) of the work the entry serves.
  Grain: per-issue-address. Programme work takes its
  citation form; two issues sharing one pipeline split
  its failure scope, and one issue's two pipelines merge
  into one scope.
- **(b) A standing line in a registry the map carries** —
  lines named beside the doors (or on the spine), a
  staged entry's route resolving to a line; the line's
  name carrying its programme citation where the line is
  a programme's. Grain: per-line — the Author's
  amendment's own unit ("the next queued job that uses
  different routes"). The live specimen already speaks
  approximately this form; the registry's shape is the
  design act.
- **(c) The driver/workflow identity, resolved against
  the drivers' own carried registry** — the workflow/pair
  names the smoke corpus already uses (workflow:<name>,
  action:<name>) are a carried vocabulary of pipeline
  identities. Grain: per-pipeline. This denominates what
  the protocol's sentence says the route is, but scopes
  failure per workflow, where the chain's lines (a
  multi-workflow harvest → pilot → bar sequence) are
  coarser than one workflow.

## What the decision must settle

- **The form itself** — which of the candidate forms (or
  another) a route is, in the carried form.
- **Under a registry form, the registry's shape**: what a
  line is; where lines stand (a routes.yaml section
  beside the doors, the roadmap spine, or a registry
  document the map carries); who may name one; how a line
  versions.
- **The resolution mechanics**: stage-time resolution by
  the client (which runs on a desk's machine, beside a
  checkout) or feeder-side resolution (which needs a map
  source standing on the laptop, where the feeder runs
  and reads only the queue root). The two are different
  builds with different failure shapes, and the feeder's
  hold judges by whichever the choice makes true.
- **The registry's contents**: which lines stand — the
  #2340 smoke line, the #2340 mesh line, the watcher's
  corpus-feed line, the bench lines, and the rest of the
  standing registry read.
- **The acceptance's form**: the statement under which
  the standing routes' failure-scoping behaviour reads
  identical before and after the re-derivation.

One collected fact about the record, stated as process and
carried as no weight: the Gather act on issue #2473's face
closed with a labelled recommendation among these forms.
Under the Gather correction (the Author, 2026-12-19 —
Gather is structured collection; weighing and deciding are
Understand's), that recommendation stands set aside; it is
not repeated here, and this document argues no form.

## Standing meanwhile

Nothing changes on the channel while the question stands
open: routes are denominated as today, the #2340 chain
runs uninterrupted on its standing route (the filing's
own bar), and the class vocabulary and failure semantics
stand as they are. When the decision lands, its record
stands in this document, and issue #2473 shrinks to the
task card that points here.
