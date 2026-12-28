# Credited-repo approaches

Status: record

The design record for issue #1807: what DepthDriver studied in the
repos on its thank-you page, the two-route pattern the approaches
were reincorporated under, which part of the local review system
makes each judgment on the local route, the gaps that study named,
and the Author's six answers that govern the family. The thanks
themselves stand in `docs/credits.md`; the per-repo research notes
were written at the study and live with the research record — this
document is the synthesis that stands in the repo. SpriteKiln's
own study stands in `docs/design/inspirations.md`; this record is
the whole set's.

## The ask

The Author's ask (2026-12-13, on #1807): ingest the repos on the
Special Thank You page for useful insight, details, or approaches
to reincorporate into DepthDriver. Understanding how an agent
would use those repos to create different game types should make
clear how the approaches should be implemented here. As much work
— and as many approaches — as possible should be driveable both
through DepthDriver's local AI systems and by a standalone agent's
own image and video generation tools. The biggest surface
divergence between the two routes is the level of control
available for asset generation: the local route can route inputs
in ways an agent's tools cannot.

Her clarification: the fully agentic route sets things up through
prompting and editing, using the decision-making and editing steps
an agent can make; the local AI then runs that same process
automatically, using its finer-grained tooling. The agent-defined
process is a **design pattern** both routes are built around, not
a saved recipe the local AI replays. On the local route, the
agent's judgment calls are made by DepthDriver's existing local
tuning review system.

## The pattern

Every approach is a step sequence of five kinds:

- **decide** — a judgment.
- **prompt** — a generation ask.
- **edit** — a targeted change to an existing picture.
- **code** — deterministic processing; the same in both routes.
- **check** — a measured gate; the same in both routes.

| Step kind | Agent route | Local-AI route |
|---|---|---|
| decide | The agent decides by looking. | The local review system decides (map below). |
| prompt | The agent prompts its own image/video tools. | The same ask runs as a ComfyUI workflow with finer inputs. |
| edit | The agent edits with its own tools — no masks, ControlNet, seeds or LoRA. | The same edit runs as a workflow step with the finer inputs the route offers. |
| code | Identical. | Identical. |
| check | Identical. | Identical. |

Planning the success routes for the limited-tooling case is what
lets the local route leverage its tuning fidelity: an approach
that only works with fine control was not planned, it was
assumed.

## The repos, their licences, and what was taken up

The credit rule, per repo by licence: MIT and Apache-2.0 work is
adaptable with attribution. **SpriteKiln is GPL-3.0: ideas only —
no code or workflow JSON reuse** (the standing rule, also in
`docs/design/inspirations.md`). GameFactory-3A's `third_party/`
folder carries its own licences, read separately where anything
there is ever taken up. Nothing in this record copies third-party
code; it names approaches and where they live.

| Repo | Licence | Taken up |
|---|---|---|
| agent-sprite-forge | MIT | An agent-driven sprite workflow, studied in the open; partly adopted already — its line runs into the anchor approach (#1809). |
| awesome-gamedev-agent-skills | Apache-2.0 | A map of the gamedev agent-skills neighbourhood; its eval format adopted already (the MCP evals' shape). |
| GameAssetStudio | MIT | Several QA/ingest pieces adopted already; the per-pattern records stand in `docs/credits.md` (the OKLab palette lock, the frame-level repair forms, atomic world-kit exports, the MCP surface's organization and camera profiles). |
| MarkovJunior | MIT | Probabilistic rewrite rules as a generation method; the rewrite rules adopted already (`imaging/rewrite.py`'s line). |
| WaveFunctionCollapse | MIT | The constraint-collapse algorithm itself; DepthDriver's tile work (`wfc`, `wfc-sample`) is a clean-room implementation on this line. |
| GameFactory-3A | Apache-2.0 | A whole game-generation factory, studied for its shape; nothing adopted yet. |
| pixel-art-fixer | MIT | Pixel-art cleanup as a published practice; the gridfix line adopted already (#1810's terrain). |
| spritecast | MIT | Sprite generation architecture; adopted in guidecheck (#1811's terrain). Its LICENSE file was read at this study. |
| SpriteKiln | GPL-3.0 | Ideas only, never code or workflow JSON — its study stands in `docs/design/inspirations.md`. |
| Spine-AI-Generator | (read at #1975) | Added to the thank-you set by the Author 2026-12-13; its ingest is #1975: the three-mask part model (ownership / erased / hidden) for paper-doll layering, occlusion inpainting discipline, occlusion-inferred hierarchy with shared seam weights, per-stage retrying quality gates — feeding the paper-doll approach (#1814). |

## The child set

The approaches stand as the child set #1808–#1817 plus #1820,
each written with the agent route, the local-AI route, and which
part of the local review system makes each judgment, with gaps
named. Standings read 2026-12-26:

| Card | Approach | Standing |
|---|---|---|
| #1808 | Route-neutral media step contract: one request/record for agent tools and local workflows | closed — its design record is `design/generation-backends.md` |
| #1809 | Approved anchor still on both routes: takes, choose, one-change edit, approve | closed |
| #1810 | Pixel art by ruler: planned size from a picture, redraw, grid read-back | closed |
| #1811 | Guide-render redraw as an agent-route step: guide packs, fit-back, redraw turns | closed — its design record is `design/guide-redraw.md` |
| #1812 | Motion from the anchor: prepared clip input, prompt contract, register back | closed |
| #1813 | Scenes and maps as data first: layout guide, layered bundle, edit-locality check | closed |
| #1814 | Paper-doll equipment layers on both routes | closed |
| #1815 | Scene, storyboard and video clips: one directing envelope per clip | closed |
| #1816 | Look lock: genre/camera profiles and art-direction review checks | open — grouping 27's course |
| #1817 | Project asset plan: placeholders first, use/genre checklists, skill routing | closed |
| #1820 | Style packs set up the local model stack automatically | open — grouping 27's course |
| #1975 | Spine-AI-Generator ingest (family addition) | closed |

Suggested order stood on the parent: #1808 first (every other
child uses its contract), then #1809, then the rest in any order;
#1817 feeds #1802 (project-aware agent skills, landed).

## The local review system — what makes DECIDE automatic

- `drivers/review.py` — VLM pass/fail review in ComfyUI. Role
  checklists in `style/checks.yaml` (one check per ask, optional
  checks, regions such as feet/thighs, filtered views from
  `style/filters.yaml`); prompt clauses become checks (p-/n-);
  the fix library words the correction; unanswered checks are
  "unjudged", never a pass. `describe()` reads what a reference
  shows.
- `drivers/tune.py` — the edit-until-pass loop: correction-only
  edit prompt, seed+N per turn, a repeated miss edits the newest
  still, rebuild-flow roles stop instead of editing, holds on
  unjudged, silhouette drift notes against the source, report.
- `drivers/proportion.py` — silhouette measures against
  per-asset bands; fail ids map to the fix library.
- `imaging/guidecheck.py` — fit a frame back onto its guide
  render (overlap, bbox, centroid, worst 3x3 cell).
- `imaging/animqa.py` — foot-slide, loop seam, palette/accent
  drift, stray islands, collage detection, game-scale
  readability.
- `imaging/gridfix.py` — grid confidence. `imaging/seamproof.py`
  — tile seams. `depthdriver/notproven/__init__.py` — what was not proven.
- `drivers/ref_fill.py` — fills judged before entering the pool;
  identity waits for a person.

## The gaps the study named

Each gap is keyed to the child that carries it; each child's own
record carries its disposition — several stand written down as
not proven in the owning checkers' lists, in the family's
standing form, rather than cured on paper.

1. Ranking among several passing takes (#1809).
2. Same-character judgment between two pictures (#1809, #1811,
   #1812, #1814, #1816).
3. A redraw-against-guide turn type in the tune loop (#1811).
4. Handedness/asymmetry judgment before mirroring (#1811).
5. Action-intent check on clips, and frame-in-sequence editing
   (#1812).
6. Edit-locality check (#1813).
7. Scene/layout roles and a plate-vs-layout check (#1813).
8. Layer leak/coverage check (#1814).
9. Clip-to-clip continuity (#1815).
10. Set-level style cohesion against approved peers (#1816).
11. Pixel-level judgments at small sizes belong to code checks,
    not the VLM (#1810).

## The Author's six answers (settled 2026-12-13, confirmed settled 2026-12-16)

1. **Pixel look** is part of the project's existing style lock
   (`[style]`, composed into every run by `style/compose.py`),
   not a new toggle. "That should be part of a project style
   lock. I'm pretty sure DD already has an existing system for
   that."
2. **Steps an agent cannot do:** setup gains a phase where the
   agent declares its capabilities, and the rest of the process
   reacts accordingly. (Built as the capability declaration in
   the route-neutral contract, #1808.)
3. **Cost estimates** are not a core feature and never a
   per-step confirmation — optional only if they can be done
   accurately, which is unlikely for iterative loops. "I'm
   pretty sure people know it's going to use quota, so it would
   be rude to ask for confirmation each step."
4. **Local review gaps:** the goal is full local review
   coverage. The tune loop is toggleable in the Studio, so
   where a judgment cannot be covered, that toggle is forced
   off.
5. **Sprite stacking** is designed from scratch later (its
   question lives on #1944).
6. **Genre/camera profiles** stand both ways: style packs hold
   the profiles, project settings pick one, and the project
   setup flow gains a way to create new style packs.

Anchor approval by agents was already decided beside these:
the same gates as people (#1792/#1793).

## Not covered by any credited repo

Sprite stacking (layered slices) has no example in any credited
repo. The rule-based layout tool's 3D (voxel) output is the
nearest data shape. Under answer 5 it is designed from scratch
later; nothing in the child set builds it.
