# Interaction history and progression conditions

Status: current plan

The design for roadmap item `interaction-history`: how DepthDriver
authors what interactions subjects can have had, the game's global
progression flags, and compound conditions over both — and where the
line sits between what DepthDriver records and what the game does
with it. This settles the open questions listed in
[game-data.md](game-data.md) §3.8, which pointed here once the design
existed.

## The boundary, first

The split is the one the game data store already runs on (§3.7: a
field never has two editable copies), applied to story state:

- **DepthDriver authors the vocabulary and the requirements.** Which
  kinds of interaction can be recorded, which progression flags
  exist, and what a named condition requires — these are authored
  content, written once, reviewed, exported.
- **The game owns the facts and the evaluation.** Which interactions
  have actually happened in a playthrough, which flags are set and
  at what stage, and whether a condition holds right now — these are
  save-game state and runtime work. DepthDriver holds no playthrough
  state, grows no evaluator, and bakes nothing into generated files:
  the export carries the definitions, and the game's own systems
  walk them, the same boundary story scenes draw (a scene names a
  trigger key; the game owns what it means).

## Interactions: a vocabulary on the relation

An authored interaction is **a kind declared on a relation**. A
relation in `depthdriver/relations.yaml` may carry an `interactions`
list — the kinds of interaction that can be recorded on links of
that relation:

```yaml
- {id: knows, from: [npc, character], to: [npc, character], inverse: known_by,
   interactions: [met, talked, fought, gave_gift]}
```

Why on the relation: the other shapes §3.8 considered put the
vocabulary in the wrong place. Link props are values of one link (a
drop chance), not the set of things that can happen on every such
link. A facet on one subject cannot name the pair. A separate record
per interaction kind duplicates what the relation already declares —
which pairs of things can be linked at all. The relation is where a
game already says "these two kinds of thing are connected"; the
interactions are what can pass between them.

The running game keeps the log: entries in its save naming the
relation, the two subjects, the interaction kind, and whatever the
game counts (a tally, a time). DepthDriver never stores log entries.
A game that wants two subjects to *start* as old friends records
that in its own new-game setup, using the same vocabulary — the
vocabulary is the shared contract, the log is the game's.

## Progression flags: a catalog, not subjects

Global flags live in a second per-game catalog beside
`relations.yaml`: **`depthdriver/progression.yaml`**
(`dd.progression/1`). Two kinds of flag:

```yaml
schema: dd.progression/1
flags:
- {id: town-alarmed}
- id: main-quest
  stages: [started, guild-joined, first-delve, guild-master]
```

- A **plain flag** is a mark: set or not set in a save.
- A **stage flag** names its stages **in order**. A save holds the
  furthest stage reached; what reaching a stage means in play is the
  game's business, the order is the author's.

DepthDriver holds the definitions only. Flags are not subjects
(§3.8's question 3): they have no art, no steps, nothing to approve,
and making them subjects would scatter a short global list through
the subject store and its export. A catalog file is the weight
relations.yaml already established for game-global declarations.

## Compound conditions: named trees the game walks

A condition is a **named definition** in the same file:

```yaml
conditions:
- id: cellar-door-opens
  all:
  - {flag: main-quest, stage: guild-joined}
  - history: {rel: knows, interaction: talked, from: npc/mara, to: character/hero, times: 2}
  - any:
    - {key: cellar-unlocked-by-event}
    - not: {flag: town-alarmed}
```

Content names a condition the way it already names anything: a
dialog line's `when`, a story scene's `trigger`, is a **key**. The
resolution rule is the whole composition story:

> A key that matches a defined condition id means that condition.
> Any other key is the game's own, exactly as today — DepthDriver
> records it and does not examine it.

So existing content, and logic only the game can know, keep working
unchanged; authored conditions slot into the same keyholes, and a
condition can itself compose game keys (the `key` leaf below)
instead of sitting beside them.

One refinement, landed with issue #2121: the rule above leaves a
mistyped key silent — a `when` one letter from a defined condition
id names nothing the game was told about either, so the content can
never fire on the condition its author meant, and nothing says so.
`dd check` therefore names, as a **note** (never a problem — the key
stays legal, and a game's own keys stay unexamined), any content key
that sits one letter from a defined condition id, or differs from
one only in letter case: the content's home, the key as written, and
the condition it nearly names. Keys further than one letter from
every defined condition draw no note. Flags are not part of this: a
content key cannot name a flag (a flag is tested inside a tree,
never by key), so the conditions are the only registry a key can
miss against.

A condition is a tree. Each node is exactly one of:

| Node | Holds when |
|---|---|
| `{all: [node, …]}` | every child holds (at least one child) |
| `{any: [node, …]}` | at least one child holds (at least one child) |
| `{not: node}` | the child does not hold |
| `{flag: <id>}` | a plain flag is set |
| `{flag: <id>, stage: <stage>}` | a stage flag is at or past that stage |
| `{flag: <id>, at: <stage>}` | a stage flag is exactly at that stage |
| `{history: {rel, interaction, from, to, times?}}` | the game's log holds that interaction on that link at least `times` times (default 1) |
| `{picked: {subject, decision, option}}` | the game's records say the player picked that option at that decision on that subject's dialog (added by [dialogue-choices.md](dialogue-choices.md), which designs it) |
| `{key: <name>}` | the game resolves the named key, as keys work today |

`from` and `to` in a history leaf are `type/id` subject references,
and the link is the one as stored: the link the `from` record holds
to the `to` subject, under the named relation. "Character A's story
has reached these requirements" is written with these leaves —
history checks on A's links, and the flags A's storyline drives.
There is deliberately no per-subject story-state record in
DepthDriver: a subject's *current* state in a playthrough is save
data (the boundary above); what an author writes is the
*requirements*, which is what a condition is.

Two refusals keep the exported tree simple enough for any game
evaluator to walk:

- **Conditions do not build on other conditions.** A `key` leaf may
  not name a defined condition id. The exported tree is
  self-contained — no references to chase, no cycles possible.
- **A node is one shape only.** Unknown keys, a node with two
  shapes, an empty `all`/`any`, a `stage` on a plain flag — all
  refused in plain words when the game is checked, never carried
  silently into an export.

Validation is DepthDriver's half of the bargain: `dd check` checks
every condition in the file — every flag and stage it names exists,
every relation and interaction exists, every subject a history leaf
names exists and sits at the ends the relation declares (the
`from` subject's type among the relation's `from` types, likewise
`to`). A misspelled requirement fails at authoring time, in the
check, not in a player's save at runtime.

## How it reaches the game, and agents

- **Export.** `dd data export`'s document (`data.json`,
  `dd.data-export/1`) gains three top-level keys: `flags` and
  `conditions` (the definitions, as authored) and `relations` (the
  declared catalog, including each relation's `interactions`). This
  is a compatible change inside the contract's rules — new keys,
  readers ignore what they do not know — and it puts everything a
  condition evaluator needs in the one document the game already
  loads. The per-subject export is untouched: conditions ride inside
  the content that names them, as keys, the way they do today.
  Editing `progression.yaml` or `relations.yaml` makes `data.json`
  stale until re-export, like any other data change, and `dd check`
  says so.
- **Agents.** `dd data flags` and `dd data conditions` print the
  definitions (plain words, or `--json`), and the MCP server wraps
  the same reads as its `flags` and `conditions` tools. Authoring is
  editing the YAML file, as with `relations.yaml`; there is no CLI
  writer and the studio does not edit these catalogs, the same
  precedent relations set.

## What is deliberately not here

- **No runtime state in DepthDriver** — no log, no flag values, no
  "what has happened so far" preview (§3.8's question 2). If a
  studio preview is ever wanted, the game would hand DepthDriver a
  save snapshot to read; that is future work, not this design.
- **No evaluator in DepthDriver** — not at export, not anywhere.
  Baking conditions into generated files would freeze story logic
  at export time and split it from the save that gives it meaning.
- **No new type machinery** — dialog `when` and scene `trigger`
  keep their shapes; the story-scene record is untouched.
- **No authored seed history on links** — see above; the new-game
  setup is the game's, using the same vocabulary.
