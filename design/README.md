# Design index

Status: index

This is the design home for DepthDriver itself: the settled designs for
the tool — what it is, how its parts are shaped, and why. A design that
governs build work is written here (and its open questions answered by
Vira) before or alongside the build, and this index is the map of those
documents. It is not the queue: what is planned, in flight and done
lives in the roadmap (`design/roadmap.yaml`, rendered to `ROADMAP.md`)
and the repo's issue record — this index names only documents that
exist.

## Status key

Two axes, kept separate — a doc's *kind* (what it is) and its
*lifecycle* (where it stands). Neither is free text: both vocabularies
are closed, so a new word is a deliberate amendment to this key, never
a drift. The kind vocabulary is declared here; the lifecycle words are
declared here and in `protocol/README.md` and nowhere else.

Kinds (the `Status:` header in a design doc): `current plan`
(a design the project is building to), `index` (a front door
like this one), `record` (a measured or decided record of
what stands).

Lifecycle (the Status column in this index's tables):
`settled` (decided and in force), `in build` (decided, being
built), `open` (questions still Vira's to answer). The Status
column carries the lifecycle word alone; where a doc stands in
more detail is said in its Covers text, not hung off the word.

## House rules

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
| `studio-rebuild.md` | The studio interface layer, designed as if the old UI does not exist: §§2–6 the system (palette, colour semantics, state vocabulary, navigation, components), §7 every screen, §8 the responsive system, §9 the failings register, §10 the extension rules, §13 the verification standard. | in build |
| design/region-patches.md | region patches: an agent-route edit that declares its region first — the patch format, its precondition, atomic apply and counted audit | in build |
| design/museum.md | The museum: the navigable, interactive showcase of exhibits — one per subject type and creation method, built from the macOS courses' actual assets and implementations as they progress, staged limited-first with the gpu-host power-up — its exhibit unit, scope boundary, measure-before-cutting rule, phasing, and the Studio-reuse leg (each exhibit one artifact in two homes). | in build |

## The tool's designs (promoted from `docs/design/`, 2026-12-09)

| Doc | Covers | Status |
|---|---|---|
| `benchmarks.md` | The benchmark system: testing and scoring model setups on the same work, batches run from the studio, results feeding hardware profiles and Working / Broken marks. | settled |
| `brand.md` | Brand assets coverage: a project's brand declaration (wordmark, carried faces, lockup rules, design tokens), the lockups derived from it, and the prove check a surface claiming the brand answers to. | settled |
| `bricks.md` | Bricks: the reusable step pieces combined and rearranged to add or remove steps in a subject's final workflow. | settled |
| `checklist-coverage.md` | Picture-checklist coverage for articulation and identity: the two checks, the reference pictures the review must be shown, and why the checks stay off the one-image review until that build. | in build |
| `code-map-rows.md` | The code map's authored rows: one row per system, naming its live files, checked against the tree by the GameRight tooling (`gameright doc code-map check`); the map itself renders at the publish. | settled |
| `contributor-protocol.md` | Ruled 2026-12-13 and in force. How any agent contributes: the identity registry, the claim format and mechanical claimable scope, who moves labels on external work, the filing standard and its post-filing sorting, build and verification standards, merge gating for external PRs (externals never merge; the house merges their PRs), and the window rule. The routing half is GameRight's. | settled |
| `credited-approaches.md` | Credited-repo approaches (issue #1807): the two-route pattern every approach is written in (agent tools and local AI over the same step sequence), the repos and their licences with what was taken up and where it lives, the local review system's judgment map, the gap list, and the Author's six settled answers. | settled |
| `cutout-rig.md` | 2D cutout rigs: turning one finished character picture into named full-canvas layers plus the parts data an engine needs to pose them. Built in the M7 pass. | settled |
| `de-gaming-inventory.md` | The de-gaming audit's record (issue #1784): every place 'game' is the default framing, inventoried by surface and classified (rewrite / stays / identifier / history) at main `05497790f`, with the proposed split of the #1785 rework into reviewable pieces. | settled |
| `derivations.md` | Per-model derivations of the direction vocabulary: one authored direction, rendered per model — derivations as data files per model (phrasings over the vocabulary's terms, strength defaults, negative additions, a time scale, known failure modes), applied by the film compile and named in the run record, with tuning findings landing as derivations. | in build |
| `detail-tooling.md` | Programmatic detail tooling: the action notation (the structured form a panel's action is written in — parse, render, check, transform, words) and the post-processing operators over finished clips (freeze, shake, flash), invoked by name through the ops registry. | settled |
| `dialogue-choices.md` | Authored dialogue decisions: the points where a conversation offers options, and the identity a picked option carries so conditions can test it. | in build |
| `feeder-routes.md` | Feeder routes: the route-form question (issue #2473) — what a staged entry's route denomination is — with its collected substance (the specimen's encoded facts, the registry-shape questions, the resolution-mechanics fork), standing as the input record for the route-form decision (plan step 49) and the home of that decision's record when it lands. | open |
| `game-data.md` | The game data store: a game's things, descriptions, lore, dialogue, tags, typed relationships and assets in one place. | settled |
| `generation-backends.md` | Generation backends: the route-neutral step contract (issue #1808) — a registered execution backend behind the run path, capability declared at project setup, execution as a job of record, and register-back with the step record, so ComfyUI and an agent's own tools serve the same steps. | in build |
| `guide-redraw.md` | Guide-render → redraw → verify-against-guide: making views and frames that agree with each other. | settled |
| `interaction-history.md` | Interaction history and progression conditions: what interactions subjects can have had, the game's global flags, and compound conditions over both. | settled |
| `issue-organization.md` | Issue organization: the two layers (the roadmap.yaml spine that derives, the lane/state/desk labels that filter), the six birth fields and citation rule, the claim convention, and the triage rule that the board itself is the triage. | in build |
| `mcp-server.md` | The MCP server (`dd mcp`): the agent tooling surface for the whole system; its tool inventory table is generated from the registry by `tools/mcp_doc.py`. | settled |
| `nodes-and-ops.md` | Nodes and pipeline ops: the two different things called "node", and how each is declared and checked. | settled |
| `output-targets.md` | The output-target seam: what a delivery target declares, who one send calls, and what the build must prove. The bundle's contents, its name, and the home of generation sizes stay open. | open |
| `project-uses.md` | Project uses: the `[uses]` declaration a project makes, the one resolver every reader asks, the mapping file that gates kinds and actions, the agent clamp, presets and the init tree. | settled |
| `scenarios.md` | Scenario routing: from a plain-words ask to the combination of subject types, bricks, workflows, nodes and style packs that reaches it. | settled |
| `session-form.md` | The session form (plan step 56, issue #2596): how a work session in this tree carries its own state — the maintained index with its delta log, the card as the index's session surface, the packet built from the index — adopted from GameRight's carried worker protocol, with its boundary against the survey handoff stated. | settled |
| `signal-chain.md` | The signal chain: a subject's stages and steps from source material to finished art; replaces the first draft's "finish action". Decided and shipped 2026-12-06. | settled |
| `story-scenes.md` | Custom-art story scenes: authored panels drawn for the moment, in a treatment deliberately different from the game's regular art. Three questions remain open in the doc for Vira, and the end-to-end confirmation is game-side. | open |
| `studio-capability-layer.md` | The Studio's capability layer (issue #2875): how the Studio knows which consumer is calling, the declaration's two halves, the per-consumer restriction matrix over the Studio's operations, the local AI's tunability exposed as parameters on the same routes, and the contribution side — prompt pre-tuning for the local AI: the tuned prompts' home in the Studio, who writes them, who reads them, and how their standing is proved. It also names the museum exhibits (`museum.md`) as the standing source for the Studio's preview and display terrain, in the settlement's one-way form. | in build |
| `subject-operations.md` | Subject operations and the agent surface: the shared layer under the core that owns the session and the operations, one writer per operation under one rule set, the agent package, and the layer map. The layer's package name and the migration timing stay open. | open |
| `suite-map.md` | The suite-to-address record: every suite naming the code-map row it proves (issue #2367), standing beside the code-map under its #590 exclusion of tests from it. | settled |
| `style-packs.md` | Art style packs: contributable presets a game's style lock builds on, with their default chains and LoRA connections. Its one in-text PENDING tag (question 34) was decided 2026-12-08. | settled |
