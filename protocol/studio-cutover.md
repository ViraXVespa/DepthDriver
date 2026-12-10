# Studio cutover: hard delete, one cutover

Status: settled — decided by Vira, 2026-12-08 18:35 CST. This
protocol amends the build order in `design/studio-rebuild.md` §12;
where the two disagree, this protocol governs the build.

> **Superseded (2026-12-09):** the status above is history. This
> protocol governed the 2026-12-08 studio cutover, which ran as
> prescribed and is complete (PR #538; see Outcome below) — it does
> not govern the studio work now in flight, and no new surface is
> planned against the branch plan below. What governs now is the
> SPA rebuild (issue #714): the new front end in
> `depthdriver/studio/app/` lands **one surface at a time on
> main**, each surface deployed before the next one's shape is
> fixed, over the FastAPI serving shell — the serving migration
> (issue #712) completed on main, its last slice (#756) retiring
> the stdlib shell. There is no `studio-cutover` branch, no single
> cutover PR, and no held deploys in the current plan. The standing
> rules this protocol taught — an instruction's purpose is part of
> the instruction, the studio's own payloads and stores are part of
> a rebuild of the studio, the generation backend and the game-data
> store seam survive — remain in force, as the Outcome section
> records. Everything below this note is the dated record, kept as
> written.

## The decision

The studio rebuild lands as a **hard delete + one cutover**, not a
slice-by-slice takeover. The slice takeover was the agent's execution
structure, never ratified by Vira, and it defeated the burn-down's
purpose: the order (2026-12-08 04:05) was to burn the old UI down
**so the new UI would not be influenced by the old systems remaining
in place** — and new surfaces built inside the old UI's frame bent
around old payload and store shapes instead (the new Smoke page's
population limited by the old `/smoke` payload dropping the op
cases, #490; the one-tap wordless flag bent to the old notes store,
#491; the chrome's bare-dot ticker). Those are the results the
instruction existed to prevent.

The rule this teaches, in force beyond this rebuild: an instruction's
**purpose** is part of the instruction. A plan that reaches a
similar-looking end state while preserving what Vira wanted gone is
disobeying the instruction, not implementing it.

## How the cutover runs

- A branch **`studio-cutover`** stands off main. It already carries
  the new surfaces that landed before this decision (slices 1, 2, 4:
  tokens + chrome, Home + subject page, Smoke).
- **All remaining new surfaces land on `studio-cutover`** via PRs
  based on it: slices 3, 5, 6, 7 (issues #434–#438) and the activity
  visibility work (#507). No studio PR merges to main, and no
  `deploy-studio` job runs for a branch landing.
- **Slice 8 (#439) becomes the cutover acceptance pass**: §8 verified
  at all three breakpoints on every destination, the demo walked
  end-to-end, against the complete new studio on the branch.
- **One cutover PR** (`studio-cutover` → main) deletes every
  remaining piece of the old UI wholesale, regenerates the demo
  snapshot, and lands the complete new studio as a single event.
  **One `deploy-studio` job follows the merge** (see
  `laptop-queue.md`). The live studio runs the current hybrid until
  that moment; the cutover itself is atomic.

## What is part of the rebuild, and what survives

- The studio's **own payloads and stores are part of the studio being
  rebuilt**. Where one constrains the new design, it is **fixed** as
  part of the rebuild — its own issue, landed on `studio-cutover` —
  never accommodated with a bent design. A disclosed compromise that
  bends the new UI to an old studio shape is a defect, not a
  disclosure.
- What survives untouched is the **generation backend** and the
  **game-data store seam**. Those contracts are not the studio's to
  change.
- When it is unclear whether a constraint is "the backend that
  survives" or "an old system being burned", that line is Vira's to
  draw, not the builder's to assume.

This amends the design doc's framing where they differ: §12's
slice-by-slice landing order is replaced by the branch + cutover
above, and the design's "the backend and its API contracts stay" is
read with the payload/store rule above — the studio's own API surface
is part of the interface layer being rebuilt.

## Outcome

The cutover ran as prescribed: PR #538 merged to main on 2026-12-08,
deleting the old UI wholesale and landing the complete new studio as
a single event, and one `deploy-studio` job followed the merge. The
operation this protocol governed is complete; the standing rules it
taught — an instruction's purpose is part of the instruction, the
studio's own payloads and stores are part of a rebuild of the
studio, the generation backend and the game-data store seam survive
— remain in force beyond the rebuild.

## Decided

- 2026-12-08 04:05 (Vira): the burn-down order — the old UI is
  burned down so the new UI is not influenced by the old systems
  remaining in place.
- 2026-12-08 18:35 (Vira): the slice-by-slice takeover is replaced
  by a hard delete + one cutover on the `studio-cutover` branch; one
  cutover PR deletes the old UI wholesale and one deploy follows.
  Where this protocol and `design/studio-rebuild.md` §12 disagree,
  this protocol governs the build.
