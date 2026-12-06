# Scenario routing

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
   added, and how each workflow pick fits this PC's profile. Build list states decide the wording: Working,
   Untested, Broken, Not set up yet.
3. **Explain.** One plain card per route: "Makes a hero and outfits. Uses 3 bricks you have and 1 new one
   (Paper-doll). Pictures and 3D fit this PC; animation is not set up yet (arrives in M7)."
4. **Apply.** "Use this" adds what is missing to the game (types, includes, recipes), creates the subject
   outlines with their links, and opens the first step. Nothing generates until a step runs. It is a normal,
   reviewable change in the game repo.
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
- The same calls on the JSON API and, later, the MCP-style interface (mcp-server.md): an agent plans from the catalog,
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
