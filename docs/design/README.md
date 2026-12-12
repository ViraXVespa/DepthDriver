# docs/design/ — the signpost folder

Thirteen of the sixteen files in this folder are one-paragraph
pointers, and that is their intended end state (issue #980), not
thinness waiting to be filled.

The designs themselves were promoted to the repo-root `design/`
folder on 2026-12-09 (issue #589), where the canonical copy of each
lives and is edited. The pointers stay because code comments, other
docs, and older records cite the `docs/design/…` paths: a pointer
keeps every one of those citations resolving to the canonical text.
The alternative — a second, filled copy here — is exactly how a
design doc goes stale while looking current.

The rule that keeps it true:

- Edit a design in `design/`, never in its pointer here.
- Never grow a pointer into a copy. If a design moves again, move
  the pointer's target with it.
- Add a pointer only when a cited path moves; a design that was
  never cited from here needs none.

## The pointers

| Here | Canonical |
|---|---|
| benchmarks.md | design/benchmarks.md |
| bricks.md | design/bricks.md |
| cutout-rig.md | design/cutout-rig.md |
| dialogue-choices.md | design/dialogue-choices.md |
| game-data.md | design/game-data.md |
| guide-redraw.md | design/guide-redraw.md |
| interaction-history.md | design/interaction-history.md |
| mcp-server.md | design/mcp-server.md |
| nodes-and-ops.md | design/nodes-and-ops.md |
| scenarios.md | design/scenarios.md |
| signal-chain.md | design/signal-chain.md |
| story-scenes.md | design/story-scenes.md |
| style-packs.md | design/style-packs.md |

All thirteen targets verified present on 2026-12-12.

## The three documents that live here

- `part-b.md` — the index of the design docs and the design items
  still pending; it is a working document of this folder, not a
  promoted design.
- `design-questions.md` — the open design questions.
- `inspirations.md` — reference material the designs draw on.

These were not part of the #589 promotion and are edited here.
