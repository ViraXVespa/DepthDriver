# Session form

Status: settled

How a work session in this tree carries its own state: the
session form DepthDriver adopts from GameRight's carried
worker protocol (plan step 56, issue #2596), in the carried
form, as a fresh adoption weighed on the form's own evidence
— step 21's simulated-runs record (GR #1358), step 23's
landed carry (GR #1334, PR #1366) — not a restoration owed
by a prior disposition. The machinery is GameRight's,
adopted as carried and not rebuilt here; this record states
the form's standing in this tree. The protocol's own
statement stands in GameRight's `docs/slice.md`; this record
is the adoption, not a second printing of the protocol.

## The form, at its centre

The runs record's third disagreement fixes the adoption's
aim: what the demo's system has that an improvisation lacks
is not a packet budget or a packet — it is the **maintained
index with its delta log** underneath the packet. The form
adopts in that order:

- **The index.** A session's context index, seeded shallow
  and honest from the carried map — `design/routes.yaml`'s
  door.job entry plus `design/code-map.md`'s declared names:
  the job doc as a core body, the door's key files as
  declared-names inventories, candidates each carrying a
  condition, an explicit `unresolved:` line naming what does
  not stand on disk, and item ids stable across the gather
  space. The index is a budgeting instrument: it spends
  context only where a name proves relevant. Bodies are
  bought per-function with a stated why — names, then a
  file, then one function's body — never a paste of the
  tree.
- **The delta log.** The index's every adjustment is logged
  with its argv and reason in `_logs/gather/delta.jsonl`;
  a refresh re-seeds from the map and replays the log, so
  maintained state survives re-derivation. An unstated
  reason stands in the log as a stated `(none)`, never a
  silent one.
- **The card.** `session-plan.md` in the worktree root is
  the index's session surface: the session's working state
  in one file, seeded by `gameright slice start` (or written
  by `slice open` beside the worktree it creates). Its first
  line states what it is — same-worktree continuity after a
  compact; not a task file and not a survey handoff.
- **The packet.** `gameright slice expand` builds the
  session's context packet from the index and from nothing
  else. The packet is small because the index is stingy; the
  character budget is a backstop, and what it leaves out is
  listed with the `--only` that opens it, never silently
  dropped. `--check` resolves every item and writes nothing;
  an item that no longer resolves stands in the packet as
  UNRESOLVED and fails the run.

## Address and refusal

A session's work is addressed `door.job` against this tree's
carried map — the same address the packet, the verdict and
the batch key on. The seed resolves the address before
writing: an undeclared door, a job the door does not carry,
or a door/job doc missing on disk refuses the seed, naming
each miss. An address wrong by one letter fails at open,
not later in someone's reading. The base is never the
fallback.

## Two write disciplines in one card

- The **kept heads** — Outcome, Open questions, Changed
  files, Latest results — are written by hand, above the
  gathered marker, in the same turn a fact lands. A refresh
  never drops them.
- The **index and the Approach** move only through
  `gameright slice adjust`. Nothing else writes them.

The **Approach** is the edit in the order to type it, and
its writer refuses: empty text, over 4,000 characters, or a
`##` heading line. Where the session's work decides
something, the card's identity carries `decides: yes` and
the Approach must carry its weighing — the far-side costs
priced, the presumptions named, what would change the
choice — or it is refused the same way. A session that
decides nothing is seeded `--no-decides`; the opt-out
stands in the identity, never as a silent default.

## The species boundary

Two continuity instruments stand in the house, and the form
keeps them apart on purpose:

- The **card** is per-worktree, same-session continuity. It
  is gitignored (its name, and the packet's, recorded in the
  repo's `.git/info/exclude` by `slice open`), never
  committed, never a task file.
- The **survey handoff** is a committed, cross-session task
  file — a different species, with its own Ledger confession
  (decisions that were the User's, assumptions carried,
  also-changed) and its own enforcement. Step 22's scope
  carried the boundary and filed the handoff's machinery as
  its own GameRight build; it did not land as a slice verb.
  This adoption takes the species and its boundary as
  stated — the handoff is never merged into the card, and
  the card never stands in for one — and builds no handoff
  machinery. When that build lands on the GameRight side,
  this tree takes it as carried, as it takes the slice
  verbs.

Desk-level continuity (a desk's own continuity file, kept
outside this tree) stands on the handoff's side of the
boundary: cross-session working state, not a card. This
adoption does not re-home it; it names the discipline it
already runs — current-state heads over a dated log — as
the desk-level form of the same two disciplines.

## What is not adopted

- **The demo's commit ritual and week-branch programme.**
  The carry did not carry them as tools (they are the
  programme's, not the protocol's); their no-quiet-bypass
  principle already stands as this house's landing
  discipline through the dispatch form.
- **pc-offload as a skill.** Step 22 settled the unit of
  carry as the interface, not the teaching text; the skill
  is not re-created here as prose. The read discipline the
  interface taught stands in the carried docs' rules: read
  the packet file freely, read run results through their
  summaries, never open raw logs as a substitute for either.
- **A DepthDriver-local session form.** Weighed and refused
  on this issue's face: a local prose form teaches a surface
  the harness does not provide — the failure the census
  graded — and drifts from the carried machinery it would
  shadow.

## Configuration

The demo's session system was a reference under development,
not a finished spec. Where a configuration need — local-AI
or model/subagent routing, aimed at token efficiency —
conflicts with the demo's form, the configuration
accommodation governs and the divergence is named on the
record, per the qualification carried on GR #1334's face.

## The substitute, retired

Until this record landed, this tree's standing substitute
for the session form was the dispatch skill's prose, named
as such by plan step 56. On this record's landing the
substitute retires: the form above governs DepthDriver work
sessions, and a session's first read is its card.
