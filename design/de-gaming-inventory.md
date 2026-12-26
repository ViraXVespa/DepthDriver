# De-gaming inventory: every place 'game' is the default framing, classified

Status: record

The audit child of issue #1784 (programme #1786). Measured at main
`05497790f` (2026-12-24) with `git grep -i -E '\bgames?\b'` over the
tracked tree. The Author's decision the audit serves (Vira, t38u):

> we'll want to rework things so 'game' isn't the default thought here.
> Some people will use it just for creating scenes and video stuff (art
> creation and character consistency) with no game related work or
> language being required. The same game systems will be useful in
> workflows like that, but they'll need to be oriented for what the user
> wants.

## The target word, and compatibility

- **Target word: "project".** The audit's acceptance asked for the
  wording to be proposed for the Author to confirm; the standing record
  has since settled it — #1790's derivation record (2026-12-14) states
  the target word 'project' as settled via #1785/#1794, and the init
  walkthrough's approved v1 toggle list (#1783) is already drawn in
  project language. This inventory classifies against 'project' and
  does not re-open the word.
- **Compatibility:** existing config files, flags and scripts keep
  working — aliases or migration as decided; #1785's record states the
  approach settled in substance by the #1948 ruling recorded on #1786.
  Every rewrite classification below is read under that approach: a
  renamed user-facing surface keeps its old form working as an alias
  until a later, separately-decided removal.

## The count, by area

| Area | Occurrences | Note |
|---|---|---|
| `depthdriver/` | 2,944 | code, copy and identifiers together |
| `tests/` | 2,666 | follows the code it tests; not classified independently |
| `design/` | 643 | mixed: product design vs the shipped game's own records |
| `docs/` | 339 | user- and agent-facing documentation |
| `tools/` | 126 | repo tooling |
| `CHANGELOG.md` + `changelog/` | (standing history) | append-only; not counted into the rework |

The 2026-12-13 count on #1784 read ~6,300 at `cd565a6`; the framing
has thinned since (the README's lead among it) but the load-bearing
surfaces — CLI, config, the core type — stand as they stood.

## Classification key

- **rewrite** — user-facing framing that assumes a game; rework to the
  project framing.
- **stays** — a game-specific feature that stays game-named but is not
  the default.
- **identifier** — an internal identifier; keep, alias, or rename per
  compatibility needs.
- **history** — changelog and landed records; append-only, untouched.

## Surface 1 — CLI names and flags (rewrite, aliases kept)

The flag every command takes is `--game`, and the environment variable
is `DD_GAME` (112 occurrences of `"--game"`/`DD_GAME` across
`depthdriver/`). Specimens:

- `depthdriver/cli/main.py` — `--game` on the subjects, data, img and
  sibling subcommands (lines 1523–1611 and throughout); 31 occurrences
  of "your game"/"the game" in the file's user copy.
- `depthdriver/audio_ingest.py` — `--game` on fourteen subcommands,
  help text "the game folder (default: search upward from here)".
- `depthdriver/mcp/cli.py` — `--game` in `_MCP_FLAGS` and its copy
  ("`--game DIR mcp` is still the mcp command").

Classification: **rewrite** — `--project` and `DD_PROJECT` become the
stated forms; `--game` and `DD_GAME` keep working as aliases under the
compatibility approach. The flag's help text ("the project folder") is
rewritten with it.

## Surface 2 — the core type and its loaders (identifier)

The object every command works on is the class `Game`
(`depthdriver/config/load.py:41`), loaded by `load_game`, found by
`find_game`, its absence raised as `GameNotFound`
(`depthdriver/config/find.py:15,52`). The parameter name `game`
threads through the codebase's signatures — `effective_uses(game,
profile)` (`depthdriver/config/uses.py:217`) is the standing specimen
at the newest surface. The heaviest files by count are the data and
agent surfaces: `data/refs.py` 161, `data/__init__.py` 133,
`data/cli.py` 121, `mcp/server.py` 133, `cli/main.py` 165,
`catalog/scenarios.py` 107, `config/load.py` 78, `core/store.py` 53.

Classification: **identifier** — the deepest and most mechanical
class. The inventory's recommendation to the split: rename at the
user-facing boundary first (surfaces 1, 3–6), and take the identifier
rename as its own late piece with compatibility aliases
(`Project = Game`, `load_project` beside `load_game`) so external
importers — the connector client among them — keep working while the
tree moves.

## Surface 3 — config file, keys and the scaffold template (rewrite)

- The config file's own name, `depthdriver.toml`, is already neutral —
  **keep**; no config *key* is game-named (the schema's tables are
  `paths`, `types`, `storage`, `export`, `style`, `generation`,
  `models`).
- The framing lives in the scaffold template
  (`depthdriver/templates/project/depthdriver.toml`): its header "DepthDriver
  game config", `[paths] export`'s comment "what the game reads",
  `[style]`'s "Game-wide style lock", the default style prompt "Game
  art, one clear subject…", the story-scene lock's negative carrying
  "game sprite", and the coverage comment "What the game already
  uses". Classification: **rewrite** — the template's comments and
  default values are the first copy a new project reads.
- The template directory itself is `depthdriver/templates/project/` — the
  only built-in template is named "game". Classification: **rewrite**
  (the directory is internal, but its name is the scaffold's identity;
  rename to `templates/project/` with the lookup carried so a tree
  mid-flight keeps scaffolding).

## Surface 4 — Studio copy (rewrite)

341 occurrences under `depthdriver/studio/` (source in
`studio/app/src/`, the built `dist/` follows the source at build
time). The Studio is the plain-words human surface; its copy assuming
a game is user-facing framing in the strongest sense. Classification:
**rewrite** in the source; the dist is regenerated by the Studio
build, never edited by hand.

## Surface 5 — MCP tool descriptions (rewrite the descriptions)

`depthdriver/mcp/server.py` carries 133 occurrences; the tool
descriptions are agent-facing copy — the surface an agent reads to
conceptualize the work — and they frame the store as a game's.
Classification: **rewrite** the descriptions and the service's
framing copy; the operation *names* are identifiers (surface 2's
class) and move only with that piece.

## Surface 6 — docs (rewrite; #1790's terrain)

339 occurrences under `docs/`. The README's lead already stands
reoriented ("Games are the flagship vertical" — the form #1790's
ruling prescribes: the flagship proof stays game-first, presented as
one output path among several), landed with the marketing rework.
What remains is the working documentation: `docs/QUICKSTART.md`,
`docs/CLI.md`, `docs/CONFIG.md`, `docs/AGENT-START.md`,
`docs/SETUP.md` and their siblings, where the reader is still walked
through "your game". Classification: **rewrite** — carried by #1790
(the docs reorientation), named in the split below so #1785's
acceptance does not double-claim it.

## Surface 7 — design docs (split by subject)

643 occurrences under `design/`. Two populations:

- Product-design docs whose framing is the tool's own —
  `design/mcp-server.md` (54), `design/scenarios.md` (34),
  `design/story-scenes.md` (55): **rewrite**, riding #1790's
  reorientation.
- Records of the shipped game's own work — `design/roadmap.yaml`
  (75; its subject is the shipped game's release), `design/game-data.md`
  (75), `design/dialogue-choices.md` (60), the baseline records:
  **stays/history** — these describe a game that exists; their 'game'
  is a fact, not a default.

## Surface 8 — error messages and refusals (rewrite with their surfaces)

The target form already stands in the tree: `GameNotFound`'s message
reads "not a DepthDriver store. Start one there with: dd init …" —
the store framing, no game assumed. What remains game-framed is the
help and refusal copy riding surfaces 1 and 3 ("the game folder",
init's and doctor's game-first wording). Classification: **rewrite**,
in the same pieces as the surfaces that carry them; no separate
sweep.

## Surface 9 — genuinely game-specific (stays)

- `dd godot` and the Godot delivery line (`depthdriver/godot/`,
  `depthdriver/export/godot/`, the `godot` export target beside
  `plain-files`): a delivery target a project chooses, not a default.
- The starter content types `enemy`, `sub-boss`, `boss`, `projectile`
  and their recipes: content a project opts into through `types.order`,
  not framing the tool assumes.
- The demo and showcase's made-up game: a specimen, named as one.

Classification: **stays** — game-named, reachable, not the default
thought.

## Surface 10 — tests (identifier, rides the code)

2,666 occurrences under `tests/`. Test code names what it tests: it
moves with surfaces 1–2 in their pieces, and its fixture names (a
fixture game is a specimen) stay where they are specimens.
Classification: **identifier**, no independent piece.

## Overlap, stated so the work isn't duplicated

- **#825 / #826** (positioning and spec/roadmap framing) set the frame
  the README already carries; this rework matches it and takes no
  second pass at those surfaces.
- **#1743** (project-name leakage) is the other axis — other projects'
  names on public surfaces, not the word 'game'; untouched here.
- **#1790** carries surfaces 6 and 7's product half (docs and design
  framing) as its own card; the split below names it as a piece so
  the two cards' acceptances stay disjoint.

## The proposed split of #1785 into reviewable pieces

In order; each piece is one PR-class body of work under #1785 unless
it already stands as its own card:

1. **CLI surface** — `--project` + `DD_PROJECT` stated, `--game` +
   `DD_GAME` aliased; help and refusal copy (surface 1, 8). Rides
   with the init/doctor slices where they share the flag.
2. **Template and config copy** — the scaffold template's comments and
   defaults, the `templates/project/` → `templates/project/` rename
   (surface 3).
3. **Studio copy** — the source wording pass; dist rebuilt by the
   Studio build (surface 4).
4. **MCP descriptions** — the server's agent-facing copy (surface 5).
5. **Docs and design framing** — #1790, already its own card
   (surfaces 6, 7).
6. **Code identifiers** — the `Game` family (`Game`, `load_game`,
   `find_game`, `GameNotFound`, the `game` parameter) to the `Project`
   family, aliases kept for importers; last and largest, taken only
   when pieces 1–5 have made the boundary read 'project' (surface 2).

#1785's acceptance is met when pieces 1–5 stand landed and piece 6
stands either landed or explicitly deferred on #1785's face with its
ground — the acceptance's own words bind user-facing naming, init,
Studio copy, docs and config; the identifier rename is the inventory's
recommendation, weighed there.
