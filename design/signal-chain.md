# The signal chain

Status: current plan

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

> **Decided and shipped (2026-12-06):** the proposal framing below is history. S1–S10 are decided
> (§7.7) and the chain is built (§7.8); the mark-key migration §7.3 leaves open is decided in S3.
> The current truth is §7.7 and §7.8, with docs/decisions.md.

This part replaces the first draft's "finish action" (questions 32 and 33 in the first draft). It is Vira's model,
from her answer on 2026-12-05, written out so she can check it. **Everything here is a proposal for her review;
the open questions are listed in 7.7.**

## 7.1 Vira's model, in her words and ours

> Each subject is basically a signal chain from input to output for an instrument. That signal chain has
> different steps and orders. Instrument, pre-amp, fx loop, power amp, post process. The pixel action is kind of
> like a compression pedal. You can put it in a bunch of places in the signal chain and get different results.

What that says about how DepthDriver works today: a type is a flat, ordered list of **steps**, and each step has
**actions** ("Make a picture", "Turn into pixel art"). The first draft kept that shape and only renamed `pixel`.
That misses two real things. First, *where* in the sequence a thing happens changes the result (pixelate before a
repaint, or after it, or both). Second, "finish" is not something you do, it is a *region* of the sequence where
several things happen.

| Guitar rig | Stage (working name, plain words) | What lives there |
|---|---|---|
| Instrument | **Idea** | The text and pictures going in: summary, lore tags, reference pictures, rough sketch |
| Pre-amp | **Shape** | First pictures, edits, the 3D model: the character of the result |
| FX loop | **Extras** | Side processing that is mixed back in: variants, pieces on layers, an outline pass on one part |
| Power amp | **Make** | The full-size final result: final pictures, clips, sheets at working size |
| Post | **Finish** | Downscale, pixelate, palette, trim, pack, the game's export size |

The stage list is fixed for every type (7.7, S1, decided): the five stages in the table.

## 7.2 The model

- **A chain is an ordered list of stages.** A stage is a named region with an ordered list of steps in it. A
  subject's type says which stages it has (most use all five; a sound or a tile may skip some).
- **A step is one thing that happens** and is a *step instance*: `{id, kind, params, on: true|false}`.
  - `kind` comes from a catalog. Generative kinds are **saved ComfyUI workflows** ("make a picture", "edit",
    "turn into 3D"), exactly as today (workflow-first rule). Non-generative kinds are **ops**: pixelate,
    downscale, palette-snap, trim, key out a colour, outline, edge filter. These are the same functions as the
    `dd img` image tools, so every image tool is a candidate step kind. Checks and human steps ("write a
    summary", "approve") are kinds too.
  - `params` belong to that instance. Two pixelate steps can use different sizes. Instances may be linked so a
    change to one applies to the others it is linked with (S8, decided).
  - `on: false` is a **bypass**, like switching a pedal off: it stays in the chain and does nothing.
- **The same kind can appear many times and at many positions.** Pixelate at the end of Finish (what `pixel`
  does today), pixelate early in Shape to give an edit step a blocky starting point, both in one chain.
- **Cables.** Each kind declares what it takes and gives (`picture` to `picture`, `mesh` to `picture`,
  `sheet_set`, `table`). Neighbouring steps are checked, so "Pixelate needs a picture, but the step before it
  makes a 3D model" is shown in plain words. Decided (S4): a block — a step that cannot take what the previous one makes is refused.
- **Style packs supply the default chain** (style-packs.md §6.1): the stages and steps a pack starts a subject with. A pixel-art
  pack puts pixelate and palette-snap in Finish; a painted pack leaves Finish nearly empty.
- **Who may change it, in order:** pack default, then the game, then the type, then one subject. A change is
  stored as a small edit list (`insert`, `remove`, `move`, `bypass` on step instance ids) relative to what it
  inherits from, so upgrading a pack's defaults does not erase a subject's own edits. Decided (S5): each layer's
  edits live with its owner, and a subject's own chain edits are committed with its record.
- **Bricks are ready-made pieces of a chain.** A brick is a named, versioned group of steps plus the places they may sit (`stage: finish, after: model`). Including a brick
  *inserts* its steps into the chain; removing it removes them; bricks can be moved and recombined. This is Vira's
  "building blocks that can be combined and re-arranged to add and remove steps". So: **stages** are the fixed
  order skeleton, **steps** are the atoms, **bricks** are the removable bundles of steps. A type is a default list
  of bricks plus its own steps. The paper-doll (bricks.md §1.8) becomes a brick that adds its steps to Extras and Make.
- **Style lock** still applies to every generating step in the chain; a step instance may add to it per step the
  way 1.5 describes, never replace it.

## 7.3 What happens to `pixel` and to the "finish action" proposal

- **There is no `finish` action.** Finish is a **stage**.
- **Pixelate is a step kind** (a non-generative op), configured by a style pack's default chain or by hand.
- **The old `pixel` action id** (in every starter type but lore, and in the reference game's types) stays as a legacy
  alias meaning "the pixelate step at the end of the Finish stage", which is exactly where it effectively sits
  now. Nothing in a game breaks. Aliases are dropped at the switch-over milestone (M9) with a one-time
  `dd migrate`; how mark keys migrate is open (S3).
- **Pack `finish:` lists become `chain:` default chains** (style-packs.md §6.1).
- **Practice mode**'s fake pixel job becomes the fake job for the pixelate step kind.
- **On screen, nothing is harder for a non-technical person.** The default view is today's list of steps, grouped
  under stage headings (the plain stage names above, no guitar words needed). A **"Change the steps"** area
  (advanced, off by default) lets someone add a step from a menu at a valid spot, drag to reorder, or switch a
  step off. A new person never sees a chain editor unless they open it.

## 7.4 Marks and approvals

Today a mark is per action (`type/step/action`) and per workflow id. With steps at several positions, a mark can
mean three different things. Decided (S3): both (C) — kind marks drive the Build list and the "Working" state,
instance marks are optional, shown only on that step, for position-specific results.

| Option | Meaning | Good | Costly |
|---|---|---|---|
| A. Per step **kind** (plus its key params) | "Pixelate works on this machine" | simple Build list, few rows | cannot say "fine at the end, broken before an edit" |
| B. Per step **instance** (stage, position, id) | "This pixelate, at this place, in this type" | accurate | marks multiply; moving a step makes it Untested |
| C. Both | A drives the Build list and the "Working" state; B is optional, shown only on that step, for position-specific results | keeps the list readable and still records position | two kinds of mark to explain |

Marks stay human-confirmed (benchmarks only suggest, question 23). **Approvals** today gate step to step; with many
small steps (a pixelate pass) approving each would be noise. Decided (S6): per step only when marked — a step needs
approval only when it is marked; unmarked steps flow through, so small steps stay quiet.

## 7.5 How it connects to the other parts

- **Benchmarks (benchmarks.md):** a "setup" can include a chain variant, so a suite can test *where* pixelate goes, with
  accuracy scored by the checklist (benchmarks.md §4.3) and misses flagged (benchmarks.md §4.5a).
- **Scenario routing (scenarios.md):** a scenario lists bricks and may carry chain edits; "Built from parts" routes can
  rearrange freely (never blocked).
- **Style packs (style-packs.md):** default chains, plus sizes and preview mode.
- **Game data (game-data.md):** the lore/description tag pool (game-data.md §3.3a) feeds the Idea stage's prompts.
- **Image tools:** the `dd img` commands are the same code as step kinds, so agents and the pipeline use one
  implementation.
- **Existing games:** a type today is a flat step list, so existing types load unchanged. The default stage for
  each existing step comes from the mapping DepthDriver ships: Start is Idea and Send to the game is Finish; a
  step's own `stage:` override wins; otherwise steps before the first maker are Idea, the first maker is Shape,
  makers after it are Make, a finish-only step after the last maker is Finish, and a step that makes nothing rides
  along with the previous step; a type with no makers is all Idea. A maker is a generating step, or a step that
  takes something and makes a picture, a model or a clip and is not a finish step. The reference game can override
  any of them in its own files later. This draft does not touch the reference game.

## 7.6 Two honest limits

- **One ComfyUI graph or many?** Vira describes bricks as adding and removing steps in "the final ComfyUI workflow
  for their subjects". Today each generative step is its own saved workflow and DepthDriver passes files between
  them. Splicing several steps' nodes into one big graph is possible but harder (node pack clashes, VRAM from two
  model families at once, harder to benchmark one step). Generative steps stay saved ComfyUI workflows either
  way. Decided (S2): hybrid — steps stay separate saved workflows run in sequence, and can also compile into one
  ComfyUI workflow per subject, so bricks and full workflows are each viewable and testable separately.
- **Guardrails versus freedom.** Her principle for routing is "never block free assembly". For the chain this means
  warnings, not walls — except cable mismatches, which block (S4, decided): a step that cannot take what the
  previous one makes is refused.

## 7.7 Questions for Vira (signal chain; S1–S10 decided)

| # | Question | Options and note |
|---|---|---|
| S1 | **The stage list.** Are the five stages (Idea, Shape, Extras, Make, Finish) fixed for every type, set per type, or supplied by the style pack? Are those the names and the right split? | **Decided: fixed for every type.** The five stages (Idea, Shape, Extras, Make, Finish) are the same for every type. |
| S2 | **One graph or many.** Do the bricks' generative steps compile into one ComfyUI workflow per subject, or stay separate saved workflows run in sequence with files passed between? | **Decided: hybrid.** Generative steps stay separate saved workflows run in sequence (the default, what exists today), and can also compile into one ComfyUI workflow per subject — so bricks and full workflows are each viewable and testable separately. |
| S3 | **Marks.** Per kind (A), per instance (B), or both (C)? And do the existing `type/step/pixel` marks migrate to "pixelate, end of Finish"? | **Decided: both (C).** Kind marks drive the Build list and the "Working" state; instance marks are optional, shown only on that step, for position-specific results. Existing `type/step/pixel` marks migrate to "pixelate, end of Finish" (where pixel effectively sits today) and count as kind marks too. |
| S4 | **Cable mismatches** (a step that cannot take what the previous one makes): warn, or block? | **Decided: block.** A step that cannot take what the previous one makes is refused — it cannot run. This is the exception to "never block free assembly": free assembly covers combinations that can run, not ones that cannot. |
| S5 | **Where each layer's edits are stored** (pack, game, type, one subject) and whether a subject's own chain edits are committed with its record. | **Decided: committed with the record.** Each layer's edits live with its owner (pack in the pack, game in the game repo, type in the type), and a subject's own chain edits are committed with its record, where they are reviewable in git. |
| S6 | **Approval**: per step, per stage, or per step only when marked? | **Decided: per step only when marked.** A step needs approval only when it is marked; unmarked steps flow through without an approval gate, so small steps stay quiet. |
| S7 | **The Extras (FX loop) stage**: is it a side chain whose result is mixed back (layers, pieces, variants), or just another ordered list? | **Decided: side chain, mixed back.** Extras is a side chain whose result is mixed back in (layers, pieces, variants); chains can branch. |
| S8 | **Same step in several places**: should two instances share one set of settings (change once, applies everywhere) or each have their own? | **Decided: each has its own, with the option to link/sync.** Each instance has its own settings by default; instances may be linked so a change to one applies to the others it is linked with. |
| S9 | **Preview at any point.** Should the studio let you look at the picture as it is after any step (like a tuner), including steps that were switched off? | **Decided: yes, optional.** The studio can show the picture as it is after any step, including steps that were switched off — switched on like a debug run, not always on; each step saves its output when preview is on. |
| S10 | **Name.** | **Decided: Bricks.** File and key names move to `bricks` in code later (roadmap item `bricks-rename`). |

## 7.8 As shipped (2026-12-06)

The rest of the chain landed in one change, on top of the first slice (stages, marks, cable checks,
bypass/remove/move, the grouped step list):

- **Inserting and tuning steps.** A subject's chain edits gain four more changes: `insert` (a new step
  of one kind, at a position, with its own settings), `params` (replace a step's own settings),
  `link`/`unlink` (S8: a step takes its settings from another step; unlinking keeps the settings it
  had through the link; links are flat — a linked step is never a link target). Edits may name type
  steps, pack steps, and steps an earlier edit in the same list inserted.
- **Pack steps gate like any step.** A style pack's steps are steps in `flow.plan` and in the subject's
  step list: they hold pictures, take jobs, are approved in order, and gate the steps after them
  exactly like a type's steps. They ask for no fields and no pictures, so approving one is never
  blocked by content — a pack step can hold a subject up only until it is approved, never for good.
  (This settles the question the style-packs change left open, where pack steps showed on the Build
  card and in `dd check` only.)
- **Per-step preview (S9).** A per-subject switch on the Art tab ("Step previews"), off by default.
  With it on, each step row and step screen shows the picture the chain holds after that step: the
  newest picture recorded on the step, or the one carried forward from before it — a switched-off
  step passes its picture through unchanged. Nothing new is made; it is a view over what the steps
  already saved.
- **Compile (S2).** "Put the steps together" in the steps editor splices the chain's generative
  steps into one ComfyUI workflow per subject (`workflows.splice`): each later step's picture
  inputs are dropped and its readers rewired to the previous step's saved picture, intermediate
  saves are dropped so the combined workflow saves once at the end, and every step's `DD:` inputs
  are renamed `DD:<step>.<name>` so each step stays fillable on its own. Steps whose work is a
  DepthDriver operation (pixelate, palette-snap, keyframes, packing) cannot splice — they stay
  operations between the generative steps and are named in the result, as are steps whose workflow
  is not saved yet. The steps also stay separate saved workflows, run in sequence as before.
- **Approval wording (S6).** "Marked" reads as: the step carries an instance mark (the status
  file's `instances` scope, key `type/step`). The steps editor shows "Needs your OK" on a marked
  step and "Flows through" on an unmarked one, with the rule stated at the top of the editor.
- **The "Change the steps" editor.** A card on the subject's Art tab: move a step up or down,
  switch it off or on, take it out and put it back, add a step of any kind at any position, edit a
  step's settings, link or unlink its settings, compile the chain, or start over with the type's
  usual steps. Every change saves the whole list of edits at once, checked against the chain.
- **Edits through the data layer.** `dd data set <type>/<id> chain.edits '<json list>'` writes the
  same edits (the MCP `set` tool reaches the same path), `dd data get` notes how many edits a
  subject carries, and `dd check` sweeps every subject's own chain: edits that no longer fit, and
  cable problems in the subject's chain, are named per subject — including records edited by hand,
  which saving alone would never re-check.
- **Bricks in chains.** A type's `include:` lines expand at load (bricks.md §1.3), so a chain can
  hold brick steps like any others, under their prefixed ids.
