# DepthDriver extension points, game data and benchmarks: design draft (Part B)

Status: **SETTLED — this draft's work is done, and nothing in it is pending.**
The seven parts below are designed, decided and built; the roadmap is
complete (docs/ROADMAP.md), and the last item this draft left open was
decided on 2026-12-08 (design-questions.md: "Still open (PENDING)" —
none). This page is the index it became in the 2026-12-06 split; the
current truth for anything it describes is docs/decisions.md,
docs/STORAGE.md and docs/ROADMAP.md.

> **History (the status as first written, 2026-12-05):** "DRAFT. Design
> only: nothing here is built. Items still waiting on Vira are marked
> PENDING; nothing marked PENDING is decided." That framing governed
> the draft while the questions were open; it is kept here as the
> record, fenced so a skim cannot read it as the current state
> (issue #981). The ground rules below likewise describe the early
> store (one JSON record per subject, links mirrored on both
> records); links are now stored once, and records live behind the
> store seam (files or SQLite).

Scope: seven parts, each its own doc.

1. [Bricks](bricks.md): reusable step pieces a subject type includes.
2. [Nodes and pipeline ops](nodes-and-ops.md): ComfyUI custom nodes DepthDriver needs, and DepthDriver pipeline step plug-ins.
3. [The game data store](game-data.md): one source of truth, with subjects as outlines that link to each other — and the [MCP server](mcp-server.md) specification.
4. [The benchmark system](benchmarks.md): test and score model setups on the same work.
5. [Scenario routing](scenarios.md): routing a request to a combination of contributed features.
6. [Art style packs](style-packs.md): where generic code still assumes pixel art.
7. [The signal chain](signal-chain.md): how a subject's steps are ordered into stages.

Every open choice is in the numbered list in [design-questions.md](design-questions.md).

Also: [External inspirations](inspirations.md) — what DepthDriver learned from SpriteKiln (2026-12-06), and the standing license rule (ideas only, never copy).

Ground rules this design keeps:

- **Workflow-first.** Anything that makes pixels, meshes, audio or video is a saved ComfyUI workflow (UI format,
  `DD:*` titled inputs). Python plug-ins only do non-generative work: downscale, palette, packing, restack paste,
  TileSet writing, export adapters, OpenCV checks, Blender driving.
- **Generic DepthDriver, game data in the game.** Nothing game-specific ships in DepthDriver.
- **Non-technical users first.** Anything a plug-in or brick adds must render in plain words in the studio.
- **16 GB is the official baseline.** Other sizes are community recommendations.
- Existing pieces this builds on: type files (`dd.type/1`: steps with fields, actions, needs, group), the action
  catalog (`depthdriver/catalog/actions.yaml`), the workflow catalog (`workflows/catalog.yaml`), the subject store
  (one JSON record per subject under `depthdriver/subjects/<type>/<id>/`, symmetric `links: [{rel, id}]`),
  marks (`status.json`: workflows, actions `type/step/action`, steps), the Build list, and hardware profiles.

Part B was split into the focused docs above on 2026-12-06; this page is now only an index. Content moved verbatim except cross-references, which now name the doc they point to.
