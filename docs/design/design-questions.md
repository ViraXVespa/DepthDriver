# Design questions for Vira

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

Numbering below is the original 1 to 40 (Vira's markdown editor restarted the numbers at each section; they map
to these in order). Each question lists its options and recommendation, then a **Status** line.

## Decisions (2026-12-05)

Vira answered by annotating the list. Any question she did not annotate takes the recommendation (marked
"Decided: rec"). Summary:

- **Data authority (13):** DepthDriver data is authoritative; per-domain migration. Stats and drop tables must be
  tunable with a few CLI calls.
- **Agent interface (17):** a thin MCP server starts early over the same JSON API as `dd data` and `dd img`.
- **Lore (18):** a `lore` subject type; users can also upload markdown files in the studio and organize them with
  associations. **Subjects (26):** lore and descriptions are also a tag pool prompts can reference.
- **Drops (19):** per-enemy chances; the migration seeds identical per-enemy entries from today's single table.
- **Benchmarks (20):** human ratings decide; plus a "the checker missed this" flag that feeds checklist
  improvement.
- **Routing (28, 31):** community-standard "untested together" labels, but free assembly is never blocked;
  anecdotal notes allowed and labeled.
- **Name (1):** the reusable pieces are called **Bricks**.
- **Pixel and finish (32): redesigned** as the signal-chain model (signal-chain.md): stages, steps that can sit at many
  positions, style packs supplying default chains, bricks as removable pieces. Replaces the `finish` action.
- **Signal chain (S1–S10):** stages fixed for every type; hybrid — sequence, compilable to one workflow; marks
  both; cable mismatches block; subject edits committed with its record; approval per step only when marked;
  Extras a side chain, mixed back; each instance its own settings with link/sync; preview after any step
  (optional, like a debug run).
- **Retiring the old pipeline (7):** done — the old Comfy character tool was deleted 2026-12-05 and new art goes
  through DepthDriver; the remaining old tools in the reference game are a separate cleanup there, for later.
- **Tag picking (42):** suggested by a local model by default, for a person to accept; hand-written tags stay as
  an alternate route/option.
- **SpriteKiln (2026-12-06):** ideas, approaches and model choices may be taken from SpriteKiln; its code,
  workflow JSON and node implementations may not be copied into DepthDriver — SpriteKiln is GPLv3, DepthDriver
  is Apache-2.0. See inspirations.md.
- **Security contact (40):** viraxvespa@gmail.com. Private vulnerability reporting was chosen too; it was **not
  yet switched on** when this was written (the API call needs more permission than the available token has, so
  the repository owner turns it on in Settings, Code security). `SECURITY.md` offers the email now.
  (Private vulnerability reporting was switched on 2026-12-07, verified against the repository settings.)
- **Everything else (2 to 6, 8 to 12, 14 to 16, 21 to 25, 27, 29, 30, 33, 35 to 39):** recommendation taken.

**Still open (PENDING), for Vira:**

- None — Q34, the last open one, was decided on 2026-12-08 (see question 34).

## The questions

**Bricks**

1. **What to call them.** (a) The old working name in docs and code, "blocks" on screen. (b) "Routers" everywhere.
   (c) "Blocks" everywhere. **Rec: (a)**: "router" means something else to most developers; the studio already
   speaks plain words. *(Vira's answer: **Bricks**.)*
    - *Status:* **Decided (Vira): "Bricks".** Building blocks that are combined and rearranged to add and remove steps in a subject's final ComfyUI workflow. Prose uses "brick"; code keys were renamed to `bricks` in the bricks-rename change.
2. **Step ids inside a brick.** (a) Prefixed with the `as` name (`doll.offsets`). (b) Unprefixed, collisions are
   a `dd check` error. **Rec: (a)**: two bricks of one kind on a type stay possible and marks never collide.
    - *Status:* **Decided: rec (a)** (no objection).
3. **How much a type may override.** (a) Relabel, help, add fields, tighten required only. (b) Anything, merged.
   (c) Nothing; fork to change. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
4. **Version pinning.** (a) Major pin (`paperdoll@1`), newest minor used. (b) Exact pin. (c) No versions.
   **Rec: (a)**, with the per-subject `bricks` record so upgrades flag subjects.
    - *Status:* **Decided: rec (a).**
5. **Where community bricks live.** (a) In-repo `bricks/` plus game-repo `depthdriver/bricks/` now,
   packages later. (b) Packages from day one. (c) In-repo only. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
6. **Paper-doll scope.** (a) One `paperdoll` brick with optional `traits` and `defaults` steps. (b) Split into
   `paperdoll` (pieces, restack, offsets) and `customization` (traits, presets). **Rec: (b)**: the reference game's character
   uses both, an equipment-only game would use only the first.
    - *Status:* **Decided: rec (b)**, split into two bricks (no objection).
7. **When to migrate the reference game's character type to bricks.** (a) With the milestone that wires the brick's actions
   (M7 for overlay and restack). (b) Now, as YAML only. **Rec: (a)**: no behavior to test before then.
    - *Status:* **Done (Vira, 2026-12-06).** The port is done: the old Comfy character tool and its page were deleted from the reference game 2026-12-05, new art goes through DepthDriver, and no ComfyUI call remains in the game code. The old tools still in use for shipped art are a separate cleanup in the reference game, to do after DepthDriver is fully up and running.

**Nodes and ops**

8. **Installing ComfyUI node packs.** (a) `dd nodes install` clones pinned revs after a confirmation.
   (b) Report only; users install through ComfyUI Manager. (c) Both, report by default. **Rec: (c)**.
    - *Status:* **Decided: rec (c).**
9. **DepthDriver's own ComfyUI nodes.** (a) None unless a workflow truly needs glue. (b) Ship a small pack
   (`DD:save` sidecar writer). **Rec: (a)** for now.
    - *Status:* **Decided: rec (a).**
10. **Third-party ops.** (a) Entry points, off by default, enabled per op in the host file. (b) Folder drop-in in
    the game repo only. (c) Both. **Rec: (c)**: game-repo ops are trusted with the game; outside packages need a
    machine-level yes.
    - *Status:* **Decided: rec (c).**
11. **Op sandboxing.** (a) In-process with a narrow context, documented as trusted code. (b) Subprocess with
    scratch-only access from the start. **Rec: (a)** now, (b) as an opt-in later.
    - *Status:* **Decided: rec (a)**, (b) later as opt-in.
12. **Marks for ops.** (a) Ops are marked through the actions that use them (no new scope). (b) A new `ops`
    scope in `status.json`. **Rec: (a)**: keeps the Build list readable for non-technical users.
    - *Status:* **Decided: rec (a)**; but see signal-chain.md §7.4 for marks on steps at several positions (S3).

**Game data store**

13. **The key question: authoritative or mirror.** (a) DD data is authoritative; the game's data files and `.po`
    source entries are generated and CI-checked for staleness. (b) The game's files stay authoritative; DD
    imports and syncs. (c) Authoritative per domain: start with lore, dialog and names (A), leave stats and drop
    tables in the game (B) until each is migrated. **Rec: (c)**, moving each domain to (a) when it is migrated,
    so the reference game never has two writable sources for the same field.
    - *Status:* **Decided (Vira): DepthDriver data is authoritative.** Per-domain migration (rec c) approved as the implementation path. Anything an agent may need to tune (stats, drop tables) must take only a few CLI calls (game-data.md §3.5, §3.7).
14. **Typed links.** (a) A per-game `relations.yaml` with inverses, links stored once on the `from` side.
    (b) Keep symmetric `{rel, id}` mirrored on both records. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
15. **Record file format.** (a) One YAML file per subject (facets and step state). (b) Keep JSON for step state,
    add YAML sidecars for facets. (c) Keep JSON for everything. **Rec: (a)**, with a one-time `dd migrate`.
    It diffs and merges best for long text.
    - *Status:* **Decided: rec (a).** A database as the store was considered 2026-12-06 and not chosen; see game-data.md §3.4 for the derived-index-later note. (Superseded in part 2026-12-07: the backend is a per-game choice — files or SQLite, SQLite the default for new stores; see docs/decisions.md and docs/STORAGE.md.)
16. **Localization.** (a) Source text in the record, translations in `.po` files DD reads and writes, the game's
    existing keys kept. (b) All languages in the record. (c) Leave localization to the game. **Rec: (a)**: it
    matches the reference game's `en.po` and the "never rename a shipped key" rule.
    - *Status:* **Decided: rec (a).**
17. **Agent interface.** (a) `dd data` CLI plus JSON API now, an MCP server later. (b) MCP from the start.
    **Rec: (a)**.
    - *Status:* **Decided.** Vira asked for an MCP server, whichever way is more efficient long term; the choice made on her behalf is to start a **thin MCP server early over the same JSON API as `dd data` and `dd img`**, so agents use it in Build sessions and its mistakes inform the design (game-data.md §3.5). Roadmap item `mcp-server`.
18. **Where lore that is not about one thing lives** (world history, factions). (a) A `lore` subject type in the
    game. (b) Free markdown pages in `depthdriver/lore/`. **Rec: (a)**: it gets links, the studio and export for
    free.
    - *Status:* **Decided: (a)** a `lore` subject type, plus **studio upload of markdown files** that users organize with associations as they please (game-data.md §3.3a). Roadmap item `studio-lore-upload`.
19. **Per-enemy drops for the reference game.** Today drop chances are global (`vars_combat.gd`). Moving them to `drops` links
    per enemy changes game design. (a) Keep global, links only say what can drop. (b) Per-enemy chances.
    **Rec: ask in reference game's design flow**; DepthDriver supports both.
    - *Status:* **Decided: (b) per-enemy chances.** All of the reference game's enemies currently pull once from the single loot table, so the migration seeds identical per-enemy entries (game-data.md §3.7).

**Benchmarks**

20. **Accuracy scoring.** (a) Qwen3-VL checklist only. (b) Human ratings only. (c) Both, reported side by side,
    with human ratings deciding Working / Broken suggestions. **Rec: (c)**.
    - *Status:* **Decided: rec (c)**, plus a way to flag when the checklist misses problems that make a person fail a result (checker-miss feedback, benchmarks.md §4.5a). Roadmap item `checker-miss-flags`.
21. **Where results live.** (a) Pictures local, summaries committed. (b) Everything committed (LFS). (c) Nothing
    committed. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
22. **Who runs suites.** (a) Generic suites in DepthDriver plus game suites in the game repo. (b) Game suites
    only. **Rec: (a)**: generic suites make community results comparable across cards.
    - *Status:* **Decided: rec (a).**
23. **Do benchmark results set marks automatically?** (a) Never; the studio suggests and a person confirms.
    (b) Above a threshold, automatically. **Rec: (a)**.
    - *Status:* **Decided: rec (a)**: a person always confirms.
24. **Iterations to approval** needs studio usage logging per setup (runs before an approval). (a) Log it in the
    game's committed `status.json` counters. (b) Local only. **Rec: (b)** first; it is noisy and personal.
    - *Status:* **Decided: rec (b)**, local only first.
25. **Milestone.** (a) Benchmarks after M4 (they need the Qwen3-VL review workflow). (b) A minimal timing-and-VRAM
    benchmark at M3, scoring at M4. **Rec: (b)**.
    - *Status:* **Decided: rec (b)**.

**Subjects as outlines (game data)**

26. **Where features live on a subject.** (a) Facets (lore, dialog, tags, stats) are sections next to art steps,
    ungated by default. (b) Everything is a gated step. **Rec: (a)**: writers should not wait on art.
    - *Status:* **Decided: rec (a)**, plus: lore and descriptions also act as a **pool of tags** that prompts can reference (game-data.md §3.3a).
27. **Required associations.** (a) A type may declare required links ("an equipment piece needs `worn_by`"),
    checked by `dd check` and gated like fields. (b) Links are always optional. **Rec: (a)**, opt-in per type.
    - *Status:* **Decided: rec (a)**, opt-in per type.

**Scenario routing**

28. **What a route is built from.** (a) Only contributed scenarios; otherwise "Start from a type". (b) Scenarios
    first, plus routes assembled from parts, labeled "untested together". (c) Free assembly. **Rec: (b)**.
    - *Status:* **Decided: (b)** for community standards, **but free assembly is never blocked** if the user wants it (scenarios.md §5.3).
29. **Matching a request.** (a) Keywords and synonyms on `label` and `asks`. (b) A local model ranks. (c) (a) by
    default, (b) optional when a model is available. **Rec: (c)**; never a cloud call.
    - *Status:* **Decided: rec (c)**, never a cloud call.
30. **What "Use this" may change.** (a) Adds types, includes and recipes to the game repo and creates the subject
    outlines, as a reviewable change with a preview of every file. (b) Creates subjects only. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
31. **Scenario evidence.** (a) `fits` and quality only from benchmarks and opt-in mark summaries. (b) Authors may
    state them. **Rec: (a)**.
    - *Status:* **Decided: (a)** for measured evidence, **plus anecdotal notes** that authors may add, always labeled anecdotal (scenarios.md §5.5).

**Art style packs**

32. **The `pixel` action.** (a) Rename to a generic `finish` action driven by the style pack, keep `pixel` as an
    alias until M9, migrate mark keys. (b) Keep `pixel` and add `finish`. (c) Keep `pixel` only. **Rec: (a)**.
    - *Status:* **REDESIGNED (Vira).** Not a `finish` action: Finish is a **stage** of a subject's signal chain, and pixelate is a **step** that can be placed at many points, like a compression pedal. See signal-chain.md, which also lists the new open questions (S1 to S9). Roadmap item `signal-chain`.
33. **Preview rendering.** (a) Follow the pack's `preview` (crisp or smooth), smooth when no pack. (b) Crisp
    everywhere. **Rec: (a)**. Small change, held back because it changes how the reference game's studio looks
    unless its config says `preview = crisp`.
    - *Status:* **Decided: rec (a)** (no objection). Takes effect with the style-pack work.
34. **Default sizes without a pack.** (a) Keep 128/256. (b) Neutral larger defaults (for example 512/1024); the
    pixel-art pack sets 128/256. **Rec: (b)** together with 32; the reference game sets its sizes explicitly.
    - *Status:* **Decided: (a) — keep 128/256** (2026-12-08, by Muse under Vira's delegation, on sizes-suite <!-- release-check: allow (decision-record attribution: the log must say who decided) -->
      evidence rather than the recommendation). Batch `sizes-20261208-011830` (reference PC, both pairs ×
      figure/item/tile × seeds 101/202/303, 18 runs, no failures at either pair): the tile seam was
      effectively tied (worst 1.38 at 128/256 vs 1.33 at 512/1024); at draw size 128/256 kept more contrast
      and detail on every ask (figure 96.0/2.9 vs 82.6/0.7; item 89.4/3.9 vs 82.1/0.7; tile 10.6/11.0 vs
      5.2/4.7); 512/1024 cost about 4× the time (slowest-ask median 40.6 s vs 10.2 s). The reading is
      model-dependent — the starter model's softness at 1024 drives the detail gap — and the game's
      content-checklist phase is the real-world check that could reopen it; re-running the suite under
      another default model is cheap. See docs/SIZES.md.
35. **Where style packs live.** (a) The same three tiers as bricks (DepthDriver `styles/`, game repo, packages
    later). (b) Game repo only. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
36. **References in packs.** (a) Only pictures the contributor made or CC0, under a size cap. (b) Text only.
    **Rec: (a)**.
    - *Status:* **Decided: rec (a).**

**From Part A (hardware profiles, already built; decisions to confirm)**

37. **Starter template `[models]`.** `dd init` writes all-16 GB picks into a new game's `[models]`, so a game made
    on an 8 GB machine overrides its own profile. (a) Keep (games are reproducible across machines). (b) Write
    `[models]` commented out so the profile decides. **Rec: (b)** for new games only; the reference game keeps its picks.
    - *Status:* **Decided: rec (b)** for new games only (no objection). Built 2026-12-06: the starter template writes `[models]` commented out.
38. **Game `[gpu] profile`.** The game config has a `[gpu] profile` hint (the reference game: `16gb`). Built: the host file
    picks; `dd doctor` notes when the game's hint differs. (a) Keep as a note. (b) Remove the game key.
    **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
39. **A game pick that is too big for this machine.** Built: the game pick wins and is labeled "Too big for this
    PC". (a) Keep. (b) Fall back to the profile pick with a notice. **Rec: (a)** until the M3 model picker can
    offer the swap.
    - *Status:* **Decided: rec (a).**
40. **Code of conduct contact.** CODE_OF_CONDUCT.md and SECURITY.md say to open a "contact request" issue with no
    details. (a) Keep. (b) Add a contact email. (c) Turn on GitHub private vulnerability reporting (off now) for
    security reports. **Rec: (b) and (c)**.
    - *Status:* **Decided (Vira): (b) and (c).** The contact email is viraxvespa@gmail.com. Private vulnerability reporting: see the status note under Decisions.

**New questions from this revision**

41. **The signal-chain questions S1 to S9** (stage list, one graph or many, marks, cable mismatches, where edits
    are stored, approval, the Extras stage, shared settings, preview at any step). They are listed in
    signal-chain.md §7.7. **Decided (2026-12-06):** S1–S10 are all decided; see signal-chain.md §7.7.
42. **How are tags picked from lore and descriptions?** (a) Written by hand as a tag list on each record. (b) A
    local model suggests phrases for a person to accept. (c) Both. No recommendation yet; it affects how much work
    writing lore is. **Decided:** a local model suggests phrases for a person to accept, with hand-written
    tags as the alternate (spec item `tag-picking`, done).
