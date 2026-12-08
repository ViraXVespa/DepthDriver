# Authored dialogue choice points

The design for player choice in authored dialogue: how a conversation
declares the points where the player is offered options and picks
one, what identity a pick carries so conditions can test it, and
where the line sits between what DepthDriver authors and what the
game does with a pick. This extends the landed dialogue model in
[interaction-history.md](interaction-history.md), which settled how
lines are gated by conditions; this settles what that model
deliberately left out. The build pieces are carried by the spec
items `dialogue-choice-points` and `choice-pick-conditions`.

Where this comes from: the landed model authors lines whose
eligibility is a `when` key. That covers *which lines may play*. It
has no representation for an authored player choice — a point in a
conversation where the player is presented options and picks one.
Nothing declared that a choice point exists, what its options are,
in what order, under what eligibility, or what identity a pick
carries. The first game to build branching dialogue on the landed
model worked around the gap: picks are recorded as game-side facts
and conditions test them through a game-key family the game invented
for the purpose (`chose:<choice-id>`). The facts and the evaluation
are correctly game-side — but the choice *points* are authored
content (which options exist, their text, their order, their
eligibility), and authored content is DepthDriver's half of the
boundary interaction-history itself draws: "DepthDriver authors the
vocabulary and the requirements." This design gives that content an
authored home. It is a design only — no type change, table,
validator or export code is built by this note.

## The boundary, first

The split is the one interaction-history already runs on, applied
to choices:

- **DepthDriver authors the choice points.** Which choice points a
  conversation has, what options each offers, in what order, and
  under what eligibility — written once, reviewed, validated,
  exported.
- **The game owns the pick and everything around it.** Presenting
  the options, taking the player's pick, recording it (in the same
  save-side store that holds its interaction log and flag values),
  and evaluating every condition that tests it. DepthDriver holds
  no pick, grows no evaluator, and bakes nothing into generated
  files: the export carries the definitions, and the game's own
  systems walk them.

## Where a choice point is authored

A choice point is authored **with the dialog lines it belongs to**:
two tables on the dialog step, beside the `lines` table the npc
type already declares. Two flat tables, not one nested one — the
table machinery's columns are flat, and the shape has a shipped
precedent in the building type's `views` and `entries` tables (two
flat tables on one step, the second naming rows of the first,
cross-validated).

**`choices`** — one row per choice point:

| Column | Holds |
|---|---|
| `id` | the choice point's id, unique in the subject's dialog |
| `after` | optional: the id of the line this choice is offered right after |
| `when` | optional: a condition key for the choice point as a whole |

**`options`** — one row per option:

| Column | Holds |
|---|---|
| `choice` | the id of the choice point this option belongs to |
| `id` | the option's id, unique within its choice point |
| `when` | optional: a condition key for this option |

```yaml
choices:
- {id: join-the-guild, after: pitch, when: guild-recruiting}
options:
- {choice: join-the-guild, id: yes}
- {choice: join-the-guild, id: not-yet}
- {choice: join-the-guild, id: never, when: heard-the-rumour}
```

The details that make this the shape, and not another:

- **Order is row order.** The options of one choice point present
  in the order their rows appear in the `options` table. There is
  no order column to keep in sync with the rows themselves.
- **`after` is an anchor, not a script position.** Dialog lines are
  a pool the game selects from by eligibility, not a fixed script,
  so a choice point does not have a line *number*. Anchoring to a
  line id says the one thing that is always true: when that line
  has just played, this choice is what comes next. A choice point
  with no `after` stands on its own `when` — the game offers it
  when its conversation reaches a decision and the key holds. How
  lines after a pick are reached needs no new machinery: they are
  ordinary lines whose `when` tests the pick (see below), and a
  further choice point can anchor to one of those lines, so choices
  chain through the lines between them.
- **`when` resolves exactly as a line's `when` does.** The key
  names a defined condition or stays the game's own, by the
  resolution rule interaction-history settled. A choice point's
  `when` gates the whole point; an option's `when` gates that
  option — an option whose key does not hold is not offered, and a
  choice point left with fewer eligible options than it was
  authored with is the game's presentation business (down to one,
  or none: the game decides what a conversation does then, the way
  it already decides for a line pool that comes up empty).
- **An option carries no text.** Its words are resolved by key at
  runtime, like a line's — and, like a line's, the key is *derived,
  never authored*. A line's record holds its line id; the game's
  localization junction derives the text key from it. An option's
  text key is derived the same way, from the choice id and the
  option id. Authoring a separate text key per option would put a
  second, driftable copy of the identity into the record — the
  exact fault the sibling label fix below removes from the lines
  table. So the option row is id and eligibility, and nothing else.
- **A choice point has at least two options.** One option is not a
  choice; it is a line with a `when`. Authoring fewer than two is
  refused (validation, below). Runtime eligibility narrowing the
  offered set below two is not an authoring fault and is not
  refused anywhere — it is the game's moment, not the record's.

The tables are declared on the npc type's dialog step, where dialog
lives today. They are part of the dialog facet's shape the way
`lines` is: a type that declares a dialog facet declares these
tables with it, and gets the same validation. No new type, no new
facet kind, no new field machinery — two tables arranged on a step
that already exists.

## What a pick is called

A pick needs an identity conditions can test *as authored content*
— something DepthDriver can validate the way it validates a flag
reference or a history check. Two routes were considered:

1. **Bless the game's key family.** Declare `chose:<choice-id>` a
   recognised game-key convention and leave picks as `{key: …}`
   leaves. This costs nothing to build, and it fails the purpose:
   a key is, by the landed resolution rule, a name DepthDriver
   "records and does not examine". A blessed-but-unexamined family
   cannot be validated — a misspelled choice id inside a key is
   indistinguishable from a legitimate game key, so the fault the
   audit found (authored content with no validatable identity)
   stays, with a blessing on it. It would also freeze a string
   convention into every game's conditions, where the tree's other
   leaves are structured references a checker can walk.
2. **A first-class leaf.** Picks join the condition tree as their
   own node, beside flag, history and key:

   ```yaml
   conditions:
   - id: joined-the-guild
     chose: {subject: npc/mara, choice: join-the-guild, option: yes}
   ```

   The leaf names the subject whose dialog holds the choice point
   (a `type/id` reference, the way a history leaf names its ends),
   the choice id, and the option id. It holds when the game's
   records say the player picked that option at that point.

The design takes **the first-class leaf**. It is the same treatment
the landed model gave the other two kinds of authored story
vocabulary — flags got a catalog and a leaf, interaction kinds got
a declaration and a leaf — and for the same reason: what is
authored can be checked. `dd check` validates every reference the
leaf makes (below), so a condition that tests a pick of an option
that does not exist fails at authoring time, in the check, instead
of silently never holding in a player's save.

Two consequences, both deliberate:

- **A `when` tests a pick by naming a condition**, never by an
  inline tree — content names conditions by key, as it already does
  for flags and history. Testing a pick from a line, an option or
  a choice point is: define the condition, name it in the `when`.
  The composition story stays one layer deep everywhere.
- **The leaf names one option.** "The player picked *something* at
  this point" is an `any` over the point's options — the tree
  already has the combinator, so the leaf does not grow a wildcard.
  "The choice was offered" is not a pick at all; whether the game
  records offers is its own business, testable through its own keys
  if it does.

**The interim mechanism is untouched.** A game that already tests
picks through `{key: chose:…}` leaves keeps doing so, unchanged,
forever — key leaves are not examined and this design examines
nothing about them. Nothing game-side has to move. When the build
lands, authored conversations can take the validatable route at
whatever pace the game chooses; the migration is an authoring
choice per condition, not a switchover.

## What stays game-side

Stated plainly, so nobody builds it twice: presenting the options
(how they are shown, how ineligible ones are hidden or greyed, what
happens when eligibility narrows the set); taking the pick;
recording it, in the game's own store beside its interaction log;
evaluating the `chose` leaf and every other condition at runtime;
all playback and conversation flow. DepthDriver never stores a
pick, never knows what a playthrough chose, and grows no evaluator
— not at export, not anywhere, the same refusal interaction-history
made for conditions generally.

Story scenes bind to choices the way they already bind to dialogue:
a beat names dialogue keys, and where a scene's branch begins, the
beat names the dialogue that carries it. Choice points live with
the dialogue, not in the scene record — the scene model is
untouched, and no scene item waits on this one.

## Delivery

Choice content reaches the game through the export contract
([docs/EXPORT.md](../EXPORT.md)) under its compatible-change rules,
and this design asks the contract for **no version bump**:

- **Choice points ride the subject documents as section data.** The
  `choices` and `options` tables are data of the dialog section,
  carried verbatim in `data.json` and in the per-subject documents,
  the way all section data is — sections are the type's own
  business and may grow new keys without a bump. The lifted `dialog`
  key stays what it is (the `lines` list): changing its shape would
  be a breaking change, and no lift is needed for a reader to reach
  the tables through the section. Whether the choice tables later
  earn a lifted key of their own is a reader-convenience question
  for when the first game reader is written — the same position
  story-scenes took on scene scripts — and a new lifted key is
  likewise a compatible change if it ever happens.
- **The `chose` leaf rides inside exported condition trees** in
  `data.json`'s top-level `conditions`, as authored. The tree data
  gains a node shape; the data-export schema's node union widens
  additively to admit it in the build item. The schema is
  DepthDriver's own and a published version's meaning does not
  change: a tree without a `chose` leaf means exactly what it meant
  before.
- Editing a subject's choice tables, or a condition that uses the
  leaf, makes `data.json` stale until re-export, like any other
  data change, and `dd check` says so.

## Validation

`dd check` is DepthDriver's half of the bargain, in plain words.
For the authored tables, on every subject that declares them:

- a choice id used twice in one subject's dialog;
- an option id used twice within one choice point (the same option
  id under *different* choice points is fine — identity is the
  pair);
- an option row naming a choice point the same subject does not
  declare;
- a choice point with fewer than two option rows;
- an `after` naming a line id the same subject does not declare;
- an empty or malformed id (ids feed the derived text keys, so an
  id the junction cannot carry is an authoring fault, named as
  such).

For the `chose` leaf, wherever a condition uses it: the subject
exists, its dialog declares the named choice id, and the option id
is among that choice point's options. The leaf obeys the tree's
standing rules — a node is one shape only, conditions do not build
on other conditions — with no exceptions carved out for it.

Two honest limits, stated so nobody expects them later:

- **`when` keys are not validated, here as everywhere.** A key that
  matches no defined condition is the game's own by the resolution
  rule, and DepthDriver cannot tell a game's key from a misspelled
  condition id. That is precisely why picks needed a leaf instead
  of a blessed key family: the leaf is the part that *can* be
  checked.
- **Text is not validated.** An option's derived text key having a
  translation is the localization layer's business, the same as a
  line's; DepthDriver validates that the id the key derives *from*
  is present and well-formed, and no more.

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

Ordered smallest-first. The first item alone makes choice points
authorable and exportable; the second makes picks testable as
authored content.

1. **`dialogue-choice-points`** (issue #313) — the record half. The
   `choices` and `options` tables on the npc type's dialog step,
   carried by the existing table machinery through the store, the
   studio forms and the export, with `dd check` validation of the
   authored shape (the table half of the validation list above).
   No GPU, no runtime.
2. **`choice-pick-conditions`** (issue #314) — the `chose` leaf in
   progression conditions: the loader and validator take the new
   node, `dd check` validates its references against authored
   dialog data, the exported condition schema widens additively,
   and the read surfaces (`dd data conditions`, the MCP
   `conditions` tool) carry it as authored. Follows item 1, whose
   authored tables are what its references point at.

What waits, on purpose: any studio presentation of a conversation
as a tree or graph (the tables are the authoring surface; a view is
a studio question for when branching content exists to look at);
per-option extras beyond id and eligibility (see open questions);
and the game's own move from its interim key family to the leaf,
which is the game's pace, not a DepthDriver item.

## Open questions, left for Vira

- **Per-option extras.** The option row is deliberately minimal —
  id and an optional `when`. Games often want more on an option: a
  note that it is a skill check, a hint of consequence, an icon.
  Adding a column later is a compatible change, so this design does
  not presume any — but if a known want exists now, naming it early
  is cheaper than retrofitting it across authored content.
- **Scene-native choices.** A choice point lives with an npc's
  dialog. A story scene whose beat *is* a choice — the player picks
  over a panel — currently reaches the choice through the dialogue
  the beat names. Whether scenes should declare choice points of
  their own is left open; the dialogue route works, and the scene
  record stays untouched until a real scene needs more.
- **The names.** `choices` / `options` for the tables and `chose`
  for the leaf are working names in the landed vocabulary's idiom
  (the leaf is named for the game's existing `chose:` family, so
  the concept keeps one word in both routes). If a different word
  reads better, renaming before the build is free; after it, it is
  a migration.

## Confirmation still needed

Design-level only, until the items are built: the first real
branching conversation made end-to-end — choice points authored on
an npc's dialog step, exported, presented and picked by the game,
with a later line gated on the pick through a named condition using
the `chose` leaf — is the confirmation the whole design stands or
falls on, and it belongs to the items above, not to this note.
