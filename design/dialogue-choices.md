# Authored dialogue decisions

Status: current plan

The design for player decisions in authored dialogue: how a
conversation declares the points where the player is offered options
and picks one, what identity a taken option carries so conditions
can test it, and where the line sits between what DepthDriver
authors and what the game does with it. This extends the landed
dialogue model in [interaction-history.md](interaction-history.md),
which settled how lines are gated by conditions; this settles what
that model deliberately left out. The build pieces are carried by
the spec items `dialogue-choice-points` and
`choice-pick-conditions` (the item ids name the feature area and
predate the vocabulary settled below).

**The vocabulary** (settled by Vira, 2026-12-07, and applied
throughout this document, the catalog, the studio and the export):

- a **decision** is a point in a conversation where the player
  decides — the `decisions` table;
- an **option** is one offered alternative at a decision — the
  `options` table;
- **picked** is the condition leaf that tests what the player took:
  `{picked: {subject, decision, option}}`.

One term per concept, three distinct roots. An earlier draft of
this design used a different triple; Vira's settlement retired it
because two of its words were synonyms and the third was nearly the
same word as one of them. The game's own interim key family for
recording what was picked (`chose:<choice-id>`, below) keeps its
spelling — it is the game's vocabulary, not DepthDriver's, and the
visible difference between the game's interim keys and DepthDriver's
authored `picked` leaf is useful, not a drift to repair.

Where this comes from: the landed model authors lines whose
eligibility is a `when` key. That covers *which lines may play*. It
has no representation for an authored player decision — a point in a
conversation where the player is presented options and picks one.
Nothing declared that a decision exists, what its options are, in
what order, under what eligibility, or what identity a taken option
carries. The first game to build branching dialogue on the landed
model worked around the gap: what was picked is recorded as
game-side facts and conditions test them through a game-key family
the game invented for the purpose (`chose:<choice-id>`). The facts
and the evaluation are correctly game-side — but the decision
*points* are authored content (which options exist, their text,
their order, their eligibility), and authored content is
DepthDriver's half of the boundary interaction-history itself
draws: "DepthDriver authors the vocabulary and the requirements."
This design gives that content an authored home. It was written as
a design only; the first build item has since landed with an
amendment, recorded where it belongs below (per-option extras).

## The boundary, first

The split is the one interaction-history already runs on, applied
to decisions:

- **DepthDriver authors the decisions.** Which decisions a
  conversation has, what options each offers, in what order, and
  under what eligibility — written once, reviewed, validated,
  exported.
- **The game owns the taking and everything around it.** Presenting
  the options, taking the player's pick, recording it (in the same
  save-side store that holds its interaction log and flag values),
  and evaluating every condition that tests it. DepthDriver holds
  no record of what was picked, grows no evaluator, and bakes
  nothing into generated files: the export carries the definitions,
  and the game's own systems walk them.

## Where a decision is authored

A decision is authored **with the dialog lines it belongs to**: two
tables on the dialog step, beside the `lines` table the npc type
already declares. Two flat tables, not one nested one — the table
machinery's columns are flat, and the shape has a shipped precedent
in the building type's `views` and `entries` tables (two flat
tables on one step, the second naming rows of the first,
cross-validated).

**`decisions`** — one row per decision:

| Column | Holds |
|---|---|
| `id` | the decision's id, unique in the subject's dialog |
| `after` | optional: the id of the line this decision is offered right after |
| `when` | optional: a condition key for the decision as a whole |

**`options`** — one row per option:

| Column | Holds |
|---|---|
| `decision` | the id of the decision this option belongs to |
| `id` | the option's id, unique within its decision |
| `when` | optional: a condition key for this option |
| `check` | optional: a skill check marker (the extras amendment, below) |
| `consequence` | optional: a consequence tag (below) |
| `icon` | optional: a UI subject whose picture shows beside the option (below) |

```yaml
decisions:
- {id: join-the-guild, after: pitch, when: guild-recruiting}
options:
- {decision: join-the-guild, id: yes}
- {decision: join-the-guild, id: not-yet}
- {decision: join-the-guild, id: never, when: heard-the-rumour}
```

The details that make this the shape, and not another:

- **Order is row order.** The options of one decision present in
  the order their rows appear in the `options` table. There is no
  order column to keep in sync with the rows themselves.
- **`after` is an anchor, not a script position.** Dialog lines are
  a pool the game selects from by eligibility, not a fixed script,
  so a decision does not have a line *number*. Anchoring to a line
  id says the one thing that is always true: when that line has
  just played, this decision is what comes next. A decision with no
  `after` stands on its own `when` — the game offers it when its
  conversation reaches a decision and the key holds. How lines
  after a taken option are reached needs no new machinery: they are
  ordinary lines whose `when` tests what was picked (see below),
  and a further decision can anchor to one of those lines, so
  decisions chain through the lines between them.
- **`when` resolves exactly as a line's `when` does.** The key
  names a defined condition or stays the game's own, by the
  resolution rule interaction-history settled. A decision's `when`
  gates the whole point; an option's `when` gates that option — an
  option whose key does not hold is not offered, and a decision
  left with fewer eligible options than it was authored with is the
  game's presentation business (down to one, or none: the game
  decides what a conversation does then, the way it already
  decides for a line pool that comes up empty).
- **An option carries no text.** Its words are resolved by key at
  runtime, like a line's — and, like a line's, the key is *derived,
  never authored*. A line's record holds its line id; the game's
  localization junction derives the text key from it. An option's
  text key is derived the same way, from the decision id and the
  option id. Authoring a separate text key per option would put a
  second, driftable copy of the identity into the record — the
  exact fault the sibling label fix below removes from the lines
  table. So the option row is id and eligibility, and nothing else
  the player reads. **Superseded in part (2026-12-08):** the key
  half stands — derived, never authored. The words half does not:
  an option's wording is authored on its row and exported with it,
  per the "option wording" amendment below. The derived key had no
  lawful source for its words on the game side; that gap, not the
  derivation, is what the amendment repairs.
- **A decision has at least two options.** One option is not a
  decision; it is a line with a `when`. Authoring fewer than two is
  refused (validation, below). Runtime eligibility narrowing the
  offered set below two is not an authoring fault and is not
  refused anywhere — it is the game's moment, not the record's.

The tables are declared on the npc type's dialog step, where dialog
lives today. They are part of the dialog's shape the way `lines`
is: a type that declares a dialog declares these tables with it,
and gets the same validation. No new type, no new facet kind, no
new field machinery — two tables arranged on a step that already
exists.

## Amendment: per-option extras

Vira's answer to this design's first open question (2026-12-07):
"Probably. Set up anything you think we'll need." The first build
therefore carries three optional columns on an option, settled
minimally and generically here. All three are optional; an option
with none of them is the plain case the design above describes.

- **`check` — a skill check marker.** A small group of two fields:
  `what` (what is checked — a name the game knows: a skill, an
  attribute, whatever the game's own vocabulary calls the thing)
  and `threshold` (a number). Both are authored data the game
  interprets: DepthDriver records that this option is a check of
  that name at that threshold, and the game does the checking. The
  shape is all DepthDriver validates — the marker names both
  fields, and the threshold is a number. What `what` refers to is
  the game's vocabulary, exactly as a `when` key is, and is not
  validated (see the limits below).
- **`consequence` — a consequence tag.** A short authored id the
  game maps to a UI treatment — how a weighty option is shown. It
  is a name, not prose: the option's words still come from its
  derived text key, and no text for the player is authored here.
  DepthDriver validates the tag's shape (it is an id, like the
  other ids here); what treatment a tag maps to lives in the game,
  and DepthDriver holds no registry of treatments to check it
  against.
- **`icon` — an icon reference.** The id of a `ui` subject whose
  picture shows beside the option. An adopted glyph set's marks are
  UI subjects (the glyphs work made them so), so a glyph names here
  exactly the way any UI subject does — one reference shape for
  both. DepthDriver validates that the named subject exists and is
  a UI subject, because that reference lives in the store. Whether
  the subject's picture suits the option is a person's call at
  review, not a check.

## Amendment: option wording

The build's first real use found the hole in the "no text" rule
above (the hub's string-ingest work on the first game, game PR #97; issue #432).
The rule's reasoning was sound as far as it went — the text *key*
is derived, never authored, and that half stands unchanged. What
it missed is where the words themselves live. A game derives an
option's string key as `subject.<id>.dialog.<decision>.<option>`
and takes its `subject.*` strings from DepthDriver's export only —
hand-authoring them is refused on the game side, mechanically. A
line's words have a lawful source under that rule: the `text`
column on its row, exported with the dialog. An option's words had
none: the derived key existed, and nothing in the export could
ever be filed under it. The first real decision dialogue hit the
wall exactly there.

So the option row gains the column a line row always had: an
optional **`text`** — the option's words, authored in the record
like a line's. The key is still derived from the decision and
option ids and is still never authored; what changed is that the
wording the key names is authored content in DepthDriver,
exported on the option row exactly as authored, like the rest of
the dialog section. The game's ingest files it under the derived
key; no game-side exception to the never-hand-author rule is
created, and the export contract does not move — section data is
the type's own business and grows the key compatibly. An option
with no wording authored yet is the plain case while content is
being written: the field is optional, and whether every option
carries wording is the localization layer's business, as it is
for a line. What `dd check` judges is the shape: wording that is
not words (a number, a list) is refused in plain words, beside the
extras' shapes. Scene options carry the same column — the scene
tables are the dialog tables' shape, and this amendment is part
of that shape.

## What a taken option is called

What was picked needs an identity conditions can test *as authored
content* — something DepthDriver can validate the way it validates
a flag reference or a history check. Two routes were considered:

1. **Bless the game's key family.** Declare `chose:<choice-id>` a
   recognised game-key convention and leave what was picked as
   `{key: …}` leaves. This costs nothing to build, and it fails the
   purpose: a key is, by the landed resolution rule, a name
   DepthDriver "records and does not examine". A blessed-but-
   unexamined family cannot be validated — a misspelled decision id
   inside a key is indistinguishable from a legitimate game key, so
   the fault the audit found (authored content with no validatable
   identity) stays, with a blessing on it. It would also freeze a
   string convention into every game's conditions, where the tree's
   other leaves are structured references a checker can walk.
2. **A first-class leaf.** What was picked joins the condition tree
   as its own node, beside flag, history and key:

   ```yaml
   conditions:
   - id: joined-the-guild
     picked: {subject: npc/mara, decision: join-the-guild, option: yes}
   ```

   The leaf names the subject whose dialog holds the decision (a
   `type/id` reference, the way a history leaf names its ends), the
   decision id, and the option id. It holds when the game's records
   say the player picked that option at that decision.

The design takes **the first-class leaf**. It is the same treatment
the landed model gave the other two kinds of authored story
vocabulary — flags got a catalog and a leaf, interaction kinds got
a declaration and a leaf — and for the same reason: what is
authored can be checked. `dd check` validates every reference the
leaf makes (below), so a condition that tests an option that does
not exist fails at authoring time, in the check, instead of
silently never holding in a player's save.

Two consequences, both deliberate:

- **A `when` tests what was picked by naming a condition**, never
  by an inline tree — content names conditions by key, as it
  already does for flags and history. Testing a taken option from a
  line, an option or a decision is: define the condition, name it
  in the `when`. The composition story stays one layer deep
  everywhere.
- **The leaf names one option.** "The player picked *something* at
  this decision" is an `any` over the decision's options — the tree
  already has the combinator, so the leaf does not grow a wildcard.
  "The decision was offered" is not a taken option at all; whether
  the game records offers is its own business, testable through its
  own keys if it does.

**The interim mechanism is untouched.** A game that already tests
what was picked through `{key: chose:…}` leaves keeps doing so,
unchanged, forever — key leaves are not examined and this design
examines nothing about them. Nothing game-side has to move. When
the build lands, authored conversations can take the validatable
route at whatever pace the game chooses; the migration is an
authoring decision per condition, not a switchover.

## What stays game-side

Stated plainly, so nobody builds it twice: presenting the options
(how they are shown, how ineligible ones are hidden or greyed, what
happens when eligibility narrows the set); taking the pick;
recording it, in the game's own store beside its interaction log;
evaluating the `picked` leaf and every other condition at runtime;
all playback and conversation flow. DepthDriver never stores what
was picked, never knows what a playthrough decided, and grows no
evaluator — not at export, not anywhere, the same refusal
interaction-history made for conditions generally.

Story scenes bind to decisions the way they already bind to
dialogue: a beat names dialogue keys, and where a scene's branch
begins, the beat names the dialogue that carries it. That route
stands — and it is no longer the only one. Vira settled that
scenes get decision points of their own, native to the scene
record; the section after this one is that design, and it leaves
the dialogue route exactly as usable as it is today.

## Decisions in story scenes

Settled by Vira (2026-12-07): a story scene gets decision points
of its own. Until now a scene whose script branches reached the
branch through the dialogue a beat names — the decision lived on
an npc's dialog, and the scene pointed at it. That works, and it
stays working. What it cannot say is the thing a scene sometimes
is: a beat where the player decides *over the panel*, as part of
the scene's own script, with no conversation underneath it. This
section gives that beat an authored home, in the scene record,
using the machinery above without growing a second dialect of it.

**Where the tables live.** On the story-scene type's **script
step, beside the beats table** — the direct parallel of the rule
above: decisions live with the lines they belong to, so scene
decisions live with the script they interrupt. The two tables are
the dialog tables' shape, unchanged: a `decisions` table and an
`options` table, the options carrying the same columns as dialog
options — `decision`, `id`, `when`, and the extras (`check`,
`consequence`, `icon`) in their settled shapes, judged the same
way. A scene option's words are resolved by key at runtime like a
dialog option's: the text key is *derived, never authored*, from
the scene's id, the decision id and the option id — the same
derivation rule, with the scene standing in the subject position.
The wording itself rides the option's `text` column, as a dialog
option's does (the "option wording" amendment above).

The one column that differs is the dialog decision's `after`, and
it differs because the containers differ. Dialog lines are a pool
the game selects from by eligibility, so a dialog decision needs
an anchor: the line it is offered right after. A scene's script is
*ordered* — the beats are the sequence — so a scene decision
needs no anchor column. Its position is a beat.

**The beat is the decision point.** The beats table gains a
`decision` column: a beat that names a decision **is** that
decision point. When playback reaches the beat and the decision's
own `when` holds, the decision is offered over the beat's panel —
the panel column works as it does for any beat, a blank panel
holding the picture from the beat before. A beat that names a
decision speaks no lines of its own: its content is its options,
and the speaker and player columns do not apply to it. Its
`variant` column works as any beat's does, so a decision can
belong to one variant of a scene, and a decision shared by every
version is carried by a beat that plays in every version.

**What an option means when the script resumes.** The script
continues at the next beat. There is no jump, and an option
carries no target: beats have no ids to name, and a resume column
would grow a second flow language beside `when`. Instead the
beats table gains the column every other content row already
carries — a **`when`** of its own. A branch in a scene is a run of
beats whose `when` names a condition that tests what was picked,
composed exactly as a line's is: content names a condition by key,
one layer deep, and the condition uses the `picked` leaf. The
game skips a beat whose key does not hold — the scene analogue of
a gated line not playing — so the beats of the untaken branch
simply never appear, and the script rejoins where the branches'
beats end. Eligibility narrowing is the game's presentation
business here as in dialogue, down to a decision whose eligible
options run out entirely: the game passes the beat by and the
script continues, the way it already decides for a line pool that
comes up empty.

**`picked` names a scene exactly as it names a dialog.** The leaf
does not grow a second dialect. A scene decision is tested by the
same leaf, with the scene in the subject position:

```yaml
conditions:
- id: took-the-bread
  picked: {subject: story-scene/caught-at-the-bins, decision: caught, option: run}
```

The subject is a `type/id` reference, as it already is; what
changes is only where the named subject's decisions are declared
— the script section instead of the dialog section. The build
widens the one validator and the one decision index to judge the
tables wherever a record carries them, so `dd check` validates a
scene leaf's references with the same plain-words refusals as a
dialog leaf's. Game-side nothing moves at all: a pick is recorded
under the same identity — subject, decision, option — whichever
surface offered it, so the game's evaluator walks a scene pick
exactly as it walks a dialog pick, and a condition cannot tell
the difference. That is the point of one leaf: the identity of a
taken option does not depend on where the player was standing
when they took it.

**Validation.** The dialog tables' list applies to the scene
tables unchanged — one validator, both containers: duplicate
decision ids, duplicate option ids within a decision, an option
naming a decision the same record does not declare, a decision
with fewer than two options, malformed ids, the extras in their
settled shapes. The scene adds its own rules, all refused in
plain words:

- a beat naming a decision the scene does not declare;
- a decision no beat names — it would never be offered, so the
  authored point is dead on the record;
- a decision named by two beats — a decision is one point in the
  script; two beats naming it would leave which offering a pick
  belongs to ambiguous on the record itself;
- a beat that names a decision and also carries lines — the beat
  offers options; it does not also speak.

The honest limits carry over unchanged: `when` keys are not
validated, the extras' meanings are not validated, and whether a
scene option's derived text key has a translation is the
localization layer's business, as it is for a line.

**Delivery.** No new ask of the export contract, and no version
bump: the scene's `decisions` and `options` are data of the script
section, carried verbatim in the scene's subject document, the
way all section data is. `data.json` carries the tables' names
only — the decision-name index (issue #1911, under the Author's
2026-12-13 ruling): each authoring subject appears under its
`type/id` with its decision ids and their option ids, so a game
reading a `picked` leaf can confirm the named decision and
option exist in the one document it already loads. The full
tables never ride `data.json`. A `picked` leaf naming a scene
subject rides inside exported condition trees exactly as
authored; the node shape is the one the leaf's own build already
admitted.

**What stays game-side.** Presenting the options over the panel
(how they are shown, how ineligible ones are hidden or greyed);
taking the pick; recording it in the same save-side store that
holds dialog picks; skipping beats whose `when` fails; all
playback, timing and skipping of the scene itself; and evaluating
the `picked` leaf and every other condition at runtime.
DepthDriver authors the scene's decision points and validates
their references; it never knows what a playthrough picked in a
scene, the same as it never knows in a conversation.

**The build is one item** — `scene-decisions` (issue #331). The
tables machinery, the validator, the index and the leaf all
exist; the build is the story-scene type's two tables and the
beats table's two new columns, the validator and index widened
to the script section, and the tests that pin the scene rules
above. It follows this design, and nothing in it waits on further
machinery.

## Delivery

Decision content reaches the game through the export contract
([docs/EXPORT.md](../docs/EXPORT.md)) under its compatible-change rules,
and this design asks the contract for **no version bump**:

- **Decisions ride the subject documents as section data.** The
  `decisions` and `options` tables are data of the dialog section,
  carried verbatim in the per-subject documents, the way all
  section data is — sections are the type's own business and may
  grow new keys without a bump. What `data.json` carries is the
  decision-name index (issue #1911, under the Author's 2026-12-13
  ruling): a top-level `decisions` map, each authoring subject
  under its `type/id` with its decision ids and their option ids —
  names only, so a condition checker can confirm a `picked` target
  exists without opening subject files. The lifted `dialog` key
  stays what it is (the `lines` list): changing its shape would
  be a breaking change.
- **The `picked` leaf rides inside exported condition trees** in
  `data.json`'s top-level `conditions`, as authored. The tree data
  gains a node shape; the data-export schema's node union widens
  additively to admit it in the build item. The schema is
  DepthDriver's own and a published version's meaning does not
  change: a tree without a `picked` leaf means exactly what it
  meant before.
- Adding, removing or renaming a decision or an option changes
  the decision-name index `data.json` carries, so it makes
  `data.json` stale until re-export, like any other data change,
  and `dd check` says so — as does editing a condition that uses
  the leaf. Editing a table's text alone changes nothing in
  `data.json`; the text rides the subject document, which the
  subject export refreshes.

## Validation

`dd check` is DepthDriver's half of the bargain, in plain words.
For the authored tables, on every subject that declares them:

- a decision id used twice in one subject's dialog;
- an option id used twice within one decision (the same option id
  under *different* decisions is fine — identity is the pair);
- an option row naming a decision the same subject does not
  declare;
- a decision with fewer than two option rows;
- an `after` naming a line id the same subject does not declare;
- an empty or malformed id (ids feed the derived text keys, so an
  id the junction cannot carry is an authoring fault, named as
  such);
- an option's extras in their settled shapes: a skill check marker
  that does not name both what is checked and a numeric threshold;
  a consequence tag that is not a well-formed id; an icon naming no
  UI subject in the game;
- an option's wording, when written, that is not words — the shape
  is judged, never the sense (the "option wording" amendment).

For the `picked` leaf, wherever a condition uses it: the subject
exists, its dialog declares the named decision id, and the option
id is among that decision's options. The leaf obeys the tree's
standing rules — a node is one shape only, conditions do not build
on other conditions — with no exceptions carved out for it.

Honest limits, stated so nobody expects them later:

- **`when` keys are not validated, here as everywhere.** A key that
  matches no defined condition is the game's own by the resolution
  rule, and DepthDriver cannot tell a game's key from a misspelled
  condition id. That is precisely why what was picked needed a leaf
  instead of a blessed key family: the leaf is the part that *can*
  be checked.
- **Text is validated for shape only.** An option's wording, when
  written, must be words — that much `dd check` judges (the
  "option wording" amendment). Whether wording has been written
  for every option, and a translation existing for the derived
  key, is the localization layer's business, the same as a line's;
  DepthDriver validates that the id the key derives *from* is
  present and well-formed, and the wording's shape, and no more.
- **The extras' meanings are not validated.** What a skill check
  names is the game's vocabulary (like a `when` key), and what UI
  treatment a consequence tag maps to lives in the game —
  DepthDriver has no registry of either to check against. An icon
  is checked only for naming a UI subject that exists; whether its
  picture suits the option is a review judgement.

## The sibling fix: the line id label

Settled in the same change as this design, because it is the same
rule. The npc dialog `lines` table's first column was labelled
"Text key". The value is the line's **id** — the runtime treats it
as one, and the text key is derived from it by the game's junction
rule, never authored separately. A label that calls the id a key
teaches exactly the confusion the derived-key rule exists to
prevent. The column is renamed **"Line id"**, with help text saying
the text key is derived from the id and never written separately.
The column's `key` (the field name in the record) is unchanged —
records, exports and readers are untouched; only the label a person
sees moves. The label lived in exactly one place (the starter
template's npc type); games that already copied the template hold
their own copies and rename them or not, as theirs to edit.

## The setup sequence

Ordered smallest-first. The first item alone makes decisions
authorable and exportable; the second makes what was picked
testable as authored content.

1. **`dialogue-choice-points`** (issue #313) — the record half,
   **built**. The `decisions` and `options` tables on the npc
   type's dialog step (with the per-option extras of the amendment
   above), carried by the existing table machinery through the
   store, the studio forms and the export, with `dd check`
   validation of the authored shape (the table half of the
   validation list above). No GPU, no runtime.
2. **`choice-pick-conditions`** (issue #314) — the `picked` leaf in
   progression conditions, **built**. The loader and validator take
   the new node, `dd check` validates its references against
   authored dialog data, the exported condition schema widens
   additively, and the read surfaces (`dd data conditions`, the MCP
   `conditions` tool) carry it as authored. Follows item 1, whose
   authored tables are what its references point at.

What waits, on purpose: any studio presentation of a conversation
as a tree or graph (the tables are the authoring surface; a view is
a studio question for when branching content exists to look at);
and the game's own move from its interim key family to the leaf,
which is the game's pace, not a DepthDriver item.

## Open questions, and how they settled

- **Per-option extras.** The option row was deliberately minimal —
  id and an optional `when`. Games often want more on an option: a
  note that it is a skill check, a hint of consequence, an icon.
  **Settled by Vira (2026-12-07): set them up.** The three extras
  are built into item 1, in the shapes the amendment above settles.
- **Scene-native decisions.** A decision lives with an npc's
  dialog. A story scene whose beat *is* a decision — the player
  picks over a panel — currently reaches the decision through the
  dialogue the beat names. **Settled by Vira (2026-12-07): yes,
  scenes get their own** — filed as issue #318, design-first,
  sequenced behind both build items above. **Designed** in the
  "Decisions in story scenes" section above: the tables live on
  the scene's script step, the beat is the decision point, and
  the same `picked` leaf names a scene. The build is the spec
  item `scene-decisions` (issue #331). Until it lands the
  dialogue route works, and the scene record stays untouched.
- **The names.** **Settled by Vira (2026-12-07): decision /
  option / picked** — the vocabulary at the head of this document.
  One term per concept, three distinct roots, applied everywhere
  the feature is named: the catalog, the docs, the studio labels,
  the export keys.

## Confirmation still needed

Design-level only, until the items are built: the first real
branching conversation made end-to-end — decisions authored on an
npc's dialog step, exported, presented and picked by the game, with
a later line gated on what was picked through a named condition
using the `picked` leaf — is the confirmation the whole design
stands or falls on, and it belongs to the items above, not to this
note.
