# Subject operations and the agent surface

Status: current plan

> **Superseded in premise (2026-12-26):** the Author's layering ruling
> of that day (recorded on #1792 and #1793) inverted this design's
> premise — the agent surface sitting on the Studio is the design,
> and no shared subject-operations layer stands under the core for
> surfaces to call directly. The layer map below and its open
> questions fall with the premise. What stands in its place:
> `design/studio-capability-layer.md` (the capability layer) and
> issues #2872–#2874 (the one writer in the Studio, and the routes
> closed to it).

The design record for issues #1792, #1793 and #1794: the subject data
store is the core; the agent surface (MCP, CLI read/query) presents
it; the Studio is a supporting framework around that surface — so the
agent surface must not depend on the Studio. The rulings below are
Vira's, recorded 2026-12-13 on those cards. The open questions at the
end are hers; no build settles them.

## What stands today

The MCP server gets its store, game, marks, jobs and several
operations by constructing the Studio backend: `mcp/server.py`
imports `studio.api.Api`, `studio.backend.ApiError, Backend` and
`studio.substrate.Substrate`, and reaches the store through the Studio
object (`server.backend.store`, `server.backend.game`, and more). The
MCP job tools drive the Studio HTTP route functions in-process,
including a private one (`server.api._asks`). `ingest.py` also
constructs `studio.backend.Backend`. The step lifecycle — finish,
reopen and autotune with their gates, section saves, still approve and
reject, chain and preview edits, Build-list marks — exists only as
Studio code. Consequences: an agent-only install or process loads the
Studio; every operation the agent surface needs has to be added to the
Studio first; Studio refactors are also MCP refactors.

The same subject data also has two write paths with different rules
(#1793): Studio section saves enforce the step gates and skip
per-field value validation; the agent surface's writes validate each
value against the step's field spec and check no step gate — an agent
can rewrite a field of an approved, locked step that the Studio
refuses to touch, and the step stays "approved". Links have two
writers (the untyped `Store.link` and the typed `data.add_link`), and
`chain.edits` has two. Each fix has to be made twice, and they have
already diverged.

## The shared layer

A shared subject-operations layer under the core owns the session —
store, game, marks, jobs registry — and the operations: create,
sections and fields, links, refs, step transitions with their gates,
still state, marks and feedback.

- The Studio's `Backend` and `Api` become an HTTP adapter over the
  layer. MCP and the CLI call the layer directly. `mcp/cli.py` and
  `ingest.py` build the shared session instead of `Backend`.
- `ApiError` (an HTTP status) stays in the Studio; the shared layer
  raises plain errors that each surface maps.
- Job orchestration the MCP needs gets a public entry point in the
  layer instead of the Studio's private route function.
- The operations move out of `studio/steps.py`, `stills.py`,
  `subjects.py` and `marks.py` one family at a time; the Studio
  methods become one-line calls. An import-direction guard (#1795)
  lands as the last step of each move, so `mcp` cannot import `studio`
  again.

## One writer, one rule set

One writer per subject operation in the shared layer, applying one
rule set: field validation **and** the step gates, whichever surface
calls it. The rulings (Vira, 2026-12-13):

- Agents get the same gates as people. The unified writer applies the
  Studio's step gate (approved and locked steps) together with field
  validation.
- Agents may approve and reopen steps through the shared layer, with
  the same gates as people.
- Agents may approve pictures through MCP, under each agent's own
  permissions. Those permissions are configured outside the repo, as
  ruled on #1946; DepthDriver only records who approved. Picture
  approvals live in the store-owned shared picture registry (#1951),
  which both the Studio and agents write to.

`Store.link` is retired behind `add_link` — the typed-relations writer
(relations file, inverses, `max`, props, phases) — and the subject
page's second link form moves to the typed route. The two
`chain.edits` writers become one.

The concurrency contract: two writers editing different fields of one
record merge; two writers editing the same field conflict, and the
second write is refused rather than silently overwriting the first.

## The agent package

One `agent/` package holds the MCP tools, the agent-facing commands
and the prompts, offering only what fits the project's settings (the
project-uses declaration, design/project-uses.md). Vira's words
(2026-12-13): "Being able to access the prompts from the studio end is
important, because they drive the actual agent work in different
scenarios. We should probably set up an agent package that dynamically
adjusts depending on project (which should have replaced 'game' in the
nomenclature) configuration." The Studio and `agent/` sit side by side
on the shared layer, so the Studio can show and edit the same prompts
agents use. Generated agent skills follow in their own issue.

## The layer map

The target layout (#1794), in the framing of #1790: (a) the core
subject data store; (b) the agent surface; (c) the supporting
framework — routing and orchestration, drivers, imaging and ops,
media, Studio, smoke and QA, setup and doctor; (d) the output adapters
(engine delivery, training-dataset export, and similar).

- The store gets its own package — store, backends, schema, and the
  subject API from `data/` — with no imports from routing, media, host
  or Studio. What the core currently pulls in (the signer `who()`,
  machine paths, chain, bricks and style resolution) is injected or
  handed in by the caller. Audio and video embedding is called by the
  framework; the store only records results.
- The engine export and the delivery step's logic move to the
  output-adapter side (design/output-targets.md); the GPU lock and
  jobs move to the framework.
- `outputs/` holds the engine pieces. The loose media modules group
  by domain under `media/` — `media/audio`, `media/video`,
  `media/voice`. Jobs, profiles and the Build list get their own
  packages. Tool discovery and the doctor live outside `cli/main.py`.
  The roadmap reader (DepthDriver's own roadmap) moves to repo
  tooling.
- Sequencing: the agent-surface extraction and the duplicate-writers
  fix land first — they define the core API this layout moves into.

## Open questions

1. The shared layer's package name and placement. #1792 records it as
   a question for Vira; the layer's duties are decided, its name is
   not.
2. The migration timing: when the operations move out of the Studio
   package, and in what order the surfaces follow. The sequence within
   a move is recorded above; the timing across the programme is not
   ruled.
