# Custom-art story scenes

Status: current plan

The design for scenes whose art is purpose-made for the scene itself:
a short sequence of authored panels, each drawn for that moment, in a
visual treatment that reads as deliberately different from the game's
regular art. This is a design only — no type, action, workflow or
scaffolding is built by this note. The setup work it identifies is
carried by the spec items `story-scene-type`, `scene-panel-art`,
`scene-cast-consistency` and `scene-character-slot`.

> **Built since (2026-12-08):** the "design only" framing above is history. The four spec items
> this note names are done, and `story-scene` ships as a starter type (docs/ROADMAP.md). What
> remains is the end-to-end confirmation with a real scene (see "Confirmation still needed"
> below), which is game-side work.

Where this comes from: a game DepthDriver serves classifies its
cinematics per scene. Some scenes are rendered in the engine, from the
game's regular assets, and are the game's own business (see the
boundary below). A few are *custom story scenes*: the moment matters
enough to get its own art. The first one is already designed on the
game's side: right after character creation, the new character is
caught scavenging food by the guild's receptionist, who talks them
into becoming a delver instead. It plays once per new character, it is
skippable, and alternate versions of it are a stretch goal for later.
Everything below is written for that shape of scene, in generic terms:
a handful of panels, a small fixed cast plus the player's own
character, dialogue over the panels, played once, skippable.

## The boundary, first

DepthDriver authors *content*. A story scene in DepthDriver is the
panels and the script data — nothing more. The game owns everything
about playback: when a scene triggers, how long a panel stays up,
skipping, input, transitions, and the code that composites anything at
runtime. DepthDriver does not grow a cutscene player, a timeline
editor, or any runtime component, and this design asks for none.

Scenes a game renders in-engine (a character walks in, faints, wakes
up somewhere else — staged from ordinary sprites and animation) are
not story scenes in this sense at all. They need no new setup: their
assets are ordinary subjects made the ordinary way, and the staging is
game code. If a game later decides such a scene deserves purpose-made
art, it reclassifies it as a story scene and authors one; nothing in
DepthDriver changes when it does.

## The content model: a scene is a subject

A story scene is a **subject of its own type** (working name
`story-scene`), not a field bolted onto a character or a quest. That
is how every other kind of content is declared — a type file with
steps, fields and actions — and a scene fits the shape: it has its own
data, its own art, its own marks and approvals, and it links to the
subjects it involves. A game that uses story scenes adds the type;
a game that doesn't never sees it.

The record a scene carries:

- **Details.** What the scene is (summary), and its play facts as
  authored data: plays-once, skippable. *When* it plays — the trigger
  — is recorded as a named condition key the game resolves, the same
  way a dialog line's `when` is a text condition today (npc type,
  dialog step). DepthDriver records the name; the game's systems own
  what it means. (Compound story conditions across subjects are the
  `interaction-history` item's territory, later; a scene names its
  trigger, it does not grow a condition language.)
- **Cast.** Links to the subjects who appear: the fixed cast (NPC and
  character subjects, whose approved art is their identity) and a
  marker for the player's own character, who is a role in the scene,
  not a subject — there is no record for them at authoring time (see
  the pipeline section, where that problem gets its answer).
- **Script.** The scene as an ordered list of **beats**. A beat is one
  panel plus what is said over it: a panel reference (or "same panel
  as before" for a line that lands while the picture holds), the
  speaker (a cast link, or the player-character role), and the
  dialogue **keys** spoken on that beat, in order. The script is the
  single ordered thing the game plays; panels and lines never drift
  apart because they are rows of one table, not two lists to keep in
  sync by hand.
- **Panels.** The panel list the beats point at. Each panel is a row:
  its own id, a plain-words description of what the picture shows
  (which becomes the generation prompt's core), who is in it (cast
  links and/or the player-character role, and how the character is
  framed — see below), and its framing (a wide establishing shot, a
  close two-shot, a detail — as authored words the prompt carries).
  The row also carries its camera direction as named values — a
  shot size, an angle, and the one move the camera makes, with its
  speed (issue #2539) — which the panel composition renders into
  the packet's words beside the framing. The framing stays the
  author's own words; the named values are the checkable, portable
  part of the direction: `dd check` judges them against the
  vocabulary, and a leg that animates the panel — the video step,
  an assembly tween — executes the move from the same words, so a
  push-in is authored in the scene rather than invented by the
  tooling at assembly time. One move per shot, and a move's
  direction (a pan left, a track alongside) belongs in the framing
  words, not in another field.
  The row also carries its **action** (issue #2541): what happens
  in the panel — who moves, how, in what order, ending where —
  as a field of its own, distinct from the description. The
  description says what the picture shows; the action says what
  the moment does, and a still has no use for it: the one panel
  composition does not read the field, so the still's packet
  never carries it, and a panel is art-directed twice — once as
  a picture, once as a moment. The action's form is the action
  notation (issue #2585): one step per line, the action in the
  author's spelled-out words with its end state written, props
  declared once by key, a camera step and a hold step standing
  in the same text on the notation's clock. The film compile
  renders the notation into the clip's prompt; `dd check`
  judges it the way it judges camera values, so a broken step
  is caught there rather than silently dropped by the leg that
  animates the panel.
  And the row carries its **timing** (issue #2540): a length in
  seconds — the units the film leg consumes — standing over the
  run's one length where the row states one. The compiled
  segment carries the effective length, the executing leg runs
  it, and the panel's spoken lines fit to it (see the lip-sync
  passage above). A beat may also name a **sync point**: what
  its lines land against — a panel, a moment in the panel's
  action, a cue — in the author's words. It rides the film
  plan on the beat's lines as data, so the legs that execute
  the scene land the lines on the moment named instead of a
  default; nothing speaks it in a prompt. The sync's forms are
  words, so the check does not judge it: a cue and a mistyped
  panel name are the same shape of text, and the author's words
  stand. The action, the length and the sync ride the export as
  the tables' own data, the way every authored column does;
  whether game playback ever reads them is the game's
  business — their home is the storyboard either way.
  The panel's picture itself is made on the panels step, one picture
  per row (see the pipeline section for what that needs).

**Dialogue binding.** A scene does not hold line text. Dialogue is
already a DepthDriver surface — today the npc type's dialog step, a
lines table of text keys and text — and the game's design makes
branching dialogue trees a DepthDriver integration surface in their
own right, with all text flowing through the game's localization
layer by key. A scene binds to that system the same way regardless of
which form it takes: a beat names dialogue keys, and the text lives
with the dialogue, resolved by key at runtime in the player's
language. Branching choices, where a scene has them, are dialogue
tree business; a beat can name the tree node where a branch begins,
but the tree is not copied into the scene. This keeps one source of
truth for every line: change a line in the dialogue and every scene
that speaks it changes; translate once, and scenes are translated.

*Amendment (2026-12-07, issue #318):* a scene may also carry a
decision point of its own — a beat that *is* the point where the
player decides, native to the scene record rather than reached
through dialogue it names. Vira settled that scenes get their own;
the design is in
[dialogue-choices.md](dialogue-choices.md) ("Decisions in story
scenes"), and the build is the spec item `scene-decisions`. The
dialogue route above stands unchanged, and a scene's spoken lines
still bind by key exactly as this section describes — what the
amendment adds is the decision point, not a second home for lines.

**Lip sync (issue #2545).** A spoken line's mouth movement is
*derived data*, never authored and never stored on the scene: the
film compile resolves each beat's dialogue keys against the
speaker's dialog lines and derives the line's **viseme track**
(`dd.lipsync/1`, `depthdriver/style/lipsync.py`) — a run of
mouth-shape spans over the line's seconds, keyed to the beat's
place in the script and the line's key. The track is a compact
letter-to-sound read of the line's text, sized to mouth shapes
rather than phonetic transcription; its bilabial closures stand as
first-class spans, and a line of hum alone derives a closed-mouth
track. The compile carries each filmed panel's tracks in its
segment (`lines`) and speaks their direction in the segment's
prompt — the speaker named, the shapes in order, only the
speakers' mouths moving where other faces stand, and mouths closed
before and after the lines. Where a segment's seconds stand (a
panel's authored length, issue #2540, standing over the run's one
length), the tracks fit to them; a
measured duration for a line, where one stands, enters through the
same fit. The sprite route reads the same track: a talk clip
rendered with a line's track drives the blend's jaw from it and
stills at the line's end. A line the record cannot resolve — a key
the speaker's dialog does not hold, a player-character beat, whose
lines have no dialog home — derives no track and is named in the
plan's notes, never silently dropped.

**Variants.** Alternate versions of a scene (the stretch goal) live
on the same record: a variant is a named alternate set of panel rows
plus the beats that differ, sharing the beats and panels that don't.
The scene record holds the sets side by side; which variant plays is
the game's choice at runtime, by the same kind of named condition key
as the trigger. The model deliberately says no more than that — how
variants get chosen, and whether they differ by a panel or by a whole
script, is the game's design to settle when the stretch goal becomes
real work. What the model guarantees is only that a variant is *data
on the scene*, not a second scene subject to keep in sync with the
first.

## The art pipeline

Scene art is made with the machinery that already exists — saved
ComfyUI workflows, the picture actions (generate, edit, tune, review),
style locks, and per-picture human approval. What is new is the shape
of the work, in four parts.

**Cinematic size.** Panels are wide frames, not square sprites.
Nothing in DepthDriver forces a square: workflows take `DD:width` and
`DD:height`, and picture sizes are a type's own data (the style pack's
sizes, the game's `source_px`). The scene type declares a cinematic
frame size of its own (a 16:9-class frame, at whatever resolution the
game's style sets), and the subject's export canvas follows the type,
as it does for any subject. The finish chain for panels is the type's
own too — a painted scene does not get pixelated just because the
game's sprites do.

**A distinct treatment.** Scene art must *not* look like game art
dressed up; it is a different register on purpose. The mechanism is
the one style locks already have: a type's lock (`[style.types.<id>]`)
may **replace** the game lock instead of extending it. The scene
type's lock is a replace-mode lock — its own prompt, negative and
reference pictures describing the scene treatment (for example an
illustrated, painterly look against a pixel-art game) — so every
panel generation starts from the scene look, not the game look. A
single scene may extend its type lock further through its record,
the way a type extends the game's, when one scene needs a mood of its
own. No new style machinery is needed for this; it is the existing
layering used at full strength.

**A fixed cast member stays themselves.** The receptionist appears in
most of the scene's panels and must be recognisably the same person in
every one. The honest answer has two halves:

- *When reference-image support lands* (the `reference-tools` roadmap
  item, M3, open), each panel generation takes the cast subject's
  approved pictures — their portrait and locked views, which the
  character and npc type locks already call "the identity" — as
  reference inputs, so the model draws *that person* in the panel's
  pose and framing. That is the designed route, and it is why
  `scene-cast-consistency` is sequenced after `reference-tools`
  rather than pretending the problem is already solved.
- *Until then*, consistency is held the way low-count art has always
  been held: the style lock, a per-panel prompt that names the
  character's fixed traits, a fixed seed family where the workflow
  allows, and a human reviewing every panel against the cast subject's
  approved art before approving it. A story scene is a handful of
  panels, not an animation's hundreds of frames, so per-panel review
  is the intended pace, not a workaround — the review action and the
  marks already exist for exactly this. The design accepts interim
  consistency as *reviewed*, not *guaranteed*, and says so.

**What the live proof found (issue #229, PRs #307 and #338).** The
route above is built and confirmed on a real card. The picture lent is
the cast member's approved portrait when they have one (else their
newest approved picture): a full-body design sheet fed as the
reference redraws the sheet — its layout, its flat plate — instead of
steering the person, where the portrait steers the person and leaves
the panel's staging standing. The route that visibly steers is Krea 2
Turbo's native multi-reference, selectable for panels the ordinary
way (the panels recipe's model); the default FLUX.2 Klein route
showed no visible pull, and the SDXL IPAdapter route collapsed the
panel onto the reference. Two limits stand: the lent picture's flat
plate floods the panel's background when the panel's words leave the
background open (a panel's description is where its setting is
authored), and the feed guides identity rather than overriding it —
a panel whose words describe someone else gains a second figure
instead of a recast one.

**The player's own character is in the scene.** This is the hard part,
and it is hard for a structural reason: the scene is authored before
any player exists, and the character it stars is created by the
player, in the game, possibly years after the panel was drawn. The
options, worked through:

1. **Generate the panels at runtime**, in the game, with the created
   character's reference fed in. This is the only option that puts the
   player's actual face in fully painted panels — and it is rejected.
   DepthDriver is an authoring tool; nothing of it runs inside a
   shipped game. The game targets platforms with no ComfyUI and no
   guarantee of a suitable GPU, a generation takes minutes and a
   network-class model stack, and a scene that must play the moment
   character creation ends cannot wait on any of that. Runtime
   generation would also make the scene's art unreviewable — nobody
   approves what a panel looks like before a player sees it, which
   breaks the approval discipline everything else in DepthDriver
   runs on.
2. **Author the panels in layers and composite the character in.**
   A panel that needs the character visible is drawn in layers: the
   scene art with a named *character slot* — a masked place, at the
   right scale and lighting line, where the character stands — and the
   game draws the player's actual character (their paperdoll render,
   which the game already produces) into the slot when the scene
   plays. The panel art stays purpose-made and reviewed; the character
   in it is genuinely the player's. The costs are real: the composited
   character is game-rendered, so the register shifts exactly where
   the player looks hardest; the slot discipline (mask, scale,
   eyeline, a shadow that grounds them) is authoring work per panel;
   and it depends on the game having a character render at panel
   scale, which is the paperdoll system's output used at a size it
   wasn't drawn for. This is the escape hatch, not the default.
3. **Keep the character anonymous in frame.** The classical solution,
   and the recommended default: the scene's shot grammar frames the
   player character so their created appearance never has to match a
   painting — seen from behind, in silhouette against light, hands
   and arms in frame (reaching, taking, holding), over the fixed
   character's shoulder, a figure in a hooded or shadowed place. The
   confirmed scene is naturally built this way: the drama is on the
   receptionist's face and the dumpster's contents, not on the new
   delver's. The costs: it constrains shot design — no close-up on the
   protagonist's reaction — and a scene whose whole point is the
   protagonist's face cannot use it. The benefit is that the panels
   are fully purpose-made, fully reviewed, made once, and correct for
   every character any player will ever create, with no dependency on
   the paperdoll system, reference tooling, or anything at runtime.

The design's answer is **3 as the grammar, 2 as the exception**: a
panel row records how the character is framed (anonymous framing, or
a character slot), the anonymous framings are the vocabulary a scene
is written in first, and a panel that truly needs the character
visible declares a slot and is authored in layers for it. The slot's
export shape deliberately stays close to what already exists —
full-canvas aligned layers with placement data, the same spirit as
the paper-doll offsets and the cutout rig's layers, so the game
learns one compositing shape, not three. Option 1 is recorded as
considered and rejected, so nobody has to re-litigate it.

**Filming a panel (issue #2542).** A panel row may ask for a clip as
well as a picture (the row's *Make a clip* tick), and the panels step
then executes video, in three pieces that mirror how the stills work:

- *The compiler* (`depthdriver/style/film.py`) turns the scene record
  into a clip plan: one segment per asking row, in table order. A
  segment's prompt is the panel's own composition — the one
  composition the stills use — with the row's camera move spoken as
  motion; its first frame is the panel's approved picture (a slot
  panel starts from its behind layer, the scene art the rest hangs
  on); its last frame, when the next panel in table order already
  holds an approved picture, is that picture — the strongest
  continuity instrument the video leg has, because the scene's end
  frame is authored rather than generated. The compile refuses in
  plain words when an asking panel holds no approved picture to start
  from: a clip is made *from* the panel's approved art, never instead
  of it.
- *The render chain* is the standing route-neutral seam
  (`drivers/run.py`), unmodified: the studio's film job resolves the
  game's declared route the standing way, and the seam's
  planning-time capability refusal stands before anything executes —
  a route that cannot make a video refuses with its own words. The
  local route runs the saved video workflow through the studio's
  client; an agent route waits inside the job on its session,
  answerable through the standing answer surfaces. A segment's last
  frame is fed only where the route takes it — a workflow with two
  picture slots, or an agent backend declaring `first-last-frame`;
  the saved video workflow takes one picture today, so on the local
  route the last frame stands authored but unfed, and the run's
  record says so in plain words rather than dropping it silently.
- *The take queue* is the compiled plan itself, executed in order
  inside the step's one job — no second queue, no line editing. Each
  take renders only from its compiled segment, the plan record stands
  in the step's gen folder beside the takes, and every take registers
  against its panel with its route and cost, entering the standing
  review and approval machinery as a candidate. The step is not
  finished until an approved clip stands against each asking panel,
  the way it is not finished until an approved picture stands against
  each panel; `art_needs` counts the gap the same way and serves one
  film packet per missing panel.

The shape is the H3 Director Kit's board compile, gate flow and take
gate (King Stanky, MIT — the harvest record is
`h3-harvest/dd-2542-execution.md` in the drive's working files),
pillaged rather than ported: the kit compiles a board file behind
named gates, and here the board is the scene record itself and the
gates are the record's own standings — approval standing as the frame
gate, the compile's plain-words refusal as the compile gate, the
seam's capability refusal unchanged. The kit's checklist files,
verdict surfaces and host mechanics are not adopted; the record
already holds what they would duplicate. What the compile names but
does not invent: a run carries one length where no panel authors
its own (issue #2540's field stands over it, panel by panel);
clips are rendered silent, but they are not cue-less: a beat may
name sound cues from the scene's declared sounds, and the compile
carries each filmed panel's resolved cues on its segment as data,
beside its lines (issue #2543, below) — the cues stand as placed
data for the legs that assemble the film, and nothing speaks a cue
in a prompt; joining a scene's clips into one film carries the
scene's authored transitions (issue #2544, below). No paid or
remote endpoint enters any of this (gate G-11): the chain is built
against the local tooling that stands, and the kit's endpoint
material stays quarantined in the harvest.

**Transitions between panels (issue #2544).** A panel row can name
how the film moves into it from the panel before it: a
`transition` over a small vocabulary — *cut*, *dissolve*, *fade*
(through black), *match* — and, where the kind takes one, its
length in seconds (`transition_seconds`; a dissolve and a fade run
for a stated length, a cut and a match cut are splices and take
none). A blank transition is a plain cut, the way the film has
always joined. The vocabulary stands in one place
(`style/panels.py`), read the way the camera vocabulary is: the
type declares it as the column's options, `dd check` judges a
row's values against it — a kind it does not hold, a length
standing on a splice, a dissolve or fade with no length the join
can read — and the legs read it without judging.

A transition is never spoken in a packet: transitions are
composited in post, never rendered (the kit's rule — the harvest
record is `h3-harvest/dd-2544-transitions.md` in the drive's
working files). The film compile carries each segment's incoming
transition as plan data, and the plan's boundaries are those
transitions in order. The join leg executes them as authored:
`dd clip join` takes a per-boundary list (`--transitions`) beside
its standing uniform fade, the two forms never mixing in one join;
a dissolve crossfades by ffmpeg's dissolve, a fade goes through
black, and a cut or a match cut splices plain — what makes a match
cut a match is the panels' own composition (the same shape
standing in both frames), which the stills carry, not a blend the
join can apply. The join's manifest records each boundary it
executed — its kind, its crossfade and its length — beside the
parts' own fade spans, and `dd clip verify-join` holds each
boundary to its own recorded fade. The columns ride the export as
the table's own data, like every panel field, for consumers that
play scenes.

**Panels that stand as other panels (issue #2566).** A panel row
can name the panel it stands as (`same_as`) and state in its own
words what changes (`changes`): the same frame again, minus the
cards; the same lyric, in a new lock — the storyboard's form of
the refrain. The composition resolves the row it composes from
(the *effective row*, `style/panels.py`): the picture fields —
description, cast, environment, player framing, the camera fields
and the action — are inherited from the named panel, a reference
resolving up its chain to the panel that stands alone, and the
referencing row's own stated fields stand over the inherited
ones. The production fields (a length, a transition, the clip
ask, the slot geometry) are never inherited: a refrain returns as
a new panel of the film, not as the same take. The stated
difference speaks as the composition's closing sentence, after
everything inherited — the sameness is the picture, the difference
is said aloud. `dd check` judges the references like the rest of
the panel graph: a source the scene does not declare, a panel
standing as itself, a circle of references, and a stated
difference standing with no panel it differs from are each a
problem in plain words.

**Prop states (issue #2565).** A scene's props stand as stateful
elements in a table of their own on the panels step: a row sets
one prop's state on one panel — its count, its position, its
arrangement. A prop's state carries forward from the panel that
set it until a later panel's row changes it, field by field: a
row restating only the count leaves the position standing as it
was. The state standing in a panel rides that panel's film
segment as data (`props`), never as words the prompt speaks — the
counts a shot's content turns on (cards dealt, re-dealt and
counted) are held by the record exactly, so a miscount between
panels is a difference in data the tooling can read, not a drift
in prose it cannot. `dd check` judges the table like the
placements: a row's panel declared, its prop named, one panel
setting one prop once, and a count a whole number, none or more.
The panel reference above is the mechanism the prop table's
carry-forward stands beside: a referencing panel inherits its
source's picture, and the props' state at that panel is read from
the table in panel order, whichever panel's words composed it.

**Sub-compositions: insets and internal cuts (issues #2562,
#2563).** A panel is no longer atomic. A parts table on the panels
step holds a panel's sub-compositions — one row per part, named
once on its panel, of one of two kinds. An *inset* is a second
framed composition inside the panel's frame (picture-in-picture):
its own content, framing and register, composed into the panel's
packet as structure — spoken as its own sentence of the panel's
words, the way a placement is spoken — rather than as prose
inside the panel's description, where it read as scene content
instead of composition. A *cut* is the shot's second composition
in sequence: an internal cut inside the one shot, distinct from a
transition between panels (issue #2544, which joins two panels'
clips) and from an in-place state change inside one composition
(a treatment's span, or a prop's carried state). A still cannot
show a sequence, so a cut part never enters a still's words: it
speaks in the film segment's prompt, for the video leg to
execute, and rides the segment as data beside its words.
`dd check` judges the parts like the placements: a part's panel
declared, its name named and unique on its panel, and its kind in
the vocabulary the type declares.

**The cast's edges: forms and entities (issues #2568, #2569).**
Two tables on the panels step hold what the cast field alone
cannot. A *forms* table names the form of a cast subject a panel
uses — the costume, the variant, the design this panel draws them
in (issue #2568). The naming is declarative: the subject's
reference pool resolves it by its tags, the per-entry dimension
issue #2561 built — the entries carrying the name are the form's
entries, and a resolved form's identity stands in the packet as
the form's, the packet saying which form it drew. A name nothing
in the pool carries is named by the packet itself, in plain
words, beside the general identity that stands in its place —
never silently dropped, never silently honoured. `dd check`
judges the table like the placements: the panel declared, the
subject in that panel's cast, the form named, one form per
subject on a panel; whether a name resolves is the packet's to
name at composition time, not the check's, because resolution
reads the pool as it stands when the panel composes.

**Appearance, and the precedence of a named form (issue #2877).**
A cast subject's design stands on their record as the body step's
shape — the plain description the pictures follow — and the
composition speaks it in every panel the subject stands in, under
its own label beside their identity (`Appearance of <name>:`,
next to `Identity of <name>:`), as a stated part of what the
packet carries. Before this, the packet carried only the details
step's prose for a cast member, so a subject's design reached a
panel only where the panel's own words restated it by hand — and
the film's lead was drawn wrong by exactly that gap. The lore
facet's appearance field is not spoken: it is the sourced
evidence list the shape is drawn from, and no composition speaks
facet evidence. Where a panel names a subject's form and the name
resolves, the packet also states the precedence: that form's
design governs the subject in this panel, over the record's
general design. The ruling behind it is the Author's canon call —
a panel's design source is named, never carried as an unranked
contradiction — and naming is the form the cure takes: composition
does not suppress record prose against panel prose, because no
honest read can call two free texts contradictory without a
design vocabulary legislated for it, and on the agent route the
answering seat reads the packet whole and can honour the named
side. Where nobody names a form, no precedence is stated and none
is detected: the panel's own words lead the packet, and the
record's identity and appearance stand labelled behind them.

An *entities* table holds the scene's panel-local entities
(issue #2569): the figures and things that recur across panels
and need one consistent description, but are not cast subjects —
a rival vehicle, a pair of hand-drawn figures, a one-off party
member. An entity is declared once — a name, a description block,
the panels it stands in — and the composition speaks it in those
panels' packets under its own label, like cast, identically in
every panel, so its continuity is the record's rather than a
restatement's. It carries none of a subject record's weight or
canon claims; when an entity earns a life beyond the scene, it
graduates to a subject record and leaves the table. `dd check`
judges the entities like the scene's other declared things:
names unique, a description standing, at least one panel stood
in, and every panel named declared.

**Animation as authored data (issues #2579, #2567).** A panel
still authors a still; what the shot does over its time stands
in an *animations* table on the panels step — one row per
element that moves, or holds, inside one panel's shot. A row
names the element, the layer it stands on (the frame, the
environment, a subject, the detail — animation is per-layer,
the declaration belonging on the layer whose content moves),
and its timing shape: a hold, a ramp, a step sequence, a loop.
A change states both of its ends — the state it starts in and
the state it ends in; a hold states neither. An in-place change
inside a held composition (issue #2567) is exactly one such row
whose from and to both stand on a panel whose own composition
does not change — the counting field ticking through its
numbers, the grin widening, the cloud darkening — distinct from
the action notation (what a subject does, one species of
subject-layer animation), from a transition (between panels),
and from an internal cut (two compositions in sequence). The
row's `at` names when in the shot the change falls, priced
against the panel's authored seconds at design time. The film
compile speaks a panel's animations in its segment's prompt and
carries them in the segment as data, the declaration the
execution leg stages; a still's packet never carries them,
because a still cannot show a change over time. `dd check`
judges the table like the scene's other declarations: the panel
declared, the element named and animated once on its panel, the
layer and shape in their vocabularies, and a change stating
both of its ends — a moving shape with an end missing, or one
end standing without the other, is a change the execution leg
cannot stage.

**Standing detail across a scene (issue #2581).** The detail
layer gains its scene-level standing objects: a *details* table
on the panels step declares a named detail treatment once for
the scene — a caption face, an overlay format, a border, a
standing emblem — where the drive's breakdowns found the same
treatment restated per panel or omitted, its sameness existing
only in the breakdown documents. A row naming no panels stands
over the whole scene; a row naming panels stands over those,
and a panel-named row of the same name as a scene-wide row
replaces it for those panels, the per-panel override — the same
standing-object shape the style locks give the art side, at the
detail layer's span. The objects are composed into a panel's
packet as data only, riding the film segment beside its other
carried structure: a detail treatment is typeset text and
format, and text is typeset, never generated into art, so no
detail object is ever spoken into a generation prompt — the
legs that typeset and composite read the record exactly. `dd
check` judges the table like the scene's other declarations:
the name and its words standing, a name standing once at each
scope (the scene-wide row and a panel-named row of the same
name are the declaration and its override, not a duplication),
and every panel a row names declared.

**Lettering as storyboard data (issue #2553).** The detail
layer's sharpest tracked case stands as its own table: a
*lettering* table on the panels step declares typeset text as
a panel's content — a word, a number, a typeset beat. One row
is one piece of lettering on one panel: its key, the text
itself, and its typesetting as direction — the face, the
weight, the placement, the scale — with its hold and its
entry and exit in the timing form the panel's own length
uses. Whether lettering renders deterministically or rides
the packet as generation direction was the build's first
question, and the standing rule settles it: lettering is
typeset by the tooling and composited, exactly, the way the
scene's detail objects are — it rides the film segment as
data beside them, and no lettering is ever spoken into a
generation prompt, because text is typeset, never generated
into art. `dd check` judges the table like the scene's other
declarations: the panel declared, the key standing once on
its panel, the text standing, the entry and exit forms in
their vocabularies, the scale and hold as numbers more than
none.

**Generative fill, declared (issue #2584).** The detail
layer's other face: a *fills* table on the panels step
declares that a panel's detail is generative — produced by
running the detail layer through a generation pass to fill
out what does not need to be tracked: shadows, background
detail. One row declares one panel's detail generative and
states its latitude, the words naming what the pass may
invent; the storyboard says *that* the detail is generative
and with what latitude, and does not enumerate it. The
declaration is the line the packet itself draws: the fill
speaks in the panel's packet under its own label, the one
sanctioned invention, while tracked detail (lettering, the
standing detail objects, entities) stays held by its
declarations and the environment and subject layers stay
constrained by theirs — a fill is never theirs to sanction.
The boundary against a treatment (issue #2550) is the
declaration's kind: a treatment modifies the rendering of
declared content — a kind from a closed vocabulary, a
strength, a look that is a rendering target — while a fill
invents content the storyboard declines to declare anywhere
else, so it carries no kind and no strength; its latitude is
open words. The compiled segment carries the declaration as
data beside its spoken sentence. `dd check` judges the
table: the panel declared, the latitude standing, one
declaration per panel.

**Declared elements (issue #3214).** Content can also stand
*bound to a figure*: an *elements* table on the panels step
declares, one row per element, a piece of content anchored to
a placed subject — a rope at its wrists, waist or thighs, a
blindfold at its eyes, a strap across its torso. The ruling
that seats the class is the Author's, on the ritual centre of
the benchmark film: the bound state is composed from declared
elements over the subject's standing plate, not generated and
not substituted. An element is not an effect (issue #2897): an
effect is a layer standing on the frame, with a picture of its
own got from art, a plate, or a frame-sized procedural render;
an element has no picture — the composite draws it from the
placed figure's own geometry at the figure's lay, the
landmarks read as fractions of the figure's content box and
refined by the figure's own alpha (at a landmark's height,
the figure's opaque runs set the band's span). The draw is
disciplined against the register the film audits fault —
content that reads as pasted detail: the element is clipped
to the figure's silhouette, shaded as a wrap, modulated by
the figure's own luminance, and rested on a contact shadow,
and it is laid with the figure, before the panel's post
treatments, so the plate's grade treats it with the figure.
The composite's record accounts for every declared element —
performed, or named unperformed with its cause where the
figure's geometry names no landmark to bind — and a row the
vocabulary cannot read, or one binding a subject the panel
places no standing figure of, is a named gap the run refuses
on, in issue #3204's form. `dd check` judges the table: the
panel declared, the key standing once on its panel, the
subject standing, the kind in its vocabulary, the anchor a
landmark of its kind, the extent a number more than none.
Elements are performed by the tooling exactly and never
spoken into a generation prompt; the film compile does not
carry them — an element stands in the still the composite
writes, which is the film leg's material.

**Scene-level notation law (issue #2623).** The action
notation is judged twice: per panel, by the check that reads
each row's text on its own, and over the scene, by a pass that
reads the panels together in order, their notation parsed as
one body — the harvest's scene-level law, which no per-panel
check can state. Three rules. An action stated as an action in
exactly one panel of the scene: the same step, the same actor
and the same action words, standing in two panels plays the
beat twice, and the pass names both panels; what no panel
states it does not judge — written in none, a beat never
happens, and no read of the scene can name it, the law's
stated limit. Hand state restated across panels: a step whose
[with: …] names a hand holding a prop states that panel's
holding, and a later panel restating the prop in a different
hand, or a different holder's, with no [ends: …] on the step
spelling the handoff, is a prop changing hands undeclared —
the latest statement stands as the state the next panel is
judged against, because hand state is restated, never assumed
carried. A placed prop moves only through an action: a prop
key declared in a later panel with different look text, and no
action step in that panel naming the prop, is a continuity
break; an identical restatement is the same declaration and
stands clean. A panel whose notation does not parse is skipped
by the pass — its broken lines already stand reported by the
per-panel check, and law judged over a misread body would name
the wrong panels. The tree's standing scenes read clean under
the pass.

**Treatments on a scene (issue #2550).** A scene may also author
*treatments*: named effects over a span of the scene — a style shift,
chromatic aberration, a colour grade, grain, glitch, monochrome,
blur, a vignette, a sketch — recorded as rows of a treatments table on the
panels step. A row names its kind, the layer it acts on (the frame
composite, or the environment, subject or detail layer — treatments
are per-layer, the way locks are), its strength, the span it covers
(one panel, a run of panels, the whole scene, or a ramp between two
strengths across a run), and, where its kind reads one, its *look*.
A treatment composes with the scene's style locks and never replaces
one: the lock is the standing look, a treatment is what the film does
to it over its span, and the standing look resumes after it. (A lock
*switch* is a different object — issue #2554.)

Execution splits by the treatment's nature, the H3 Director Kit's
route discipline (spot first, then route; King Stanky, MIT — the
harvest record is `h3-harvest/dd-2550-effects.md` in the drive's
working files):

- *Post* kinds are deterministic work, applied by the tooling
  exactly and repeatably: the imaging suite's `treat` op over a
  still, and, inside the film job, over a rendered take's frames —
  seeded per frame, so grain and glitch move while the static kinds
  hold, in the kit's order of operations (the grade and the grain go
  on last, over everything). The compiled film plan carries each
  segment's frame treatments as data, and a take's registry entry
  names the treatments it stands under. Post kinds are never spoken
  in a panel's packet: treatment words in prompt text ask the model
  to draw what the tooling applies exactly (the kit's flat-light
  rule). A post treatment naming one layer applies to that layer's
  picture on the stills leg; a film take is a composite, so the
  compile states it in the plan and the job logs it — a stated fact,
  never a silent drop. A take that cannot be treated refuses in
  plain words rather than registering untreated.
- *Generative* kinds — a style shift, which has to be drawn
  differently — ride the panel's packet as direction: the row's own
  look words, held constant across the span at a constant strength,
  so the shift reads as one treatment rather than an improvisation
  per panel; on a ramp only the strength phrase moves. The words are
  composed by the one panel composition (`style/treatments.py` is
  the vocabulary; `treatment_words` there is the seam the per-model
  derivations of issue #2546 will read).

`dd check` judges a scene's treatment rows against the vocabulary
the way it judges camera values: an unknown kind, layer or span, a
strength outside 0–1, a ramp over a single panel, a span naming
panels the scene does not declare, a generative kind with no look —
each is a problem in plain words. A treatment row is a preset: it is
never edited into a different treatment; a variant is a new row.

**Locks as schedulable objects (issue #2554).** A scene may also
*schedule* its style locks: a locks table on the panels step names,
per layer, a home lock and alternates — each a standing lock in the
style system, named the way the style system names it, never a
re-description per panel. One row names one lock on one layer and
the panel it takes effect from, the authored sync point; a row
naming no panel is the layer's home lock, standing from the scene's
start. A switch holds whole-scene for its layer until the next
switch on that layer — never a per-panel drift — so the same
alternate recurs identically for the same cue, the schedule naming
the same standing lock each time. Locks are per-layer, not
per-panel: locks are spatial before they are temporal, a scene's
layers standing under different locks in the same frame at once,
each switching at its own sync points. A lock switch is a
different object from a treatment: a treatment is what the film
does to the standing look over its span, after which the standing
look resumes; a switch changes the standing look itself, and holds
until the next switch. The schedule resolves per panel
(`style/locks.py`) and the compiled film plan carries each
segment's standing locks as data — the lock named as data, the way
a post treatment is carried, for the generation to honour; nothing
speaks a lock in a prompt. `dd check` judges the table like the
scene's other declarations: the layer in its vocabulary, the
lock's name standing, a switch's panel declared, one home lock per
layer, and one switch per layer at any one panel.

**Environments on a scene (issue #2580).** A scene may also declare
its *environments*: the places its panels stand in, named once as
rows of an environments table on the panels step — the Author's
layer model (the storyboard scene is composited from an
environment layer, a subject layer and a detail layer) given its
data home. Before this, a panel's description was where its
setting was authored, so the same village was written out in every
panel that stood in it and its sameness across a film was nowhere
in the data — the drive's layer-model reassessment named it the
surface's largest single absence (one village authored seven
times, one field nine). A row names the place (its id), states what
it is (its identity words), names its art (a subject whose approved
picture is the place's own, the way a cast member's portrait is
theirs), and carries its perspective data — a horizon and a depth
scale — as data for the subject layer's derivation (issue #2577),
which nothing speaks in a packet. A panel row names its
environment by id; the one panel composition speaks the
environment's words as the panel's environment layer, ahead of the
panel's own words, so the location is established once and every
panel in it agrees; and the run plan lends the environment's art
to the panel ahead of the cast's pictures, with its own role
record (`chose: environment`), so the place stays itself across
the scene the way a fixed cast member does. An art subject with no
approved picture yet lends nothing, and the plan says the
environment is carried by its words alone. `dd check` judges the
table the way it judges the panel graph: ids unique within the
scene, a panel naming an environment the scene does not declare,
the perspective data as numbers in their ranges — each a problem
in plain words. A panel naming no environment composes exactly as
panels did before: the declaration is the scene's to grow into,
panel by panel.

**Placement on a scene (issues #2582 and #2564).** A scene may
also author *placements*: rows of a placements table on the panels
step, one row placing one subject in one panel — the subject layer
as data, where before it a packet carried who a panel's people
were and nothing of where they stood, at what depth, or at what
size (the reassessment's NL-03: composition appended identity
prose after a description of where everything was, and placement
existed nowhere as storyboard data). A row names its panel, its
subject (a cast member of that panel, named the way the cast names
them), where they stand (across and down the frame, each as a
share of the frame — placement is direction for generation, where
the character slot's pixels serve the game's compositor exactly),
the depth plane they stand on (foreground, midground, background —
a named vocabulary in `style/panels.py`, read by the type's
options, the composition's phrases and the scene check as one
list), and their size: the placement's *height*, the subject's
standing height as a share of the frame's height — the dimension
information the placement is fed by, standing on the placement
because the store carries no dimension field on a subject today —
multiplied by the row's *authored scale* (issue #2564), the
multiple of their standing height this panel draws them at: the
gags, the deliberate violations, which before this stood only as
adjectives in prose. The composition speaks each placement as
direction after the cast's identity words — the position in frame
thirds, the depth plane by name, the size they take up as a share
of the frame's height with the authored multiple beside it where
it moves — and, when a panel's placements state sizes that differ
by half again or more, states the scale relation once, from the
tallest to the shortest, so the relation is the packet's fact and
not each panel's prose implying it. One subject stands on two rows
of one panel when the panel places them twice, at two scales say.
A row may instead stand *vacated*: the subject is gone from where
they stood, and the packet speaks the empty place — a vacated
placement may name someone who is not in the panel's cast, which
is its point. `dd check` judges the table the same way: its panel
declared, its subject in that panel's cast (a vacated placement
excepted), its depth in the vocabulary, its numbers in their
ranges. The player character's slot keeps its own columns and its
own mechanism; placements are the cast's.

**The perspective derivation (issue #2577).** A placement's size
is its standing height times an effective multiple, and the
multiple is one dial read from two ends: where the row authors a
scale, that multiple stands — the gag, the deliberate violation,
a multiple *of their standing height* as the column states it —
and where it authors none, the environment's perspective derives
the multiple from where the subject stands. The derivation reads
the environment the panel names, and stands only where that
environment states a depth scale; a panel in no environment, or
in one that states none, draws its placements at exactly the
sizes their heights and authored scales state. The depth reading
t runs from 0 at the background limit to 1 at the foreground
limit: where the placement states where it stands down the frame
and the environment states its horizon, the reading is the
ground plane's — the horizon the far limit, the frame's bottom
the near one, t the share of that span the placement has
crossed; where either is absent, the named plane is the reading
(foreground 1, midground ½, background 0, a blank depth reading
as the type's declared default, midground). Shrink across depth
is multiplicative, so the derived multiple crosses from 1 at the
foreground to the depth scale at the background geometrically —
depth_scale^(1−t) — and the midground keeps the square root of
the depth scale, the perspective midpoint. The composition
speaks the derived size the way it speaks an authored one, the
share of the frame taken up, with the multiple beside it where
it moves — an authored multiple bare, a derived one attributed
("by the place's depth"), so the packet's reader can tell the
author's dial from the derivation's — and the panel's scale
relation reads the sizes as drawn, derived where derived. The
derivation lives in `style/panels.py` (`derived_factor`), beside
the words it feeds; the scene check already stands behind the
perspective data's ranges, so it reads data that has been judged.

## Delivery

Scene content reaches the game through the export contract
(docs/EXPORT.md) the way all content does, and this design asks the
contract for **no changes**:

- A scene is a subject, so it exports as a subject document under its
  type, and appears in the index and `data.json` like any other. Its
  script, beats, panels and variant sets are section data — and the
  contract's version rules already name new content inside a section's
  data a *compatible* change, because sections are the type's own
  business, carried verbatim in the subject document. `data.json`
  itself carries no section data: a scene stands there as a subject
  row like any other, and its decisions join the decision-name index
  (decision and option ids only, keyed by the scene's `type/id` —
  see dialogue-choices.md, Delivery) so a `picked` leaf naming the
  scene resolves in the one document a condition checker loads.
  Dialogue keys ride inside the script
  section as data; the game's localization layer resolves them, the
  same as any dialog line's key today (the export already lifts a
  dialog section's lines to the top level; whether scene scripts earn
  a lifted key of their own is a reader-convenience question for when
  the first game reader is written, and a new lifted key is likewise
  a compatible change if it ever happens).
- Panel pictures are art files, and art lives beside the subject's
  art, not in the export tree — the contract says so for engine
  resources generally, and panels follow the same rule. The subject
  document names the panels; the files sit where a subject's pictures
  sit.
- A character-slot panel exports its layers and slot placement the
  same way: the placement data is section data, the layer files are
  art files.

So delivery is an expectation, stated here so the game side can plan
on it: when the setup below is built, a complete export carries
everything a game needs to play a custom story scene — script, panel
art, dialogue keys, variant sets — with no contract version bump and
no scene-specific export code path.

## The setup sequence

Ordered smallest-first. The first item alone makes scenes authorable;
each later item adds art capability, and none of them blocks the game
from writing scenes against the record shape from day one.

1. **`story-scene-type`** — the record half. A starter type for story
   scenes: details (with plays-once, skippable, trigger key), cast
   links, the script's beat table, the panel table (description,
   cast, framing — including the character-framing vocabulary above),
   and variant sets as data. No generation: this is type and field
   machinery that already exists, arranged. The studio forms, marks
   and store come free with being a type.
2. **`scene-panel-art`** — the art half. The panels step makes one
   picture per panel row: the row's description as the prompt's core,
   the type's cinematic size, the type's replace-mode style lock, and
   the ordinary generate/edit/tune/review actions per panel, each
   panel approved on its own. (Today a step's actions generate for the
   step as a whole; a picture per table row is the real build here,
   and it is deliberately the second item, not hidden inside the
   first.) Needs a real card to confirm, like every generative step.
3. **`scene-cast-consistency`** — panels take their cast subjects'
   approved pictures as reference inputs. Depends on `reference-tools`
   landing first; until it does, item 2's reviewed-consistency is the
   standing practice and this item waits, honestly labelled.
4. **`scene-character-slot`** — the layered-panel convention: a panel
   may be authored as layers with a named character slot and mask,
   exported with placement data for the game's runtime composite.
   Small, because the layer/placement shapes already exist elsewhere
   (paper-doll, cutout rig); mostly a convention, its export shape,
   and a check that a slot panel carries what the game needs.

What waits, on purpose: branching dialogue trees are the dialogue
system's own integration work — scenes bind to them by key whenever
they land, before or after any of the above, and no scene item waits
on them. Variant *selection* logic is the game's. Nothing in this
sequence waits on the paperdoll system: the recommended framing
grammar needs nothing at runtime, and the slot item needs only the
panel-side convention — the game fills slots with whatever character
render it has.

## What needs no DepthDriver work

Stated plainly, so nobody builds it twice: in-engine rendered
cinematics (no setup at all); scene playback, timing, skipping and
trigger evaluation (game code); choosing which variant plays (game
code); writing or translating dialogue lines (the dialogue system and
the localization layer); and the game-side reader that plays a scene
from an export (the game's, against the contract as it stands).

## Open questions, left for Vira

- The type's working name (`story-scene`) and whether story scenes
  ship as a starter type every game gets, or a type a game adds when
  it first needs one. The design assumes a starter type; the cost of
  guessing wrong is low either way.
- Whether a scene's script may name sound and music cues the way the
  npc dialog step names sounds today, or whether scene audio stays
  entirely game-side. **Settled (issue #2543): the script may name
  them.** The layout is the declaration/placement split every
  sibling feature on this type uses: the sounds brick stands on
  the panels step with the `sound` action — the npc dialog step's
  exact form — declaring each cue by name with its class,
  description and recorded standing, and a `cues` column on the
  beats table places declared cues on beats, one name per line,
  mirroring `lines`. The film compile resolves each panel's
  beat-named cues against the declared table and carries them on
  the segment as data, beside its lines; a cue name the scene does
  not declare is named in the plan's notes, never silently
  dropped, and `dd check` judges an undeclared name and a cue name
  declared twice. A declared cue no beat names is not a problem —
  it is game-side data, and the export already carries any
  section's sounds into the contract's `audio`. Game-side playback
  stays the game's, as the boundary above rules; what changed is
  that the cues are authored DepthDriver data, so a film made from
  a scene no longer inherits silence by default.
- How much framing vocabulary a panel row needs beyond anonymous /
  slot (named shot sizes are in the panel table as authored words
  either way; a fixed option list is a build-time choice for
  `story-scene-type`).

## Confirmation still needed

Design-level only, until the items are built: the first real scene
made end-to-end — script authored as a scene subject, panels generated
at cinematic size under a replace-mode lock, a fixed cast member held
consistent across them, and the exported scene played by the game —
is the confirmation the whole design stands or falls on, and it
belongs to the items above, not to this note.
