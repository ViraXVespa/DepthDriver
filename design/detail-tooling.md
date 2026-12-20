# Programmatic detail tooling: the action notation and the post operators

Status: current plan

The tooling that operates *programmatically* over the storyboard's
direction and detail data (issue #2585): a structured form for
action that tools can parse, render, check and transform, and the
deterministic post-processing operators over finished material
that the pipeline and the storyboard's execution leg invoke by
name. The Author's direction for the family (2026-12-19): "there
was also supposed to be a whole bunch of programmatic detail tools
for things like action notation and post processing. Those gaps
need to be filled, too."

The family's working example is the H3 Director Kit (King Stanky,
MIT; harvested read-only in the drive's working files,
`h3-harvest/`): its gates, pace/holds measures, mouth check and
post chain are programmatic tools over direction data. Its
patterns are pillaged here — props by key, the end state written,
one beat per step, a clip plus an effects list — its machinery is
not ported, and its remote/paid endpoint material stays
quarantined in the harvest (gate G-11).

## The census, in short

What stood when this design was written, and what the build did
about each:

- **Stills post-processing stood whole.** The ops registry
  (`depthdriver/ops/`, the build of `nodes-and-ops.md` §2.2)
  already carries every image tool as a named op with a settings
  schema, composable in chains with presets, validated before
  running, reachable from `dd ops`. Nothing was added there.
- **Action had no form.** A panel's description says what the
  picture shows; what *happens* in it stood nowhere — the film
  compile carried it in the caller's adjust words "until the field
  stands" (issue #2541). The notation below is the form.
- **Clips had verbs, not operators.** `depthdriver/clip/` offered
  trim / join / verify / audiocheck / mix / master as one-off CLI
  verbs — none registered, none chain-composable, and no
  frame-span effect operators. The post operators below are the
  registered form, and `dd ops chain` now runs over files.
- **The kit's measure tools belong to their own filings.** Pace
  floors and holds detection ride the timing data (#2540); the
  mouth check is #2545's build; stage geometry and motion
  measurement rode #2539; the moiré check belongs with the
  treatments (#2550). They are the family's other members, named
  here so the map is whole; this build carries none of them.

## The action notation (`depthdriver/style/notation.py`)

A short text, one step per line. Four step kinds:

```
prop shawl: a cream wool shawl with a fringed edge
keeper: reaches across and takes @shawl's edge [with: left hand] [ends: the shawl hanging from her right elbow]
camera: push-in slow
hold: 6f
```

- **`prop <key>: <look words>`** declares a prop once; steps refer
  to it as `@key`. The kit's prop-canonical rule: describe each
  prop once and refer by key, so the full look is restated where
  the prop is used. A key declared twice, and a `@key` with no
  declaration, are checker problems.
- **`<who>: <action words> [slots]`** is one action beat — one
  beat per step, the kit's one-action-per-cut discipline at panel
  scale. The action itself stays the author's spelled-out words:
  the kit's measured lesson is that spelled-out actions land and
  vague ones fail, so the notation structures *around* the phrase
  rather than shrinking it into a verb list. The slots are named
  and closed: `with` (the hand or instrument), `ends` (the end
  state — written, never implied; the kit writes the end pose),
  `at` and `for` (the step's offset and duration in the panel's
  span).
- **`camera: <move> [speed]`** names the shot's one move in issue
  #2539's vocabulary, read from `style/panels.py`'s own maps — one
  vocabulary, never a second copy — and is spoken by
  `camera_words` itself. A speed with `locked` is a problem, by
  the same rule the composition states.
- **`hold: <time>`** keeps the picture still for its span.

Times read as `<n>f` (frames, on the 24 fps clock the direction
material is timed on; frames are whole) or `<n>s` (seconds, a
fraction allowed).

Four operations over the form, each a function of the module:

- **parse** — text to step data (plain dicts), with every problem
  reported in plain words, naming its line.
- **render** — step data back to the canonical text: one step per
  line, slots in their standing order (`at`, `for`, `with`,
  `ends`), times in canonical form. Parsing the render of a parse
  gives the parse back; the tests pin the round-trip.
- **check** — the problems alone. `dd check`'s scene judging reads
  a panel row's `action` value with it, the way it judges the
  row's camera values against the camera vocabulary — the row key
  is the first standing place the notation is judged from.
- **words** — `notation_words(steps)`, the neutral prose
  rendering: the actor leading its words, each `@key` spoken as
  its prop's look, slots composed as clauses in a fixed order,
  camera steps spoken by `camera_words`. This is the rendering a
  video leg is handed, and the one function issue #2546's
  per-model derivations read and override.

One transform stands: **`scale_times(steps, factor)`** scales
every `at` / `for` / `hold` mark — the kit's `time_scale`
compensation (a leg that runs late against written time is handed
the notation pre-scaled) as a transform over the form, and the
first transform a derivation performs. Frames stay whole.

The seams, stated once: the notation is what #2541's field
*holds* — its column declaration, studio form and packet
composition are that build's, and the film compile's adjust slot
is where `notation_words` rides until then. Derivations (#2546)
render *from* the parse and the neutral rendering. A treatment
(#2550) is scene table data, not a step in a panel's action, and
the notation carries no treatment steps.

## The post operators (`depthdriver/ops/post.py`)

Three operators over finished clips, registered in the standing
registry as file-taking, file-making ops (group "Post (clips)";
the `glb-check` op is the form's precedent), so a recipe, a chain
or the film leg invokes them by name:

- **`freeze`** — hold the frame at `at` for `dur`. The kit's
  hitstop and its hold are this one mechanism. The soundtrack is
  held with the picture (silence padded into the span), so the
  clip grows by exactly the hold.
- **`shake`** — over the span from `at` for `dur`, shift the
  picture by whole pixels on a curve that starts at `amp` and
  decays to nothing: the shake half of a hit. Whole pixels keep
  the line crisp; the curve is a pure function of time and
  `seed`, so the same clip and settings shake the same way twice.
- **`flash`** — cover `frames` frames at `at` with one colour,
  default the kit's cream, not pure white. One op is one flash,
  so a strobing train cannot be authored through it; a longer
  cover is `freeze`'s job, and the kit's bound — no more than
  three flashes a second — is the discipline a chain of flashes
  answers to.

Each op is a pure function of (clip, settings): the same clip
through the same op twice gives the same file, byte for byte.
Each runs ffmpeg in the clip tools' standing form (H.264, the
soundtrack carried — re-encoded where the op filters it, since a
filtered stream cannot be stream-copied), writes `<stem>-<op>`
beside its input (or into the context's wip), and reports
measured facts: the output's duration and decoded frame count,
read back — not the numbers it was asked for.

**Chains over files.** `dd ops chain` expands its chain first:
when every op takes files, the inputs pass as paths and each op
hands its output path to the next; a chain mixing file ops with
picture ops is refused in plain words, and a picture chain runs
exactly as before. Composition was already the registry's form;
this removes the one assumption that kept clips out of it.

## What this design does not carry

- **Scene-level notation law** — the kit's cross-panel rules (an
  action stated as an action in exactly one panel of a scene,
  hand state restated across panels, a placed prop moving only
  through an action) judged over a scene's panels together. It
  waits on #2541's field, which gives those panels a standing
  place to be judged from; it is filed as its own issue, blocked
  by #2541, with this build as its base.
- **The consumers' own builds** — #2541's field and composition,
  #2546's derivations, #2579's animation data, #2550's
  treatments, #2584's generative declaration. The notation and
  the operators are what they hold, render from and invoke; their
  builds are theirs.
- **Transitions** (#2544) happen across a join; these operators
  run inside one finished clip and name no join.
