# Project uses

Status: current plan

The design record for issue #1779: a project declares what it uses, and
the tool scopes itself to the declaration. The proposal stands as
comment 7673784601 on #1779; the build landed on that card (the
`[uses]` table, the resolver and the mapping file, with setup, doctor
and the Studio reading them). This document is the standing record of
the design as decided and built; the open questions at the end are
Vira's, and no build settles them.

## The declaration

A project declares its uses in a `[uses]` table in its
`depthdriver.toml`. The toggles name capabilities, not game words, so
the same list serves a game, a scene and video project, or character
art. Omitted means what DepthDriver does today: a project with no
`[uses]` table, or with only some keys, keeps everything it has now,
and only a key set off — or to the narrower value — removes something.

The sixteen resolved lines (`depthdriver/config/uses.py`):

| Key | Plain-words question | Values |
|---|---|---|
| `media` | Where do pictures and other media come from? | `local` (ComfyUI on this PC), `agent` (an assistant's own tools, nothing installed), `mixed` (per kind, see `media_for`) |
| `media_for` | For a mixed project, which kinds route where? | a per-kind map over the asset kinds (characters, backgrounds, effects, sound) |
| `review` | Should an AI reviewer check pictures and auto-tune them? | on / off |
| `bodies` | Do characters and creatures get 3D models? | `2d`, `3d`, `both` |
| `animation` | How do things move? | any of `cutout`, `rig3d`, `frames`, `imported`; empty = nothing moves |
| `video` | Short video clips? | on / off |
| `sound` | Sound effects and music? | on / off |
| `voice` | Voices and voice profiles? | on / off |
| `world` | Maps, levels and tiles? | on / off |
| `paperdoll` | Swappable outfits and body parts instead of one fixed character? | on / off |
| `sprite_look` | How are 2D characters built? | `baked`; `stacked` is reserved and refused today |
| `scenes` | Story scenes and storyboards (authored panels)? | on / off |
| `gameplay` | Game rules and stats: behaviour, phases, drops, progression flags? | on / off |
| `source_material` | Work from outside video and audio (transcripts, voices)? | on / off |
| `testing` | Show the Smoke, Benchmarks and Coverage pages? | on / off |
| `delivery` | Where do finished things go? | `godot` or `files` |
| `dataset` | Keep a training dataset? | on / off |

Two shape decisions the build carries, derived on #1779 from the
record: the declaration shape is the capability-declaration form, not
per-kind switches; and the standing `[generation]` declaration is
absorbed — a project that declares the agent generation route and no
`[uses] media` resolves to `media = "agent"`, and the agent route's
declared capabilities are the clamp's list when `[uses.agent]` stands
silent. `voice` stands split from `source_material`: the host tools it
gates are voice-specific. `delivery` reads `[export] targets` when
`[uses]` is silent (no list, or a list naming godot, reads `godot`; a
list of plain-files only reads `files`).

## The resolver

One function answers every reader: `effective_uses(game, profile)` in
`depthdriver/config/uses.py`, returning the `Uses` record — the
sixteen resolved lines, the clamp notes in plain words, and the
per-kind verdicts (`kind_used`) the setup and doctor scoping read.

Effective use is the project setting AND what this machine can do: a
kind the active hardware profile leaves out on purpose
(`profiles.left_out`) is not used either, whatever the project
declares — and a project's `[models]` pin still overrides the
omission, as `profiles.pick` has always read it.

## The agent clamp

When a project's work routes to an agent — `media` is `agent`, or
`mixed` routes a toggle's asset kinds to the agent — and a capability
list stands (`[uses.agent] can`, or the absorbed `[generation]`
declaration), a toggle whose capability the list does not hold is off
in effect, and the clamp is spoken in `Uses.clamps` in plain words.
The clamped toggles are the ones with a capability name: review
(review), video (image-to-video) and sound (audio). No list standing
means no clamp: undeclared capabilities are the route verdict's
business, not the clamp's.

## The mapping file

The kind gates and the `media_for` routing live in data, not code:
`depthdriver/catalog/uses.yaml` maps every workflow kind and every
Studio action to the `[uses]` line that carries it (or to `always`),
guarded by `dd check` (`mapping_problems`): a new feature cannot ship
ungated. The mapping's second half gates the Studio's actions — the
Studio hides the actions whose gate stands closed, and the actions
whose workflow kind the active profile leaves out.

## Presets and the init tree

Presets are named bundles of the lines above; every value can still be
changed. The proposal's set: **sprites-2d** (2D game sprites),
**characters-3d** (game characters built from 3D models),
**scenes-video** (scenes, storyboards, video; no game),
**character-art** (character art and consistency; no game),
**minimal** (organize and write; bring your own art) and
**everything** (today's behaviour; what existing projects get).
Starter types follow the preset through the existing `[types] order`
mechanism; flipping a toggle later offers the matching types, never
silently, and never removes a subject.

`dd init` reaches the declaration through a question tree that is
data, not code (`catalog/init_tree.yaml`): each question has an id,
plain words, answer choices, a `when:` condition on earlier answers,
and what it writes. The interactive walkthrough and the agent mode
both read it, so they cannot drift apart.

## What each line gates

A line set off (or to the narrower value) scopes four surfaces:
`dd setup` does not download what the line carries and `dd doctor`
does not check it; the Studio hides the actions, steps and pages the
line carries; smoke marks the cases the line carries `not-for-setup`,
outside the pass/fail totals; and the agent surface is not offered the
tools of a line that is off. Turning a parent off clamps its children
off and says so in plain words; it never deletes subjects or data.
Turning it back on restores everything. The dependencies: `rig3d`
needs `bodies` of 3d/both, and `guide-redraw` needs `rig3d` and
`frames`; review, video, sound, cutout, frames, 3D and tiles need
`media` local or mixed; paperdoll only matters if a character type is
present.

Pixel look is not a toggle: it belongs to the style lock and pack (the
ruling on #1807). The pixel-finish actions show when the style lock or
pack declares a pixel finish, and stay available in `dd img` either
way. Sprite stacking is reserved (#1807): the `sprite_look` key exists
so the schema is stable; the `stacked` value is refused today with a
plain message.

## Open questions

1. The asset-kind vocabulary `media_for` routes over. The build
   carries four kinds (characters, backgrounds, effects, sound); the
   vocabulary itself was left open on #1779.
