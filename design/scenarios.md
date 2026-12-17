# Scenario routing

Status: current plan

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

## 5.1 The idea

Contributors add features of five kinds: **subject types**, **bricks**, **workflows**, **nodes**
(ComfyUI packs and pipeline ops) and **art style packs** (style-packs.md). Over time the repo holds many ways to make
things. A user (or an agent) should be able to ask for an outcome in plain words ("an 8-direction hero with
swappable outfits", "a seamless dungeon floor with Wang edges", "a talking shopkeeper in the market") and get a
**route**: the combination of those features that reaches it on their machine, in their style.

## 5.2 Scenarios: the recipe book

A **scenario** is a small, contributable YAML file that names an outcome and the features that reach it:

```yaml
# scenarios/hero-8dir-outfits.yaml
schema: dd.scenario/1
id: hero-8dir-outfits
label: A player character, 8 directions, swappable outfits
asks: ["8 direction character", "top-down hero", "paper doll", "swappable clothes", "customizable player"]
makes:                          # the subject outlines it creates and how they link
  - {type: character, as: hero}
  - {type: equipment, as: outfit, many: true, link: {rel: worn_by, to: hero}}
uses:                           # features, each by id and major version
  types: [character@1, equipment@1]
  bricks: [turnaround-3d@1, paperdoll@1, motion-8dir@1]
  kinds: [still, edit, mesh, refine]   # workflow kinds; the game's or profile's pick fills each
  ops: [restack@1, sheet-pack@1]
styles: [any]                   # or the style packs it is known to work with
fits: [16gb]                    # profiles it has evidence for (benchmarks or marks); others: unknown
```

Scenarios live where bricks do: DepthDriver's `scenarios/` (generic, expanded on the fixture game in CI), the
game repo (`depthdriver/scenarios/`), and later packages.

## 5.3 How DepthDriver picks or suggests a route

1. **Match.** The request is matched against `label` and `asks` (keywords and synonyms; an optional local model
   may rank later, never required, never a cloud call). The studio shows up to three matches.
2. **Resolve.** For each match: which types, bricks, ops and workflow kinds the game already has, which would be
   added, and how each workflow pick fits this PC's profile. Build list states decide the wording: Marked
   working, Marked broken, Not marked yet, Not set up yet.
3. **Explain.** One plain card per route: "Makes a hero and outfits. Uses 3 bricks you have and 1 new one
   (Paper-doll). Pictures and 3D fit this PC; animation is not set up yet (arrives in M7)."
4. **Apply.** "Use this" adds what is missing to the game (types, includes, recipes), creates the subject
   outlines with their links, and opens the first step. Nothing generates until a step runs. It is a normal,
   reviewable change in the game repo. The preview sheet that comes first is §5.8.
5. **No match.** The closest scenarios plus "Start from a type" (today's flow). A missing scenario is a
   contribution prompt, not a dead end.

A route is either a contributed scenario or clearly labeled "Built from parts, untested together"; DepthDriver
never *silently* composes an untested route. **Free assembly is never blocked** (question 28, decided as option
b with Vira's condition): the "untested together" label is community-standard information, not a gate. A user who
wants to assemble their own route from any parts gets it, with the label and nothing in the way: no confirmation
wall, no refusal. Contributed scenarios are the recommended, tested routes; building your own is always
available.

## 5.4 How agents use it

- `dd scenarios find "8 direction hero"` returns matches with their resolve report as JSON.
- `dd scenarios apply hero-8dir-outfits --name "Wren"` does step 4 and prints what changed.
- The same calls on the JSON API and the MCP tools (§5.9): an agent plans from the catalog,
  asks the user to pick, applies, then works the Build list.
- Agents may propose a new scenario as a PR when parts they combined got Working marks.

## 5.5 Quality signals

Scenarios carry evidence: `fits` and quality come from benchmark runs or opt-in summaries of Working marks from
games that applied them. Benchmarks (benchmarks.md) can have a suite per scenario.

**Anecdotal notes are allowed** (question 31, Vira's change). An author may add notes from their own experience
("works well for 8-direction heroes on my 12 GB card"), and the studio always shows them under an **Anecdotal**
label, apart from measured evidence and never counted in `fits` or in any score:

```yaml
notes:
- {anecdotal: true, by: "author name", text: "Looked good with the painted pack; pixel pack needed two tries."}
```

## 5.6 The format, precisely

§5.2 is the shape; this section pins the rules the loader, `dd check` and every surface share.

- **File and schema.** One scenario per YAML file: `scenarios/<id>.yaml` in DepthDriver,
  `depthdriver/scenarios/<id>.yaml` in a game. The format is `dd.scenario/1`; the implementation ships it
  as `schemas/scenario.schema.json`, next to the other catalog schemas.
- **Fields.**
  - `schema` (required): `dd.scenario/1`.
  - `id` (required): lowercase words joined with hyphens, unique within a tier.
  - `version` (required): the scenario's own semver. A minor may add outlines, asks or notes; a major may
    change what a route builds. A scenario is named as `id@major`, like a pack reference.
  - `label` (required): the outcome in plain words, one line; it is the route card's headline.
  - `asks` (required, at least one): phrases a person might type for this outcome; §5.7 matches on them
    and on `label`.
  - `makes` (required, at least one): the subject outlines Apply creates. Each names a `type`, an `as`
    (the name this outline goes by inside the scenario, unique within it), optional `many: true`, and an
    optional `link` (`rel` plus `to`, the `as` of another outline in the same scenario). The relation
    must be one the two types allow.
  - `uses` (required): the features the route needs. `types`, `bricks` and `ops` are `id@major` pins —
    the pin rule is bricks.md §1.4: the newest version the pin accepts wins. `kinds` are bare
    workflow-kind names from the workflow catalog: a kind is a slot the game's or the profile's pick
    fills, so kinds carry no version. Every type named in `makes` is also pinned in `uses.types`, so the
    version of everything a route builds is stated in one place.
  - `styles` (optional): style pack refs (`id@major`) the scenario is known to work with, or `[any]` to
    claim it works with any pack. Absent makes no claim; §5.7 words the cases differently.
  - `fits` (optional): hardware profile ids with measured evidence (§5.5). Absent means no measurements
    anywhere.
  - `notes` (optional): anecdotal notes, §5.5.
- **Two tiers, like bricks and packs.** A game's own `depthdriver/scenarios/` is found first, then the
  shipped `scenarios/`; a game file with the same id replaces the shipped one whole — files are never
  merged. Packages (bricks.md §1.7, tier 3) come later (§5.11).
- **Broken files.** A scenario file that will not load is listed under `broken` with the reason in plain
  words on every list surface, and never breaks the list — the style-pack rule (style-packs.md §6.3).
- **Validation.** `dd check` reports, in plain words and naming the scenario: a pinned id that exists in
  no tier; a pin no available version satisfies; a workflow kind the catalog does not have; a style ref
  no pack answers; a `makes` type missing from `uses.types`; a `link` naming an `as` the scenario does
  not define, or a relation the two types do not allow; an empty `asks`. A scenario with problems still
  lists, with its problems, so a contributor can find and fix it. Problems in the file itself (it cannot
  be read as a route) stop that scenario being applied; features that are simply missing do not — they
  resolve as Not available (§5.7).

## 5.7 Matching and resolve, precisely

Matching (question 29: keywords by default, a local model optional later, never a cloud call):

- The request is compared with each scenario's `label` and `asks` as words: case-insensitive, whole
  words and whole phrases. An `asks` phrase that appears whole in the request is the strongest signal.
- Ranking is deterministic, so the studio, the CLI and an agent reading JSON see the same matches in
  the same order: more matched asks first, then a label match, then measured evidence for the user's
  profile, then id order. Up to three matches are shown (§5.3); no match falls back to §5.3 step 5.
- A local model may re-rank those same candidates when one is available; it is never required, and it
  is out of the first build (§5.11).

Resolve runs one scenario against one game and one profile, and sorts every feature it names into
four buckets, each entry named in plain words:

- **You have this** — the pin is satisfied by the game. For a kind: a workflow of that kind is the
  game's or the profile's pick.
- **Would add** — the feature exists in a tier but is not in the game; Apply would add it.
- **Different version** — the game has the id, but not at a version the pin accepts; or Apply would
  have to write a file that already exists with different contents. Both versions are named. Apply
  never overwrites a game's differing file silently: the card asks, in plain words — keep yours, and
  the route is labeled "Built from parts, untested together" because it no longer matches the tested
  scenario; or take the scenario's, previewed like every other Apply change. Where two versions can
  live side by side (a brick the new type includes at `@1` while another type includes it at `@2`),
  resolve says so and there is no conflict.
- **Not available** — the id exists in no tier. The route still shows, naming what is missing; Apply
  adds everything else, and the steps that needed the missing piece arrive on the Build list as
  "Not set up yet" rows. Nothing is silently dropped.

Fit, worded on the card (§5.8):

- **Kinds:** one line per kind — the workflow the pick would use and its Build list state (Marked
  working, Marked broken, Not marked yet, Not set up yet), as §5.3 step 2 already requires.
- **Styles:** the game's active pack is one the scenario lists → "Known to work with your style
  (Pixel art)". The scenario lists other packs → "Known to work with Painted; your game uses Pixel
  art — untested together", and the route carries the untested label. `styles: [any]` → "Works with
  any style pack". Absent → no style line: no claim was made.
- **Profiles:** the user's profile is in `fits` → "Measured on a PC like yours (16 GB)". It is not →
  "No measurements on a PC like yours yet". Either way it is information, never a block (question 28).

Scenarios are routes, not layers: applying a second scenario reuses the types and bricks the game
already has (they resolve as "You have this"), and `makes` always creates fresh outlines — applying
the same scenario twice makes a second hero, which is a feature (a second player character), not a
duplicate to suppress.

## 5.8 The studio: the route card and Apply

- **Entry.** The new-subject flow gains a second door beside "Start from a type": "Start from a
  scenario", with one text field ("What do you want to make?") and the match list under it. (Decided
  2026-12-06, §5.10: routes live here only for v1 — they are not surfaced from the Build list.)
- **The card** — one per match, up to three, all of it rendered from the one resolve report (§5.9):
  1. the `label` as the headline;
  2. "Makes …" — the outlines in plain words ("Makes a hero, and outfits worn by the hero");
  3. the have/add line, §5.3's sentence kept as the pattern ("Uses 3 bricks you have and 1 new one
     (Paper-doll)"), with anything conflicting or not available named on its own line;
  4. one line per workflow kind (§5.7);
  5. the style and profile fit lines, when they say something;
  6. measured evidence, then the anecdotal notes under their **Anecdotal** heading (§5.5) — the two
     are never merged;
  7. the route label, when it applies: "Built from parts, untested together";
  8. "Use this".
- **Apply preview** (question 30, decided): "Use this" first shows a sheet listing every file Apply
  would add or change (types, brick includes, recipes, subject records) and every subject it would
  create, with the §5.7 conflicts called out as choices. Confirming writes it all as one reviewable
  change in the game repo and opens the first step of the first subject. Nothing generates until a
  step runs (§5.3). In practice mode the same preview shows, and the writes land in the practice
  area, like other practice picks.
- **Free assembly** (§5.3): the same screen offers building a route from any parts, labeled "Built
  from parts, untested together", with nothing in the way — no confirmation wall, no refusal.

## 5.9 The agent surface

One resolve report object sits behind every surface — in spirit `{scenario, makes, have, would_add,
conflicts, not_available, kinds, styles, fits, label}`; the implementation pins the exact shape — so
what an agent reads is what the user's card says.

- **CLI.** `dd scenarios` lists the catalog (the game's tier first, `broken` included; each entry
  carries id, label, version and source). `dd scenarios show <id>` prints one scenario with its
  resolve report for this game. `dd scenarios find "<words>"` prints the matches with their resolve
  reports as JSON (§5.4). `dd scenarios apply <id> --name "<name>"` does §5.3 step 4 and prints every
  file it wrote; `--dry-run` prints the files it would write and writes nothing.
- **JSON API.** The same four calls; they are what the studio itself uses.
- **MCP** (mcp-server.md conventions; a write tool needs `--write`):

| Tool | Args | Result |
|---|---|---|
| `scenarios` | `limit?`, `offset?` | The catalog, paged, the game's tier first, with `broken` — the `packs` pattern. |
| `scenario` | `id` | One scenario by id, refused in plain words when no scenario answers it — the `pack` pattern. |
| `find_scenarios` | `query` | Up to three matches, each with its resolve report. |
| `apply_scenario` | `id`, `name`, `dry_run?` | The file list and, unless `dry_run`, the change itself. Needs `--write`. |

An agent's flow (§5.4): plan from the catalog, `find_scenarios` for the user's words, let the user
pick from the same cards the studio shows, `apply_scenario`, then work the Build list.

## 5.10 Decisions

*The design was completed on 2026-12-06 (PR #70); §5.1–§5.5 are the original sketch, and §5.6–§5.9
pin the details.*

**Already decided by Vira** (design-questions.md): question 28 — routes are built from scenarios
first, plus routes assembled from parts labeled "untested together", and free assembly is never
blocked; question 29 — matching is keywords by default, a local model optional, never a cloud call;
question 30 — "Use this" may add types, includes and recipes and create the subject outlines, as a
reviewable change with a preview of every file; question 31 — `fits` and quality come only from
measured evidence, plus anecdotal notes an author may add, always labeled.

**Decided by Vira on 2026-12-06** (the open questions in the first draft of this section, each
settled as recommended): provenance — each subject Apply creates records
`scenario: <id>@<version>`, shown on its page and never acted on yet; a "Might need a look" when
the scenario's major changes, like bricks (bricks.md §1.4), can follow once scenarios actually
revise in the wild. Where routes live — the new-subject flow only for v1; a route is picked when
starting something, and the Build list stays for working what you have. The first shipped
scenario — the shipped catalog stays empty: no bricks ship yet, so no shipped scenario could
fully resolve, and a shipped route that cannot resolve teaches users that routes are broken; a
fixture scenario in the minigame proves the format in CI (§5.2) until the first bricks land.

**Design decisions, taken from the repo's own conventions:**

| # | Decision | Follows |
|---|---|---|
| R1 | Two tiers with whole-file shadowing; broken files listed with plain-words reasons, never breaking the list | bricks.md §1.7, style-packs.md §6.3 |
| R2 | Features are pinned `id@major`, newest accepted version wins; workflow kinds are unpinned slots | bricks.md §1.4, style-packs.md §6.3 |
| R3 | Matching and ranking are deterministic and identical on every surface | The repo's deterministic plans and exports; agents and the studio must agree |
| R4 | Apply never overwrites a game's differing file silently; a version difference is a previewed choice, and keeping yours relabels the route untested | Question 30's reviewable change; §5.3's never silently compose |
| R5 | One resolve report behind the CLI, the JSON API, MCP and the studio card | mcp-server.md's parity between surfaces (the pack tools mirror the studio card) |

## 5.11 The first implementation

One slice, scoped like the style-packs build:

- `schemas/scenario.schema.json`, the two-tier catalog load, and broken-file listing.
- `dd check` validation (§5.6).
- Keyword find and resolve reports (§5.7) behind `dd scenarios` (list, show, find), the JSON API,
  and the MCP read tools (`scenarios`, `scenario`, `find_scenarios`).
- The studio's scenario door, route cards and Apply with the preview sheet (§5.8); CLI apply and
  the MCP `apply_scenario` write tool beside them. Apply stamps each subject it creates with its
  `scenario: <id>@<version>` provenance, shown on the subject's page (§5.10).
- One fixture scenario in the minigame game, expanded in CI (§5.2), with the minigame e2e walking
  find → card → apply. The shipped catalog ships empty in the first build (§5.10) — the fixture
  is the only scenario.

Deliberately out of the first build, recorded so they are not silently dropped:

- Packages as a third tier — later, with the bricks packages work (bricks.md §1.7).
- Local-model ranking (question 29) — the keyword matcher is the first build's matcher.
- Benchmark suites per scenario, and opt-in Working-mark summaries feeding `fits` (§5.5) — in the
  first build, `fits` is what the author measured on their own runs; the collection machinery is a
  benchmarks topic (benchmarks.md).
- Authoring or editing scenarios in the studio — scenarios are contributed as files, like bricks
  and packs.
- Anything that acts on provenance — the stamp is recorded and shown (§5.10), but nothing reads
  it yet; a bricks-style "Might need a look" on a scenario major change can follow.
- Surfacing routes from the Build list — decided against for v1 (§5.10).

## 5.12 Setup generates the starters (issue #1935)

The shipped catalog still ships empty (§5.10 stands: it is DepthDriver's own tier, and no
shipped scenario could fully resolve before the first bricks land). A new game is not left
with an empty list, though: `dd init` generates one **starter scenario** per type the game is
set up to make, into the game's own tier (`depthdriver/scenarios/starter-<type>.yaml`). The
ruling is Vira's, 2026-12-13: "Starters for setting up based on the project configuration is
what I had in mind."

Three configuration facts pick the starters, all of them standing in the game at setup time:

- **The types** the game is set up with (the config's `[types]` order, as init picked them) —
  one starter each. It makes one outline of its type and pins that type at its own major.
- **The style pack** the config names (`[style] pack`) — the starter's `styles` is that pack.
  A game naming none gets the standing default, `[any]`; a game naming one DepthDriver cannot
  find gets the same default, and setup names the miss in plain words as it writes.
- **The capabilities each type declares** (its steps' `needs`) — each names what the type's
  pipeline makes, and the starter's workflow kinds are the kinds that make those things, in
  the run layer's own words (pictures, panels and views are made by `still` workflows, clips
  by `video`, sound by `audio`, a mesh by `mesh`). A capability with no kind word is not named
  as a kind.

Two disciplines keep the generated files honest:

- **No invented evidence.** A starter never carries `fits`: measurements are evidence (§5.5),
  and generation has none. Its bricks and ops lists are empty — a generic starter pins only
  what the configuration itself states.
- **A standing file is the game's own.** Generation writes only files that do not already
  stand, so re-running setup fills in the starters of types picked since and never overwrites
  one the owner edited — the `dd init` rule for every starter file. (The generated agent
  skills, #1802, regenerate when setup changes because they are instructions to an agent;
  scenarios are game content, so the init rule governs them instead.) Each candidate is
  validated before it is written, so setup never writes a scenario its own `dd check` would
  name; one that would not validate is skipped and named in setup's report.
