# Design index

This is the design home for DepthDriver itself: the settled designs for
the tool — what it is, how its parts are shaped, and why. A design that
governs build work is written here (and its open questions answered by
Vira) before or alongside the build, and this index is the map of those
documents. It is not the queue: what is planned, in flight and done
lives in the roadmap (`design/roadmap.yaml`, rendered to `ROADMAP.md`)
and the repo's issue record — this index names only documents that
exist.

Status key: **settled** = decided and in force; **in build** = decided,
being built; **open** = questions still Vira's to answer. The vocabulary
is closed, and it is declared in the two folder indexes and nowhere
else. In the tables below, a doc's status is its lifecycle word; a
short note after a dash may add where it stands ("settled — built",
"settled — in build") without changing the word.

Rules that apply to every doc here:

- Design docs describe DepthDriver; agent protocol docs live in
  `protocol/`. Never mix the two in one file.
- A design choice that is Vira's and unmade stays an open question in
  the doc. It is never filled in by assumption.
- This folder is the canonical home. Copies in agent workspaces are
  working detail, not the record.
- The machine-readable doors into this folder are `routes.yaml`
  (GameRight's doc system, adopted in issue #585): every doc here has
  a door, `gameright look route` reads them, and `gameright prove
  load-graph` holds the doors and the docs in agreement. `routes.yaml`
  also declares the repo's `code_roots` (`depthdriver`, `tools`).

## What does not live here

- **Operator and how-to docs** stay in `docs/` (the CLI reference,
  `docs/SMOKE.md`, `docs/CONFIG.md`, and the rest) — they describe how
  to use what exists, not what was designed or why.
- **The spec machinery** stays where it is: `docs/SPEC.md`. The roadmap
  is the exception — it lives here now, under the GameRight adoption
  (issue #585): its source is [`roadmap.yaml`](roadmap.yaml) (the
  migration is issue #587), rendered to the root `ROADMAP.md` and the
  README's roadmap block. The old machinery has retired with the
  adoption — the generated `docs/ROADMAP.md` is a pointer to it, and
  `spec.yaml`'s roadmap role ended with the consumer carry-over
  (#588), which deleted the file.
- **The per-change decision log** stays in `docs/decisions.md` —
  short, dated, final entries. A full design that a decision grows
  into is written here and linked from the log.
- **Design notes in `docs/design/`** were the older, pre-folder-system
  notes. The settled ones were promoted here on 2026-12-09 (issue
  #589) by copy + pointer: the canonical text lives in this folder,
  and the `docs/design/` file is a one-line pointer, because code
  comments, docs and older records still cite the old paths. Three
  notes stay in `docs/design/` as themselves: `part-b.md` (the
  superseded umbrella draft the promoted designs were split from),
  `design-questions.md` (the decision record for the forty founding
  questions — a log, not a design) and `inspirations.md`
  (external-inspiration audit notes — reference, not a design for
  DepthDriver). New settled designs land here directly.
- **Design-level numbers** do not live here as doc tables.
  DepthDriver's numbers are product data — sizes in
  `depthdriver/catalog/sizes.yaml`, hardware picks in `profiles/` —
  read by the runtime itself, so a `design/tunables*.md` copy would
  be a second source of truth. The call is recorded on issue #589.

## Foundation documents (in place)

| Doc | What it is |
|---|---|
| `studio-rebuild.md` | The complete from-scratch design for the studio UI rebuild — palette, semantics, vocabulary, navigation, every screen, the responsive system, the failings register, the extension rules, and the verification standard. Ordered by Vira 2026-12-08; build amended the same day to a hard delete + one cutover (see `protocol/studio-cutover.md`). |

## Studio

| Doc | Covers | Status |
|---|---|---|
| `studio-rebuild.md` | The studio interface layer, designed as if the old UI does not exist: §§2–6 the system (palette, colour semantics, state vocabulary, navigation, components), §7 every screen, §8 the responsive system, §9 the failings register, §10 the extension rules, §13 the verification standard. | settled — in build |

## The tool's designs (promoted from `docs/design/`, 2026-12-09)

| Doc | Covers | Status |
|---|---|---|
| `benchmarks.md` | The benchmark system: testing and scoring model setups on the same work, batches run from the studio, results feeding hardware profiles and Working / Broken marks. | settled — built |
| `bricks.md` | Bricks: the reusable step pieces combined and rearranged to add or remove steps in a subject's final workflow. | settled — built |
| `code-map.md` | The code map: one row per system, naming its live files, checked against the tree by the GameRight tooling (`gameright doc code-map check`). | settled — built |
| `cutout-rig.md` | 2D cutout rigs: turning one finished character picture into named full-canvas layers plus the parts data an engine needs to pose them. | settled — built in the M7 pass |
| `dialogue-choices.md` | Authored dialogue decisions: the points where a conversation offers options, and the identity a picked option carries so conditions can test it. | settled — in build |
| `game-data.md` | The game data store: a game's things, descriptions, lore, dialogue, tags, typed relationships and assets in one place. | settled — built |
| `guide-redraw.md` | Guide-render → redraw → verify-against-guide: making views and frames that agree with each other. | settled — built |
| `interaction-history.md` | Interaction history and progression conditions: what interactions subjects can have had, the game's global flags, and compound conditions over both. | settled — built |
| `mcp-server.md` | The MCP server (`dd mcp`): the agent tooling surface for the whole system; its tool inventory table is generated from the registry by `tools/mcp_doc.py`. | settled — built |
| `nodes-and-ops.md` | Nodes and pipeline ops: the two different things called "node", and how each is declared and checked. | settled — built |
| `scenarios.md` | Scenario routing: from a plain-words ask to the combination of subject types, bricks, workflows, nodes and style packs that reaches it. | settled — built |
| `signal-chain.md` | The signal chain: a subject's stages and steps from source material to finished art; replaces the first draft's "finish action". | settled — decided and shipped 2026-12-06 |
| `story-scenes.md` | Custom-art story scenes: authored panels drawn for the moment, in a treatment deliberately different from the game's regular art. | settled — built; three questions remain open in the doc for Vira, and the end-to-end confirmation is game-side |
| `style-packs.md` | Art style packs: contributable presets a game's style lock builds on, with their default chains and LoRA connections. | settled — built; its one in-text PENDING tag (question 34) was decided 2026-12-08 |
