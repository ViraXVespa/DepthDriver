# The game data store

Status: current plan

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

## 3.1 Goal

Everything about a game's things in one place: descriptions, lore, dialog, tags, typed relationships, and the
assets, so people (in the phone studio, in plain words) and agents (through `dd` and a JSON API) can go from an
idea to an implemented thing without hunting through code constants, `.po` files and design notes.

## 3.2 Where the reference game keeps this today (checked on its pipeline branch)

| Data | Where today | Form |
|---|---|---|
| Enemy ids and base stats | `scripts/data/balance/enemies.gd` (`IDS`, `defaults()`) | GDScript constants |
| Enemy drop chances | `scripts/data/balance/vars_combat.gd` (`enemy_gold_chance`, `enemy_orb_chance`, chest chances) | GDScript vars, global not per enemy |
| Enemy roles, variety rules | `design/enemies-roster.md`, `design/enemies-loot.md` | prose |
| Artifact sets and items | `scripts/data/catalog.gd` (`SETS`, `ARTS` with id and set) | GDScript constants |
| Item display names and descriptions | `scripts/data/locale/en.po` (`item.<id>.name`, `item.<id>.desc`, 48 `item.` keys) | gettext |
| Gear names | `scripts/data/item_names.gd` (name keys per slot and type) | GDScript |
| NPC dialog | a dialog data script (`LINES`, `ONCE` per NPC) pointing at `talk.<npc>.<nn>` keys in `en.po` (19 `talk.` keys) | GDScript + gettext |
| Option lists (roster, props, clips, weapons, affixes, skills, body types) | `depthdriver/lists.yaml` | DD YAML |
| Subject types and art steps | `depthdriver/types/*.yaml`, recipes, style | DD YAML |
| Subjects (records, links, approved pictures) | `depthdriver/subjects/` (empty on w15 so far) | DD JSON |
| Art contract the game reads | `data/pipeline/export/`, `scripts/data/content_pack*.gd` | export JSON + GDScript readers |

So its facts are spread over GDScript constants, `.po` keys, design prose and DD config. Lore as such is
mostly prose in `design/`.

## 3.3 Model: entities, facets, typed links

- **A subject is an outline.** A subject is the outline of the features and assets one thing in the game
  requires: features are its facets and fields (what it is, stats, behaviour notes, lore, dialog); assets are
  what its steps produce (pictures, a model, clips, sounds). The type is the template for that outline; the
  steps are how each asset gets made. Every thing is a subject record (`type`, `id`, `name`, steps, facets).
  No second store.
- **A record states its project (shipped, #1244).** One store can hold one character's records for
  several projects, so a record carries `project`: the project its design belongs to. A new record is
  stamped with the store's own project — the game's fixed id (#1959), written once at setup, so
  renaming the project never moves the stamp (a game carrying no id yet stamps its display name, the
  identity it has always used); a record filed for another project says so
  through the data layer (the `project` set path, §3.5), and a record written before the field existed
  states none. Binding a name to a record (the data layer's `resolve_subject` — the binding a
  generation or anchoring step acts on) binds the caller's project's record and states the binding:
  same-name records passed over are named in the answer's note, a lone record from another project
  binds with the crossing named, and a name spanning projects with none in the caller's — or several
  in it — is refused with every candidate named, never guessed.
- **Subjects interact through associations.** Typed links (below) say how one thing relates to another: an enemy
  drops an item, an outfit is worn by a character, an NPC lives in an area, an item uses an icon. The same links
  drive the studio ("Drops: Wolf pelt"), consistency ("Might need a look" when a linked thing changes), routing
  (scenarios.md: "an enemy that drops a key" needs an enemy outline, an item outline and a `drops` link) and export.
- **Facets** are new record sections that are not art steps: `text` (description, lore, flavor), `dialog`,
  `tags`, `stats` (already a step on several types). A type declares facets like steps:

  ```yaml
  facets:
  - id: lore
    fields: [{key: description, kind: long, localized: true}, {key: lore, kind: long, localized: true}]
  - id: dialog
    fields:
    - key: lines
      kind: table
      columns: [{key: key, kind: text}, {key: text, kind: long, localized: true}, {key: once, kind: bool}, {key: when, kind: text}]
  ```

  Facets have no approval gate by default (writers edit freely); a type may mark one `gated: true`.
- **Typed links** replace today's symmetric `{rel, id}`. A relation catalog per game
  (`depthdriver/relations.yaml`) names each relation once with both directions:

  ```yaml
  schema: dd.relations/1
  relations:
  - {id: drops,    from: [enemy, boss], to: [item, equipment], inverse: dropped_by, props: {chance: number}}
  - {id: lives_in, from: [npc],         to: [area],            inverse: home_of}
  - {id: uses_icon, from: [item, equipment], to: [ui],         inverse: icon_of, max: 1}
  - {id: has,      from: [character],   to: [customization, equipment], inverse: part_of, props: {slot: text}}
  ```

  Stored once on the `from` record (`links: [{rel: drops, id: wolf-pelt, chance: 0.25}]`); the inverse is
  computed for reading, never stored twice. The store no longer mirrors a link onto the other record when
  saving (shipped); saving still tells linked subjects in either direction that this one changed ("Might
  need a look"). Records written before that change can still hold mirrored copies: `dd migrate` removes
  them (the link stays on the record that made it — the side a declared relation starts from, else the
  side carrying props, since a copy never has any, else the record whose id comes first; two links that
  both carry props are two links, not a copy), and `dd check` names any game still holding one.
  Existing `{rel, id}` links read as untyped until a relation is declared.

  A prop declaration is the bare kind word (`props: {chance: number}`), or an object when a prop
  needs more shape: `{kind: choice, values: [...], many: true, required: true}` (shipped, #773).
  The kinds are `text`, `number`, `bool` and `choice` — a choice value must be one of the declared
  `values`, and the refusal names the list. `many: true` stores a list of the kind (one given value
  stores as a one-item list; each item is validated; a repeat is refused), and `required: true`
  makes a link without the prop a refusal. The starter's cast dynamics relations declare `stance`
  in this shape — a list-valued choice prop carrying a link's opposed shades as data, the
  dual-valence case (#729) that a free-text note used to carry alone: a guardian protects her ward
  with stance `[dutiful, lethal]`, "it's my job" and "shoot you" both as data, the note keeping the
  quotes. The line the design draws through tone: what a reader reads stays a text prop (the
  `register` on `dispatches`); what a system must reason about becomes choice values.

  A **symmetric** relation (its inverse is itself — `related`, lore to lore) is the one link from both
  sides (shipped, #723): adding it from the other side is the same link, so the data layer stores no
  second copy for `dd check` to flag — with different values than the stored link carries it is refused,
  like any duplicate — and a declared `max` counts the subject's partners on either side. Reading a
  record pair that still holds a mirrored copy of such a relation shows the neighbour once, not twice;
  the copy itself remains `dd migrate`'s to tidy. The data layer's `remove_link` takes a pair's link
  down whole — the stored copy and, unless both copies carry values (two links, not a copy), the
  mirrored copy too — from whichever side it is named. A stored link's values are corrected in place
  by `update_link` (`dd data link-update`, MCP `update_link`): the new values are stated whole, as
  `add_link` states them, and checked by the same prop validation before anything is written, so a
  correction that does not fit leaves the link as it was — where removing the link and adding it
  again would leave the pair unlinked when the re-add refuses. The link keeps its place in the
  record's list; a symmetric link stored on the other record, and a mirrored pair carrying the same
  values on both copies, are updated as the one link they are.

  Stored links are validated when written; reads never re-check them, so narrowing a declaration —
  a type removed from a list, a prop dropped, a choice list tightened, a relation renamed — would
  leave stored links that no longer fit, flagged by nothing. `dd check` sweeps them (shipped, #774):
  for a stored link whose relation is declared, an end of the wrong type, a prop the relation does
  not declare, a value of the wrong kind or shape (a choice value outside the declared list, a
  list-valued prop stored as one bare value), a missing required prop, or more links of the relation
  than its `max` is a problem naming subject, relation and target. A stored link whose relation is
  not declared, in a game that declares others, is a note, not a problem — it reads as untyped, the
  designed fallback — but a rename is what an undeclared name usually means after an edit, so the
  sweep makes it visible instead of silent. A game that declares no relations sweeps clean.
- **Assets** stay what they are: approved files next to the record and export outputs. A facet can reference an
  asset (`icon: {subject: ui/ash-bell-icon}`) through a relation, not a path.

## 3.3a Lore, descriptions and the tag pool (decided 2026-12-05)

- **Lore that is not about one thing** (world history, factions, places in general) is a **`lore` subject type**
  in the game (question 18, option a). It gets links, the studio and export like any subject.
- **Markdown upload (shipped).** In the studio a person can also **upload markdown files** and organize them with
  associations however they like: an uploaded file becomes a `lore` subject whose text is the file (the original
  file is kept next to the record), and it can then be linked to enemies, areas, items and so on with the same
  typed links, or to other lore. No folder structure is forced on the writer; links are the organization. Uploads
  stay plain text/markdown only (no scripts, no pictures embedded by path), and images in a markdown file are not
  fetched. The upload lives on the Lore type page ("Upload a markdown file"); the name comes from the file's first
  heading, or its file name when it has none, and a name can be given instead. A file over 1 MB, or anything that
  is not markdown, is refused in plain words. The upload goes through the shared game-data layer
  (`dd data upload-lore`, `POST /data/lore/upload`, MCP `upload_lore`), not a second store, and the `lore`
  subject's single step (Text) approves once the lore text is there — the text is the step's content, so no note
  has to be written to approve it.
- **About, on the subject page (shipped).** Every subject page has an About section with editors for its facets
  (lore text and description, dialog lines, tags), saved through the same data layer. The subject page also offers
  the typed-link form when the game declares relations for the type (the relation, its targets and its values);
  games without relations keep the free-text link form. The subject page is organized into plain tabs
  (Art / About / Lines / Links, §3.6, shipped); the About section lives on the About tab there.
- **Lore and descriptions are also a pool of tags (shipped, in part).** Short phrases in a subject's lore and description (and in its
  linked subjects') can be referenced from prompts and recipes, so an art prompt can say "use the tags of this
  subject and the thing it is worn by" instead of copying text. What shipped: a tag pool per subject — its own tags
  first, then the tags of everything it links to in either direction, each named once with the subject it came
  from (`dd data tags`, `GET /data/<type>/<id>/tags`, MCP `tag_pool`) — offered as chips where a prompt is written
  (the adjust panel), where tapping one adds it to the description.
- **Marking linked subjects (shipped).** When a subject's description or lore field changes through the data
  layer, the subjects linked to it (in either direction) are marked "Might need a look" — but only when the
  changed subject's type opts in, with `flag_linked: true` in its type file (art prompts may read lore, so a
  type whose words feed other subjects' art is the one that asks). The flag is the store's ordinary soft flag
  (`linked <id> changed`), the same one a store save writes; what is new is that facet edits write it too —
  every facet edit goes through the one data-layer `set_field` (the CLI, the JSON API the studio uses, the
  MCP `set` tool, the bulk set, lore uploads), so they all flag the same way. Setting the words a field
  already holds changes nothing and flags nothing, and neither do other facets (tags, dialog lines) or a
  type that did not opt in. The JSON API answers a facet save with the flagged list, like a section save,
  and the studio facet editor names the flagged subjects after a save.
  A propagated flag names the editor whose change raised it (`by` on the flag, from the same signed
  writer as `updated_by`; a later change re-raising the flag renames it to the latest raiser and
  refreshes its stamp), so in a multi-agent session a flag on a record says whose change put it there
  instead of reading as unattributed noise (issue #1248). Flags written before attribution existed
  carry no name and still surface, unnamed. The flagged list an editor is answered with can mark the
  flags their own change set raised (`mine`, when the asker is named); other editors' flags stay
  visible, attributed.
- **Picking tags (shipped).** How tags are picked is decided (question 42: suggested by a local model by
  default, for a person to accept; hand-written tags stay as an alternate route). The tags editor on the
  subject page offers **Suggest tags**: a local model (Ollama, at the host file's `[ollama]` url; the model
  is `[ollama] model` when set, else the first one installed) reads the subject's recorded words — its name,
  its description and lore, and the names and tags of the subjects it links to — and proposes short tags.
  When no local model answers, the ask refuses in plain words and the hand-written route is right there.
  The suggestions come back as a list to pick from: each one can be ticked or left, and its words can be
  changed before accepting. Nothing is written by asking, and nothing suggested is saved until the person
  adds the ticked ones — accepting saves through the same data layer as a hand-written save, so accepted
  tags are ordinary subject tags and join the tag pool. Suggestions the subject already has are not offered
  again. Every surface shares the one shape in `depthdriver/data/suggest.py`: `dd data suggest-tags
  <type>/<id>` (prints the list, saves nothing), `GET /data/<type>/<id>/tag-suggestions`, and the MCP
  `suggest_tags` tool (read-only — it writes nothing). Practice mode fakes the suggestions
  deterministically from the subject's own words (its name, then its description and lore, then its
  neighbours' names and tags), so the whole flow can be tried with no model running.
- **Naming a tag pool in a prompt recipe (shipped).** A recipe's `prompt` or `negative` — and a prompt written
  in the adjust panel in place of the recipe's — may name the tag pool of the subject being made, with the
  same `{...}` shape the style packs already use for `{canvas_px}`:

  - `{tags}` is the subject's whole pool: its own tags first, then the tags of everything it links to in
    either direction, each tag named once, in pool order, joined with commas.
  - `{tags: <relation>}` is only the tags of the subjects linked by that one relation, named as the relation
    reads from this subject — the name `dd data graph` shows for the link, so a link in reads under its
    inverse name (a subject linked in by `wears` reads as `worn_by`). The subject's own tags are not in the
    filtered form; write `{tags}` as well when they are wanted too. For example a recipe can say
    `Worn and weathered, {tags: worn_by}` and take the wearer's tags without copying them.
  - A name may have spaces around it (`{tags : worn_by}` reads the same). Relation names are the link names
    the game uses: lower-case words with underscores, like the ids in `relations.yaml`.
  - In a recipe file, a prompt that names a filtered pool is quoted (`prompt: "… {tags: worn_by}"`): plain
    YAML words cannot hold the `: ` inside the name, and an unquoted one is refused when the game loads,
    like any other malformed recipe.
  - When the pool (or the named relation's part of it) is empty, the name expands to nothing and the prompt
    closes up around it — a recipe that names tags never fails a run just because a subject has none yet.
  - When the game declares its relations in `relations.yaml` and a recipe names one the game does not
    declare (in either direction), that is a spelling mistake, not an empty pool: composing the prompt
    refuses in plain words, and `dd check` names every recipe that does it. A game with no `relations.yaml`
    has untyped links, so any relation name is allowed and simply matches the links stored under it.
  - Any other `{...}` name in a recipe prompt is left exactly as written: recipes are a game's own words,
    and only `tags` names are DepthDriver's to expand. (The style lock's own prompt is config, not a recipe,
    and is not expanded; the subject's own facet words are data, not a recipe, and are not expanded either.)

  Expansion happens where a prompt is composed (`depthdriver/style/compose.py`), from the same pool the
  chips offer: each pool entry now also names the relation it came through (`rel`, empty for the subject's
  own tags), which is additive on the `dd data tags` / API / MCP `tag_pool` answers. A run with no subject
  (a type-level dry run) has no pool, so the names expand to nothing there too.

## 3.4 File format in the game repo

- One file per entity. Today a record is JSON (`depthdriver/subjects/<type>/<id>/...`). Long hand-written text
  diffs badly in JSON, so the proposal is one YAML file per subject (`depthdriver/subjects/<type>/<id>.yaml`)
  with stable key order, block scalars for long text, sorted links, and no timestamp churn on unchanged facets.
  Alternatives are in question 15.

- **Storage backend (decided 2026-12-06; revised 2026-12-07).** All reads and writes go through the data
  layer — the `dd data` CLI and the JSON API share it — and nothing reads the store directly, so the storage
  behind the layer can change without changing any caller. The 2026-12-06 decision made the files the only
  store, with at most a derived index beside them. **Vira revised it on 2026-12-07:** the backend is a
  per-game choice in `[storage]` — `files` (one JSON record per subject, as before) or `sqlite` (a
  first-class store in one database file, stdlib `sqlite3`), with **SQLite the default for new stores**. An
  existing file store is never silently orphaned by the default: a game with records on disk and no
  `[storage]` choice keeps being served from its files until it opts in or migrates with
  `dd data migrate-store`. Both backends hold the same record documents and answer identically (one shared
  test suite runs against both); migration copies either way, losslessly, into an empty target only. The
  files keep their line-by-line git diffs; the database trades those for whole-or-nothing writes. Marks
  approved asset files and generated artifacts stay files under either backend. The user
  guide is docs/STORAGE.md. (Revised 2026-12-07: the marks moved behind the same seam — a second
  document kind beside the records, `status.json` in a file store, a document in the database under
  SQLite with its changes in the change record. Vira's call, issue #193 overruling #188.)
- **Concurrency (decided 2026-12-16, issue #1947; Vira's ruling of 2026-12-13).** The Studio, the
  MCP server and the CLI are separate processes on one store, so the store carries a contract for
  two writers at once. Every record carries a revision (`rev`, raised by one on every save; a record
  written before revisions counts as revision 0). A save states the revision its writer read. If the
  record still stands there, the save lands as it is. If the record moved since the read, the two
  edits merge three-way against the version the writer read: a field only one side changed takes
  that side's value (lists merge as sets of entries — an entry either side added is kept, an entry
  one side removed and the other left alone is removed), and a field both sides changed to different
  values refuses the whole save with a message naming the field and telling the writer to reload
  and make the change again. A change is never silently overwritten, and a writer whose read the
  store cannot produce a merge base for is refused the same way rather than allowed to guess. The
  revision check is enforced where the write lands: the files backend writes the record and its
  index row in one section under a cross-process lock (the job registry's lock file beside the
  store, shared with #1847's coordinator) and compares the stored revision inside it; the SQLite
  backend compares the revision inside its write transaction, with a busy timeout so a second
  writer queues for the check instead of failing on a locked database. Temp files are unique per
  writer, so no two writers ever write through one temp name. `save_many` reconciles every record
  before writing any, so one refusal leaves the whole batch unwritten.
- **Creation provenance (issue #2547).** A record carries its creation on itself: `created`, the
  timestamp `Store.create` stamped when the record came to be, and `created_by`, the acting
  identity create resolved the `_sign` rule's way (the caller's `by`, else the host file's [me]
  name; no name known, none recorded — the date always stands). It is the change record's at/by
  fact at the record's own level, so a read of the record answers who created it and when in the
  same call, without the store's history. The pair is a system field beside `rev`: stamped once
  at creation — a template copy is a new record and takes a fresh stamp with its fresh revision —
  and a merge carries the stored stamp, so no later save moves it. A record written before the
  fields existed carries neither: unstated, never an error.
- Localized text: the record holds the **source language** text and a stable key
  (`item.ash_bell.desc`); translations live in `.po` files that DepthDriver will read and write
  (`depthdriver/locale/<lang>.po`, or the game's own `scripts/data/locale/` via a path in `[locale]`) —
  not built yet: nothing reads or writes `.po` files (§3.7).
  Keys never change once shipped (the reference game's `en.po` rule).
- `dd check` validates facets, relation endpoints (types and `max`) and dangling links. Translations
  are not validated: nothing reads them yet (above).

## 3.5 How agents read and write it

- `dd data create <type> "Name" [--id slug] [--template <id>]` (a new subject, blank or copied from a
  template subject of the same type; the MCP `create` tool is the same call), `dd data get <type>/<id> [--json]`, `dd data find --type enemy --tag undead`, `dd data set <type>/<id>
  lore.description "..."`, `dd data link enemy/wolf drops item/wolf-pelt --prop chance=0.25`, `dd data graph
  enemy/wolf` (neighbors), `dd data upload-lore fall.md` (a markdown file becomes a lore subject),
  `dd data tags <type>/<id>` (the tags a prompt can reference for one subject),
  `dd data suggest-tags <type>/<id>` (tag suggestions from the local model; saves nothing). Every write goes through the same validation the studio uses.
- **Querying links across the game (shipped, relation-model slice 4).** `graph` reads one subject at a
  time; the query the prop grammar makes worth asking — "every `protects` link whose stance includes
  `lethal`" — spans the whole game. The data layer's `find_links(store, rel=None, prop=None,
  value=None, from_ref=None, to_ref=None, from_type=None, to_type=None)` returns every stored link
  matching all the filters given: the relation, the from/to subject (as `type/id`) or type, and one
  prop condition — a prop name alone asks that the link carry it; with a value, the prop must equal
  it, or hold it when the stored value is a list (a `many` prop like `stance`). Each result names the
  from-subject, the relation, the target and the link's whole props. A link is stored once, so it is
  returned once, in its stored direction. The surfaces wrap it the way they wrap `graph`: `dd data
  links [--rel R] [--from type/id] [--to type/id] [--from-type T] [--to-type T] [--prop name[=value]]
  [--json]` and the MCP server's read-only `links` tool, and the three answer identically on the same
  store because they share the one function.
- **Mediated links: a link about a third subject (shipped, relation-model extension slice 2).** Some
  relations run *through* a third subject: a reporter talks to one recipient *about* several
  people; an order is given to one person *about* another. A binary link to the subject matter
  would assert a connection that does not exist — the talked-about person may never meet either
  end. So a link may carry **`about`**: a model-level qualifier field stored beside `rel` and
  `id`, shaped `{rel, id, about: "type/id", ...props}`. It is structural, not a prop — available
  on every relation without declaration, the same in every game — and the qualifier names
  (`about`, `phase`, `from_kind`, `to_kind`, `participation`) are reserved: a game declaring a
  prop with one of those names is a problem `dd check` names on the relations file, and the write
  paths refuse a prop under a qualifier's name in plain words. `about` names exactly one third
  subject (a report covering two people is two links), may name neither end of its link, and is
  part of the link's **identity** — (from, rel, to, about) — so one pair under one relation may
  carry several links differing only in what they are about; an about-qualified link counts
  toward the relation's `max` like any other link of it. Writes go through `add_link(...,
  about=...)` — wrapped by `dd data link --about type/id` and the MCP `link` tool — and
  `remove_link` / `update_link` (and `dd data link-update --about`) name a link by its about when
  a pair carries several; an update never changes what a link is about, since that is identity,
  not a value. `dd check` gains a qualifier pass beside the stored-link sweep: a stored `about`
  that is not a subject reference, names a subject that is not there, or names one of the link's
  own ends is a problem. Reads: `find_links` gains the `about_ref` filter — a *mention* query,
  returning the links whose subject matter a subject is, never the links pointing at it — and
  every result row carries `about` beside `from`/`rel`/`to`/`props` on all three surfaces (`dd
  data links --about type/id`, the MCP `links` tool). Nothing traverses `about`: it is not an
  edge, no path or tag pool follows it. `graph` states a neighbour's about on the neighbour row,
  and the links about a subject ride under their own `subject_of` key — the real pair's links,
  stated as `find_links` states them — never as neighbours: being talked about is not being
  linked.
- **Phased links: a pair's sequence over time (shipped, relation-model extension slice 3).**
  Some pairs' canon is a *sequence* — state A held, then state B replaced it — where one link's
  simultaneous `stance` list would flatten the arc into an ambivalence that never existed at
  any one moment. So a link may carry **`phase`**: a model-level qualifier field stored beside
  `rel` and `id`, shaped `{rel, id, phase: {seq, scope?}, ...props}`. Each phase is an ordinary
  link of its own — its own relation (the verb may change between phases), its own stance,
  note and source — and the qualifier carries only the ordering: `seq`, a positive integer
  giving the phase's place in **its pair's** sequence (author-asserted story order, never
  derived from the scope's words), and `scope`, optional text naming the span the phase covers
  (a work, a chapter range, an encounter). A pair's phased links share **one sequence** across
  all relations and both stored directions: a phased write at a seq the pair already holds
  refuses in plain words ("phases of a pair share one sequence"). `phase.seq` is part of the
  link's **identity** — (from, rel, to, about, phase.seq) — and a phased link counts toward its
  relation's `max` like any other link of it. An unphased link is a **standing link**: it
  asserts without a time bound and coexists with the pair's phases. Writes go through
  `add_link(..., phase={...})` — wrapped by `dd data link --phase SEQ [--phase-scope TEXT]`
  and the MCP `link` tool — and `remove_link` / `update_link` (and `dd data link-update
  --phase`) name a link by its seq when a pair's links stand at more than one place in its
  phases; an update preserves the qualifier. `dd check`'s qualifier pass extends to phases: a
  malformed phase or a duplicated seq across a pair's phased links is a problem, and a
  sequence gap (phases run 1, 3) is a note — a gap may be a missing phase or one that never
  existed, and the model cannot judge. Reads: `find_links` gains the `phase` filter (`dd data
  links --phase`, the MCP `links` tool) — unstated or `any`, every link; `phased`, only phased
  links; a seq, only that phase's; and `current`: for each pair that has phased links, only
  its highest-seq phased link — judged against the pair's whole stored sequence, so a
  superseded phase does not answer even under its own relation's filter — with standing links
  always included. Every row carries `phase` beside the pair and the props, and a pair's
  phases read in seq order. `graph` states a neighbour's phase on the neighbour row. In the
  studio, a pair with phases renders as one grouped row in the Links door: the latest phase
  stands as the pair's present link ("now: <relation> · <scope>"), with an "N phases"
  expander unfolding the sequence in seq order — superseded phases muted, never deleted and
  never merged into the present row's stance list — and the pair counts once in the door's
  connected count; the typed link form gains optional Phase fields. Phases are *sequence*,
  not time: no timestamps, no intervals, no "as of" engine — and a phase is a state that held
  for a span, not a one-off happening (those are history interactions over standing links).
- **Kind-level links and partial causation (shipped, relation-model extension slice 4).** A
  link's end normally names one subject, and the link asserts its claim whole — but a corpus
  claim can fail on both counts at once: the actor was not this creature but creatures *of its
  kind*, and even they did not do it alone ("there were others as well"), so a plain binary
  link overstates the text in exactly the direction the dataset warns against. So a link may
  carry two more model-level qualifier fields beside `rel` and `id`: **`from_kind` /
  `to_kind`** (`true`), marking that end as the subject read as **the name of a kind** — the
  claim is of members of that kind, not of this individual — and **`participation`**, whose
  one shipped value is `"partial"`: the claim this link makes is part of a larger whole whose
  remainder exists, is elsewhere, and may stay permanently unnamed. The two are independent
  (a kind may be a sole cause; an individual may be a partial one), endpoint-neutral (the
  corpus's kind-level end is the actor, so either end may be kind-level), and structural, not
  props — available on every relation without declaration, under the same reserved names as
  the rest of the qualifier family. The kind fields are booleans: there is exactly one
  alternative reading to mark, and the model builds no quantifier vocabulary (some/all) and
  no kind subjects or subclassing on one corpus case — the qualifier marks a *reading* of an
  existing subject and mints nothing. `participation` is qualitative by the same discipline:
  no percentages, no shares that must sum to one, and no completeness check across a pair's
  links; it is a claim about causation, not a hedge — a link that merely might be true is an
  unattested claim (pair records' territory), not a partial one. Writes go through
  `add_link(..., from_kind=..., to_kind=..., participation=...)` — wrapped by `dd data link
  --from-kind / --to-kind / --participation partial` and the MCP `link` tool — validating
  shape only (a kind field is a boolean; participation is `partial` or unstated): which verbs
  are causal, and whether a claim should have been partial, is the author's statement, not a
  fit the declarations can judge. The qualifiers are part of what the link *states*, not its
  identity — restating the same link with different ones refuses like different values, while
  links differing in `about` or phase may each carry their own (a pair's arc may be kind-level
  in one phase and individual in another); a kind- or partial-qualified link counts toward
  its relation's `max` like any other, `remove_link` names it without them, and `update_link`
  preserves them as it preserves the other qualifiers. `dd check`'s qualifier pass judges
  their shape — a kind field that is not a boolean, or a participation outside its one value,
  is a problem — and notes one consistency it can judge: a pair under one relation stated
  once with `participation: "partial"` and once without is legal but worth an auditor's
  look, since partiality usually colours the whole claim. Reads: `find_links` gains the
  `endpoint_kind` filter (`from` / `to` / `any`) and the `participation` filter (`dd data
  links --endpoint-kind / --participation`, the MCP `links` tool), and **every row carries
  the qualifiers** — `from_kind`, `to_kind`, `participation` beside the pair and the props —
  so a caller who never filters still cannot mistake the claim. `graph` states them on the
  neighbour row in the link's stored frame, beside its direction, and the export carries
  links whole as always. In the studio, a kind-level endpoint renders as the kind in words
  (the neighbour named "Lurker's kind", with a `kind` chip on the endpoint; this subject's
  own kind-level end named as the kind ahead of its row) and a partial claim carries an
  "in part" chip beside the verb, on both endpoints' pages — the phrasing is generated from the qualifiers,
  so the overstatement cannot reappear as a rendering shortcut; rendering a kind-level or
  partial link as a plain individual link is a defect. The typed link form gains the three
  optional fields.
- **Pair records: checked pairs beside links (shipped, relation-model extension slice 1).** A link
  asserts a relation; it cannot say "these two were checked and there is nothing there" — and an
  audit that searched a body of work for a pair needs exactly that statement to be findable later,
  distinct from "nobody looked". A **pair record** is that statement: stored on the from-subject's
  record in its own `pair_records` list (never inside `links`, never a link with a flag), shaped
  `{with: "type/id", claim, about_rel?, scope?, note, source}`. The claim vocabulary is closed in
  the model — a game cannot declare more words: `absent` (the whole game was searched; no relation
  holds), `unattested` (a named relation was checked for and is not there), `distinct` (the two are
  not the same being under a named relation), `co-present` (the two appear together, in a named
  scope; co-presence is a claim inside this system, not a link, because it asserts nothing about a
  relation). Writes go through the data layer — `add_pair_record` / `remove_pair_record`, wrapped by
  `dd data pair <subject> <target> --claim <word> [--about-rel R] [--scope S] [--note N]
  [--source SRC]`, `dd data pair-remove`, and the MCP `pair` / `pair_remove` tools — and are
  deliberately stricter than link writes, because a pair record has no untyped reading: the `with`
  subject must exist and not be the subject itself, the claim must be one of the four words (the
  refusal names them), and an `about_rel` must name a declared relation. Recording the same check
  twice changes nothing; the same pair, claim and relation with different words is refused.
  `dd check` sweeps the records beside the stored links: a record naming a missing subject, a claim
  outside the vocabulary, or an undeclared `about_rel` is a problem, and so is a **contradiction** —
  a record claiming a pair absent (or a relation unattested or distinct) while a link asserts
  exactly that pair. The problem names both records; neither is deleted or trumped, because a
  contradiction means the corpus changed or the audit was wrong, and either way a human decides.
  `co-present` never contradicts a link, and two records for one pair with different claims that do
  not formally contradict are a note, not a problem — the sweep cannot judge scopes. Reads have
  their own surface at the same parity as links: `find_pair_records(store, claim=None,
  about_rel=None, from_ref=None, with_ref=None, pair=None)` — `pair` answers "everything checked
  about this pair", either direction — wrapped by `dd data pairs` and the MCP read-only `pairs`
  tool, answering identically on the same store. `graph` carries a subject's records under their
  own `pair_records` key (both directions computed), outside its neighbours, and `find_links` never
  returns a pair record under any filter. The game data export carries them too (§3.7): each
  subject's stored records ride verbatim under that subject's own `pair_records` key in
  `data.json`, beside its `links` and never inside them, so a consumer reading relations from
  the export sees the checked-pair claims as well as the links. Pair records are not a
  truth-maintenance system: no
  inference, no transitivity, no auto-expiry, and no "undecided" claim word — a record is a
  finished check, not a parking lot for an unmade modelling decision.
- **Removing a subject, and the referential sweep (shipped, #1954).** A subject leaves the
  game through the data layer — `remove_subject`, wrapped by `dd data remove-subject`, the
  MCP `remove_subject` tool and the Studio's `POST /data/<type>/<id>/remove` — never by
  deleting its record by hand. The removal is never refused because other records name the
  subject: the links pointing at it come off the records that hold them, the pair records
  naming it come off with them, and a link that was *about* it keeps its ends and loses
  only its about. Every former neighbour — the records edited, and the subjects the removed
  record itself linked to or pair-checked — is flagged "Might need a look" with a soft flag
  naming the removal. Two things stand: a copy's `template_of` naming the removed subject
  (provenance, not a live reference), and the subject's folder — its art is a person's, not
  the record's; the removal report names the folder and its file count instead of deleting
  it. What removal leaves behind is what `dd check`'s referential sweep judges: a stored
  link whose target is not in the store, a `template_of` naming no subject, and a picture
  approval whose `kept` file is not there are problems naming the record, the reference and
  what it pointed at; a picture or video file in a subject's folder that no record names —
  not its pool, its sample, its fills, its picture registry or its image fields — is a
  note. (Pair records naming a missing subject and links about one stay the pair and
  qualifier fits' to name; the sweep does not name them twice.)
- A subject's step changes are data too: `dd data set <type>/<id> chain.edits '<json list>'` replaces the
  subject's chain edits (the same list the studio's steps editor writes), checked against the chain before
  anything is written; `dd check` sweeps every subject's edits and names the ones that no longer fit.
- A record's project is a set path too: `dd data set <type>/<id> project "<id>"` states the project
  the record's design belongs to (shipped, #1244; §3.3). Creation stamps the store's own project, so
  this is how a record filed for another project says so; an empty value clears the statement.
- A step's own data is writable too: `dd data set <type>/<id> sections.<step>.<field> <value>` sets one
  field of the record's section for that step (the dialog step's lines, the animation step's clips),
  checked against the field the step declares with the same validation a facet field goes through;
  anything that does not fit is refused in plain words and nothing is written. The MCP `set` tool takes
  the same path.
- The picture registry is writable the same way, though it is no step's section:
  `pictures` sets the whole list of the pictures a subject has had made — each entry
  naming its file and carrying its standing (its `state`: pending, approved, rejected
  or hidden), provenance, a pose or a note in the entry's own keys. The registry is the
  record's own top-level `pictures` block, store-owned and shared with the Studio, so
  a standing set here is the standing the export reads (issue #1951). A row naming a
  file the registry already holds keeps that picture's id and any field the row does
  not name; a picture the list does not name leaves the registry; a row naming its
  standing `status` is refused — the standing's one name is `state` now. A refusal
  writes nothing. Before the data-layer path existed, picture registrations were
  written into the record files by hand, around the data layer (issue #921).
- The marker list rides in a built-in section the same way: `sections.markers.data.markers` is
  the canonical home of a subject's locked marker list — the features that must read on a
  generated sprite, in priority order, each a name, an optional region (as shares of the
  figure's bounding box) and its probes — and the marker gate (`dd img markers`, issue #1109)
  reads that home first. A record may also carry the list as a `markers` facet or a top-level
  `markers` list; those older homes still read, but the section wins where both stand, so a
  subject is born with one place to put the list and one list the gate answers to. Before the
  home was named (issue #1123), the one production record that needed a list held its markers
  as prose in a picture's provenance note, and no gate could read them from the record at all.
- The prompts block is legacy, and it is not a set path. A record stores `prompts.detail`
  and `prompts.steps`, `dd data get` shows them, and a stream may name `prompts` as a home
  (the ablation reads are the block's one live use). `dd data set` and the MCP `set` tool
  refuse a path that starts with `prompts` and write nothing. No run reads the block and no
  write path maintains it: the words a run sends are the style lock and the step recipe,
  and a subject's own words live in its steps' prose fields. Words that reach the block by
  any other route (a direct data edit, a future op) go nowhere — the block stays on the
  record for the streams home, not as a home for prompt text (issue #2062).
- **Named datastreams, left out of a read by name (shipped).** A game may declare streams in
  `depthdriver/streams.yaml` (`dd.streams/1`): each stream names the homes its data lives in, per subject
  type — a whole step section (`sections.<step>`), a whole facet (`facets.<facet>`), one facet field
  (`facets.<facet>.<field>`), the links, or the prompts; the key `all` covers every type and a type's own
  list replaces it. A read through the shared data layer may then name streams to exclude (MCP `get` /
  `get_many` take an `exclude` list; the Python read is `data.get(..., exclude=[...])`), and gets back a
  **projection**: a copy of the record with those homes removed, saying which streams removed something
  and which had nothing to remove on that type. The point is ablation — pull a subject with one stream
  missing and measure what the stream was contributing. The stored record is never altered: exclusion is
  a per-call parameter of a read, never a mode of the store or a flag on the record, and a projected
  copy can never be saved (`Store.save` refuses it — validation refills missing sections and facets as
  empty, so a saved projection would silently blank the streams' real data). Writes, `dd check`'s
  sweeps, migration and both exports always read whole records and take no exclusion. An unknown stream
  name, and any exclusion in a game that declares no streams, refuse in plain words — a block that
  silently did nothing would fake an ablation result. The starter template ships an example
  `streams.yaml` — lore, dialogue and relations declared over the starter types — so the shape is
  in front of a new game from its first `dd check`.
- **Generation honours the same switch (shipped, the pipeline slice).** A run may name streams to
  leave out of the subject it reads: the studio's generation jobs take an `exclude_streams` arg,
  `dd run` takes `--exclude-streams`, and the run driver's `plan()` takes `exclude_streams`. The
  exclusion is per run, never a store mode: the record each caller picks the step's fields from is
  projected first, and the tag pool the driver pulls is built from the projected record (a left-out
  stream that homes the links takes the neighbour tags with it). An exclusion the run cannot
  honour — an unknown stream, a game with no streams, no subject record to read — refuses the run
  rather than quietly running whole. The run's record carries `streams_excluded` beside the prompt
  (the plan, the studio's used entries, the smoke ledger's request), and the plan's warnings say
  in plain words that the run read its subject with streams missing: an ablated run's output looks
  exactly like a whole one, so the record is the only place the ablation can be attributed.
- **Tuning has to be a few calls** (question 13). Anything an agent may need to tune, stats and drop tables above
  all, is editable with one or two commands: for example `dd data set enemy/wolf sections.stats.hp 40`, `dd data link
  enemy/wolf drops item/wolf-pelt --prop chance=0.3`, and a bulk form that applies one change to everything matching a
  `find` (the MCP `set_many` tool, over the data layer's `set_many`). `dd data export` then regenerates the game's files.
- The studio's JSON API gets `/data/...` routes with the same shapes. `dd img` (the image tools) is exposed the
  same way, so one JSON layer serves the CLI, the studio and agents.
- **A thin MCP server, started early (question 17, decided).** Vira asked for whichever is more efficient long
  term. The decision: start a **thin MCP server (`dd mcp`) early, as a wrapper over that same JSON API**, not as
  a second implementation. It exposes `get`, `find`, `set`, `link`, `graph` and the `dd img` tools. Agents use it
  during Build sessions, and the mistakes agents make with it (wrong arguments, confusing tool names, missing
  calls) are collected by hand from those sessions and used to reshape the API before it hardens. Local only,
  read-only unless started with `--write` (as first drafted). Because it is only a wrapper, the CLI and the studio never depend on it. Roadmap item: `mcp-server`.
- Writes from agents record `by` (from `[me] name` or `--by agent-name`) like marks, and land as normal file
  changes for review in git.

The MCP server specification (§3.5a) now lives in [mcp-server.md](mcp-server.md).

## 3.6 How the studio edits it (non-technical first)

- Each subject page gets plain tabs: **Art** (today's steps), **About** (description, lore), **Lines** (dialog
  rows, one card per line with "plays once"), **Links** ("Drops", "Lives in", chips you tap to open, a "+ Add"
  sheet that only offers valid targets). No ids on screen; names only.
- **Shipped** with these details: Art holds the steps (grouped under their stage headings), pictures not on a
  step yet, and recent work. About holds every facet that is not a table — description and lore, and the tags
  list. Lines holds the table facets (dialog, one card per line). Links holds the "Connected to" chips — links
  in show under the inverse relation's name — and the link form (the typed form when the game declares
  relations, offering only valid targets; the free-text form otherwise). A tab with nothing behind it is not
  shown: About appears only when the type declares a non-table facet, Lines only when it declares a table
  facet; Art and Links always appear. The header (progress, Continue) and the Details fold stay outside the
  tabs, and the open tab is kept when the page re-renders, so saving a facet or adding a link does not drop
  you back on Art.
- **About on the subject page (shipped, #839).** A link that is about a third subject shows an
  "about: …" chip beside its row in the Links door, followable to that subject's page — a chip
  beside the link, never a link itself. On the talked-about subject's own page, the links about
  her get their own section, "Subject of — talked about, not linked": muted rows whose arrow
  runs between the real pair (both names followable), so her page shows who talks about her, to
  whom, without listing either among her links; nothing in the section counts in the page's link
  counts. The typed link form gains an optional About picker (the subject picker, leaving out
  the link's two ends), available on every relation.
- **Checked pairs on the subject page (shipped, #838).** Under the links, a subject's pair records
  get their own section, "Checked pairs — no link": muted rows with no arrow and no link styling,
  the claim word as a grey chip ("Absent — checked", "Unattested", "Distinct", "Co-present only"),
  the other subject's name followable, the scope in words where the record carries one ("searched:
  the comics and the novel" for an absence; "in: " plus the named story for a co-presence), a
  `distinct` row reading as the sentence it is ("Not the same being as …"), and the record's note
  and source one tap away in the record fold. Nothing in the section is counted in the page's link
  counts.
- Translations: a "Languages" sheet per text field showing which languages are missing; editing a translation is
  the same text box.
- A changed description or lore line marks linked subjects "Might need a look" only when the type opts in
  (`flag_linked: true` in the type file; shipped — see §3.3a, "Marking linked subjects").

## 3.7 Export into the game

**Decided (question 13): DepthDriver data is authoritative,** and the per-domain migration plan is the way to get
there. Anything an agent may need to tune is made easy through a few CLI calls (3.5).

- **Authoritative, per domain.** One domain at a time moves to DepthDriver: lore, dialog and names first, then
  stats, then drop tables as each is migrated. While a domain has not moved, the game's file stays the only
  writable copy; once it has moved, DepthDriver is, and the game's file for it becomes generated. A field never
  has two editable copies.
- `dd export` generates the game's data files (GDScript constant files or JSON the game loads, `.po` source
  entries). Generated files carry a "generated, do not edit" header, and CI fails when they are stale, like
  `BUILD.md`.
- **Shipped** as `dd data export` (the name §3.5 already used): it writes one JSON file, `data.json`, in the
  game's export folder, holding every subject's facets, links and pair records in id order and a
  top-level decision-name index — each authoring subject's decision and option ids, keyed by
  `type/id`, so a `picked` leaf's target can be confirmed from the one document (the decision and
  option tables themselves ride the per-subject documents; schema
  `dd.data-export/1`; the MCP server wraps it as `export_data`). Pair records ride under each subject's
  own `pair_records` key, beside its `links` and never inside them. The generated marker is a field in the document (JSON has no
  comments), and the document carries no timestamps, so an unchanged game exports the same bytes. `dd check`
  fails when the export is missing (for a game with subjects) or out of date, the way stale generated files
  fail elsewhere. The art export stays per subject behind the export index, unchanged. Not built: `.po`
  source entries — nothing reads or writes `.po` files yet, so localized export waits on the locale work in
  §3.4.
- The game's readers switch over one file at a time behind the existing export index ("an id missing from the
  export index stays on today's paths").

Migration sketch for the reference game: enemies from `balance/enemies.gd` and items from `catalog.gd` become enemy and item subjects
(ids unchanged); names and descriptions move from `en.po` into the records' `lore` facet with the same keys;
the dialog data script becomes `dialog` facets on the vendor and receptionist NPC subjects.

**Drop chances are per enemy** (question 19, decided). Today they are global (`vars_combat.gd`): every enemy pulls
once from the current single loot table. So that the migration changes no balance, it **seeds every enemy with
identical per-enemy `drops` entries** copied from that table, with the same chances; only after the migration does
anyone tune one enemy differently. A check compares the seeded game's drops with the old table so a mismatch is
caught before the game's readers switch over. (The exact numbers are read from `vars_combat.gd` at migration time,
not copied from this draft.)

## 3.8 Interaction history and progression conditions (designed and shipped)

Noted 2026-12-05 as a later consideration (roadmap item `interaction-history`); designed 2026-12-07 in
[interaction-history.md](interaction-history.md), which settles the questions this section used to list. The
summary:

- **Interactions are a vocabulary on the relation.** A relation in `relations.yaml` may declare
  `interactions:` — the kinds of interaction recordable on its links (a conversation, a gift, a fight). The
  running game keeps the actual log in its save; DepthDriver never stores log entries. (Question 1: on the
  relation declaration — not link props, not a facet, not its own record. Question 2: only the game writes
  the log; DepthDriver keeps no preview state.)
- **Global progression flags are a catalog**, `depthdriver/progression.yaml` (`dd.progression/1`): plain
  flags (set or not set) and stage flags with their stages in order (main-quest stages). Definitions only —
  which flags a playthrough has set is save state. (Question 3: a dedicated flag list, not subjects.)
- **Compound conditions are named check trees** in the same file: `all`/`any`/`not` over flag checks, history
  checks (an interaction recorded on a named link, at least so many times) and game-key checks. Content names
  a condition by key, as dialog lines and scene triggers already do — a key matching a condition id means
  that condition; any other key stays the game's own. The game evaluates the trees at runtime; DepthDriver
  authors them and validates every reference in `dd check`. (Question 4: the game evaluates; authoring is
  the YAML file, like `relations.yaml`.)
- **Agents and export** (question 5): `dd data flags` / `dd data conditions` (and the MCP `flags` /
  `conditions` tools) read the definitions; `dd data export` carries `flags`, `conditions`, `relations`
  and the `decisions` name index as top-level keys of `data.json`, so a game's evaluator needs the one document it already loads.
- **Player decisions in dialogue** are designed in [dialogue-choices.md](dialogue-choices.md): decisions and
  their options are authored as tables on the dialog step beside the lines, and what the player picked is
  tested through a first-class `picked` leaf in the condition trees above — authored, validatable content,
  with presenting, deciding, recording and evaluating all staying game-side.

## 3.9 Reference pictures: the pool and the planned tree (slices 1–6 shipped)

The full design is the subject-references design (v2, issue #726): a subject owns a **pool** of reference
pictures, organised by a **planned tree** that is computed, never stored, and later slices add generated
fills and selection (by pick, by rule, by workflow or brick). Slice 1 (#746) ships the pool worked by hand;
slice 2 (#766) ships selection — what a run is fed, below; slice 3 (#767) ships the Situations —
selection rules as data, with the studio rule editor; slice 4 (#768) ships gap generation — the tree
grown from one sample source; slice 5 (#769) ships associations — workflows and bricks declaring the
refs they need, so a run through them configures itself; slice 6 (#770) completes the extensibility —
custom families declared through the surfaces, the `image` field kind, and the facet lift, at the end:

- **The record carries the pool**: `refs.pool` entries name a file by a content-relative path, the family
  and slot the entry sits in when placed, where it came from (`provided`, `generated`, `kept`, `external`),
  and its `tags` (#2561) — the per-entry dimension: free-form words a classification of the pool is
  recorded in, by form, by treatment, by any dimension a packet would select on. The words are the
  game's own vocabulary, open by design the way signature expressions are free-form beside the core
  vocabulary — the sort a game makes of its pool cannot be legislated here. Tags are written at filing
  (`add_ref`) or onto a standing entry (`tag_ref`: add, remove, or set whole — the verb a sort is
  recorded with, entry by entry), ride the run read (`run_pool`; a video entry's derived frames carry
  the video's), and are selectable: a run's pick naming a tag is fed every current entry carrying it.
  `refs.sample` names the sample source; `refs.ref_rules` and `refs.slots` ride in the shape from the
  start, empty until their slices land; `refs.fills` records the generated fills (slice 4, below).
  Records written before refs existed heal an empty pool on load.
  Refs stay out of the game data export — they are authoring material, like marks.
- **The plan is a catalog**: reference families (`dd.ref-families/1`, shipped in
  `depthdriver/catalog/ref_families.yaml` — identity, expressions, reactions, actions, states, detail)
  declare named slots per subject type, each slot carrying the words a fill run would need and a `core`
  mark. A game's own `depthdriver/ref-families.yaml` replaces a family whole by id or adds new ones.
  Against a pool, a slot reads **filled**, **gap** (core, empty), **proposed** (optional, empty) or
  **awaiting** (a generated fill waits there for the user's word, slice 4). Rank
  is structural: the identity family's slots are the primary references because the family is what it is —
  there is no primary flag.
- **Files live in the subject's folder**: a picture added from elsewhere is copied into
  `subjects/<type>/<id>/pool/` (Vira's ruling: copied; the studio's upload places it automatically
  through the same path). A picture already in the folder is named where it sits.
- **Surfaces**: the data layer's verbs (`add_ref`, `place_ref`, `remove_ref`, `seed_ref`, `tag_ref`, `ref_tree`) are
  reached as `dd data refs[-add|-tag|-place|-remove|-seed]`, the MCP `refs` tools, and the studio's References
  door on the subject page. `dd check` sweeps the pools (#737): an entry naming a missing file is a
  problem; a picture in a pool folder no entry names is a note.
- **Design changes** (#1100): a slot holds exactly one **current** entry — a slot names one depiction
  and selection feeds a slot's entries wholesale, so plurality inside a slot is ambiguity, not choice
  (extra pictures live in the loose pool or in other slots). Seating an entry in an occupied slot —
  through `add_ref`, `place_ref`, `seed_ref`'s filing or `approve_fill` — marks the previous occupant
  **superseded**: kept in the pool with the stamp, the writer and the replacing entry's path, never fed
  to a run (`run_pool` leaves superseded entries out) and never counted as filling its slot. A
  **design change** — the design prose set to new words (the facet and step fields in
  `data.DESIGN_FIELDS`: description, appearance, lore, shape), or a primary (identity) reference
  superseded or replaced — is recorded on the record (`refs.design_changes`: stamp, writer, what,
  detail) and stamps every other current entry `predates_design: <the change's stamp>`: a marker, not
  a deletion. The tree lists each slot's stale entries, `art_needs` surfaces them as picture needs,
  the fill sweep offers a stale slot again under the same worth rules as a gap, and the subject
  carries a soft dirty flag ("design changed", refreshed to the latest stamp) so a consumer reading
  the subject sees that it moved. Art filed after a change is of the new design and carries no stamp;
  a stale entry clears its stamp only by being superseded by a fresh picture or deliberately
  reseated. `dd check` also names a slot whose record holds two current entries.
- **Naming** (Vira's ruling on #726): the concept and copy word is **Situations**; the data/model name is
  `ref_rules` — hence the record key. Both were checked against the existing vocabulary (`scenario` is
  taken by `dd.scenario/1`, which is why Situations is not Scenarios); no collision.

Selection (slice 2, #766) — a run's reference pictures are **assembled**, in `data.refs.assemble_refs`,
from layers in order, and the run record says what happened:

- **The layers**: (1) the run's working pictures (the caller's own inputs — not references, they keep
  their place first); (2) **the per-request pick** — pool entries the user named for this run alone
  (`plan(pick=...)`, the studio run form's refs line, `dd run --pick`), spent with the run — a name
  may also be a tag (#2561), naming every current entry carrying it in pool order (a video's frames
  carry its tags, so naming a tag a video carries feeds its frames); an entry's own path or file name
  wins over a tag, so a word that is both names the entry; (3) **the
  associations** — the refs the run's own machinery declares (slice 5, below): the brick step's own
  declaration first, then the whole brick's, then the workflow's; (4) **subject rules** and (5) **type rules** — the
  Situations, below; (6) **the game default** — the subject's identity entries in the plan's own order (the
  identity family's slots in declaration order, pool order within a slot); (7) **the style lock's refs**,
  the floor. A picture named by two layers is fed once, credited to the higher layer. Within the
  subject's contribution the identity entries lead, because the first reference slot of a multi-ref run
  is read as the figure — the family's slots are the primary references as data, never a flag.
- **Suppressions stand over the whole assembly**: a recipe's `lock: false`, the solo override, and the
  review/segment/audio overrides zero every reference layer, exactly as they already zeroed the style
  refs — a pick under a suppression is refused in plain words rather than silently unfed.
- **Trimming replaces the bare refusal**: the ref layers fill the picture slots the working pictures
  leave; overflow drops from the bottom (style first, then the default, then the type's rules, then
  the subject's, then the pick) and every drop
  is named in the plan's warnings and in the record as dropped (the associations give up their refs
  after the rules and before the pick). The one refusal that stands: a run
  carrying no working pictures whose pick + identity alone outnumber the slots is refused in plain
  words naming the slot count — those refs must lead, and there is nowhere honest to put them.
  A picked video bends that refusal (#1585): fitting the video's expansion into the room is what
  the caller asked for, so the trim applies on the pick path too — the frames give up their tail
  in pool order, the default before them, every drop named, the fed frames' `derived_from`
  provenance standing as the record of what was used — and the refusal survives only for the
  pictures the caller named one by one beside the video, which alone outnumbering the slots still
  refuse. A `drop` may likewise name one derived frame of a picked video and wins for that frame
  alone; the both-ways refusal fires only when the same thing was named in the same voice (the
  video itself in both, or a frame the pick named itself).
  `drop` (the run form's "leave out of this run", `dd run --drop`) names refs to leave out of one run;
  the pool underneath is untouched. A pick naming no pool entry, a pick whose file is not there, a name
  in both the pick and the drop, and a drop naming nothing the run would be fed all refuse in plain
  words — a run never silently feeds, or silently fails to feed, a picture somebody named. A default
  entry whose file is not there is skipped with a warning (the pool sweep flags the entry itself).
- **The record**: every record a run feeds (the studio's used entries, the smoke ledger's request,
  `dd run`'s dry-run output) names each fed ref — its path, its file name, and **who chose it**
  (`pick`, `association`, `rule`, `default`, `style`; a rule's entries also carry `via` — `subject`
  or `type`, the level whose Situation chose them; an association's carry `via` naming who brought
  them — `workflow:<id>` or `brick:<id>`, with `/<step>` for a brick step's own declaration) — an entry's
  tags (#2561) riding along when it carries any, so the record shows the dimension a tag pick chose
  by — with the refs
  selected but not fed standing beside them as dropped. The pre-flight card shows the same assembly
  before the run (from `run-plan`, computed by the same `assemble_refs`), so what the card promises is
  what the run does.

Selection rules (slice 3, #767) — the **Situations**:

- **One shape at both levels**: a rule is `{"when": {...}, "use": [...]}`. `when` names the run it is
  for — a `step`, a `kind` of run, and/or a `workflow`, at least one; a run matches when everything
  named agrees (the assembly is told the run's step, its workflow's kind and its workflow, and only
  those). `use` names what the run is fed: families, or single slots as `family/slot`, in the order
  written; a family feeds its filled slots in the plan's order. The subject's rules live on its record
  (`refs.ref_rules`); a type's live in its declaration (`ref_rules` in `types/<id>.yaml`), so every
  subject of the type follows them. Matching rules speak in the order they are written, the subject's
  before the type's.
- **Writing is strict, running is tolerant**: a rule is validated when written — every name it carries
  is checked against the type's steps, the kinds of run, the workflows and the plan's families, and a
  refusal says in words what does not exist; an exact repeat of a rule already in the list is refused.
  At run time a rule naming a family or slot the plan no longer knows, or a picture whose file is not
  there, is skipped with a warning — the run is still made from the rest, and `dd check` flags the
  pool entry itself. A rule's pictures can be left out of one run by `drop`, like any other ref.
- **Surfaces**: the data layer's verbs (`set_ref_rules`, `add_ref_rule`, `remove_ref_rule`,
  `validate_rule`, `rule_words`, `rule_feed`) are reached as `dd data refs-rules`,
  `refs-rule-add` and `refs-rule-remove`, the MCP `refs_rules`, `refs_rule_add` and
  `refs_rule_remove` tools, and the studio References door's Situations editor. Every surface reads a
  rule the same way — as the sentence `rule_words` writes for it ("When the run is the Portrait step,
  use Expressions, then Identity.") with the pictures it would feed from the pool right now — and the
  editor previews a rule still being written in those same words before it is saved, so a rule's
  effect is read before it is kept, never after.

Gap generation (slice 4, #768) — **fills**: DepthDriver grows the tree from the subject's one
**sample source**:

- **Worth filling is computed, never stored** (`data.refs.fill_targets`): identity slots are always
  worth filling — identity leads every run that is fed references. Any other slot is worth filling
  only when something would consume it: a Situation on the subject or its type names the family or
  the slot, and the target carries that consumer in words. Naming a family or slot for one run is
  its own consumer — and the one way back into a slot whose last fill was rejected: a rejected slot
  is never re-offered by the sweep, so refilling one is always a deliberate act.
- **A fill is made with the machinery that already exists** (`drivers.ref_fill.run_fills`): identity
  slots through the views machinery — when the type has a step whose recipe declares `views:`, the
  view row for the slot frames the ask and the sample rides as the run's picture; every other family
  is a variant edit from the filled identity front when there is one, else the sample. A fill is
  always a picture *of the subject*, made from the subject.
- **Three gates, in order**: the checklist gate — the shipped `ref-fill` role in the starter's
  `style/checks.yaml` (exactly one subject, the facing the slot asks for, no text, no border), with
  the fill's own ask riding as prompt checks so the slot's contract is judged too; the repair chance
  — a fill failing a check the fix library can word goes through the tune loop before it reaches
  the user; and the user's gate — a surviving fill is recorded **proposed** and joins the pool only
  on approval. A fill the checks turn back (failed after its repair chance, or unjudged — unjudged
  is not a pass) is recorded as an **attempt** on the slot: the tree shows what was tried and what
  the checks said, and the slot stays a gap.
- **Approval is the default; auto-accept is the exception** (Vira's ruling on #726): a game's
  `refs.auto_accept` config names families whose clean fills land straight in the pool. **Identity
  never auto-accepts** — the reading drops it with a warning, and the settle checks the family's
  name again, so an identity fill waits for the user's word whatever the config says.
- **The record**: `refs.fills` rows carry the family and slot, the state (`proposed`, `approved`,
  `rejected`, `failed`, `unjudged`), the picture it made and the picture it was made from, the
  checks' verdict, the tune's outcome, a rejection's reason, and whether it landed by auto-accept
  or in practice mode. Fill pictures live in the subject's `refs/` folder; approving copies the
  entry into the pool as `generated`; rejecting keeps the picture there as the attempt record —
  it never joins the pool. Manual assignment (slice 1's verbs) remains the escape hatch throughout.
- **Surfaces**: the data layer's verbs (`fill_targets`, `record_fill`, `approve_fill`, `reject_fill`,
  `subject_fills`) are reached as `dd data refs-fill`, `refs-fills`, `refs-fill-approve` and
  `refs-fill-reject`, the MCP `refs_fill`, `refs_fills`, `refs_fill_approve` and `refs_fill_reject`
  tools, and the studio References door — where a waiting fill stands on its slot with its picture,
  and the run itself starts (on a background thread, cancellable, its progress in the payload).
  Practice mode runs the whole loop with generation and the reviewer faked; the fill stands
  proposed, marked simulated.

Associations (slice 5, #769) — a **workflow** or a **brick** declares the refs it needs, and a run
through it is fed them without anyone picking by hand:

- **The declaration** is a `refs:` key in the workflow's catalog entry or in the brick's file —
  the brick's own, or one step's, a step speaking for itself before its brick. It names
  `families` (the Situations' use-name grammar: a family, or one slot as `family/slot`), `files`
  (pictures the game keeps outside any subject's pool, named by content-relative path — a picture
  shared by every subject it is fed to), and/or `sets` (the game's named shared ref sets, below).
  A family feeds the subject's filled slots in the plan's order; whether a family plans for the
  run's type is judged per run, never at declaration time.
- **Named shared ref sets**: a game's config (`[refs] sets` in `depthdriver.toml`) names sets of
  shared pictures — a set is a plain list of content-relative picture paths. A set is the game's
  own vocabulary: an association may name one the game does not have (the declaration travels with
  the workflow or brick, the sets live with the game), and at run time that warns and feeds nothing
  rather than refusing the run.
- **Writing is strict, running is tolerant** — the Situations' split. Reading a declaration
  refuses in plain words when it names a family or slot that does not exist, an absolute file
  path, a non-picture file, or a key that is not families/files/sets. At run time a renamed
  family, a missing shared picture or an unknown set warns and the run is made from the rest —
  a stale association never breaks every run it rides. An association's refs can be left out of
  one run by `drop`, like any other ref.
- **Surfaces**: the data layer's verbs (`workflow_ref_declaration`, `brick_ref_declaration`,
  `associations_for_run`, `association_feed`, `association_words`, `all_associations`, `ref_sets`)
  are reached as `dd data refs-associations` (no selector surveys every workflow and brick;
  `--workflow`/`--brick`/`--step` reads one declaration; `--subject` shows what it would feed
  from that subject's pool right now) and the MCP `refs_associations` tool. The studio's
  pre-flight card shows the same assembly as a run's, and an association's refs are labelled
  there in words — the workflow or brick that brings them is named. Declarations are edited in
  their catalog and brick files; there is no studio editor for them, as there is none for a
  type's Situations.

Extensibility completed (slice 6, #770) — the plan itself becomes writable, and the pre-pool
notes become data:

- **Custom families through the surfaces**: a game declares its own families — or replaces a
  shipped family whole — through the data layer's verbs (`set_family`, `remove_family`,
  `families_with_origin`, `game_families`, `validate_family` in `data.refs`), reached as
  `dd data refs-families`, `refs-family-set` and `refs-family-remove`, the MCP `refs_families`,
  `refs_family_set` and `refs_family_remove` tools, and the studio References door's Families
  editor. Every surface writes the one file, the game's own `depthdriver/ref-families.yaml`;
  the shipped catalog is never written. Each family in force reads with its **origin** —
  `shipped`, `game`, or `game-replaces` — so a surface can always say whose word a family is.
  Removing a game family that replaced a shipped one restores the shipped family; a shipped
  family itself can only be replaced, never removed. A declaration is judged as strictly as
  the file always was: the shipped schema (ids, required keys, nothing extra) plus the game's
  own facts (its types exist; no slot twice), and a refusal says in words what does not fit.
- **The `image` field kind**: a type may declare a field of kind `image` — a facet field, a
  step field, or one nested in a group or a table column — for a picture the record names
  rather than holds (an item's icon source). The write path judges the value's shape: words
  naming a picture file (`.png`, `.jpg`, `.jpeg`, `.webp`), relative to the game's content
  folder — never an absolute path, because records are committed and shared and a machine's
  paths do not travel. Existence is `dd check`'s work, the same division the pools keep: the
  sweep (`image_field_problems`) names every image value whose file is not there. The studio's
  field editor renders an image field as its name with the picture it names beside it.
- **The facet lift**: before the pool existed, the audits gave subjects a hand-declared `refs`
  facet — `primary` and `pool` prose naming the subject's pictures in words. `lift_facet_refs`
  (reached as `dd data refs-lift-facet`, the MCP `refs_lift_facet` tool, and the References
  door's lift, offered whenever a subject carries the note) turns that prose into real pool
  entries: paths are read from the game's root the way the notes name them — a file names
  itself, a folder names every picture under it. The primary picture (an in-folder copy
  winning over an outside file with the same bytes) is filed as the identity front and seeded
  as the sample source; every other named picture joins the loose pool. A picture already in
  the pool — by its bytes, wherever the note names it from — is reported as already there,
  never duplicated; a path naming nothing on disk, or a folder holding no pictures, is
  reported as skipped with the reason. The lift is a report, not a refusal: one empty note
  never stops a run over many subjects. The facet itself is left as written — it stays
  harmless if never lifted, and the report says exactly what was taken from it.

Extensions after the six slices (shipped):

- **Motion references (#1213).** A pool entry may be a video (`.mp4`) — a subject's idle loops and
  walk cycles are references too — filed with `kind: video` on its entry, through the same surfaces
  as a picture (`add_ref`; `dd data refs-add`, MCP `refs_add`). A video fills nothing: the tree and
  the checks ask what a slot holds, and a video does not count. Seating one supersedes nothing and
  records no design change — it sits alongside the slot's pictures, displacing neither a picture nor
  an earlier video, and retiring one is a removal by hand. The video itself is never fed to a run; a
  run is fed pictures, so `run_pool` expands a current video entry into frames derived from it, in
  the video's own pool place. The pool, the tree and the sweep treat the video itself as a
  first-class file.
- **Signature expressions (#1215).** The expressions family's slots are a closed core vocabulary;
  beside them a subject may declare signature expressions of its own — free-form names the
  vocabulary cannot hold, the faces that are hers and no one else's — recorded in the record's
  `refs.slots`. A declared signature is a slot of that subject's expressions family for every
  purpose here: filing, the tree, Situations, fills. Only the expressions family takes signatures;
  a signature's name is checked for shape only, never for meaning. Surfaces: the data layer's
  `add_signature` / `remove_signature`, reached as `dd data refs-signature-add` and
  `refs-signature-remove` and the MCP `refs_signature_add` / `refs_signature_remove` tools.
  Removing a declaration leaves its pictures in the pool, reading with the loose pool.
- **Bulk ingest (#1246).** A harvested cell catalog — a CSV whose rows name a subject, a cell
  picture file and the cell's provenance — files into the subjects' pools in bulk
  (`ingest_cell_catalog`; `dd data refs-ingest`, MCP `refs_ingest`): every cell goes through the
  same path as `refs_add`, loose in its subject's pool, marked `external` with its provenance on
  the entry, and the report names each cell as landed, already there, or refused with its reason
  (no such subject, no picture at the path, a row naming no subject or no cell). One refused cell
  never stops the batch.
