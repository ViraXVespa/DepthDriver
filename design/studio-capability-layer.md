# The Studio's capability layer

Status: current plan

The design record for issue #2875: how the Studio knows which
consumer is calling, what it withholds from a consumer that cannot
do what another can, what it lets a consumer contribute that another
cannot, and where the local AI's tunability stands — the capability
layer of the layering the Author ruled on 2026-12-26 (recorded whole
on #1792 and #1793):

> "The store is just a database. The studio is what turns the
> database into a usable product. The studio is what guides
> creation, and the store evolves to design around the studio. The
> agents are basically users of the studio, and they should only
> have to interact with the store via the studio. The idea is that
> the studio keeps the behaviors uniform, but restricts capabilities
> when an agent like you can't do what the local AI can do. The
> local AI should be able to follow all of the same general routes
> as you if desired, but it should also be able to leverage the
> tunability of the local AI."

Her addition of the same morning (2026-12-26 07:55 CST) carries the
second half: the agent surface's purpose in the design includes
using the agent's generative capabilities to pre-tune the prompts
the local AI is going to need — the capability layer is contributions
as well as restrictions. This design states both halves in one
record. It builds nothing; its build pieces are named at the end,
each filed as its own card or named as not built, with the ground.

## Where the layer stands today

**No consumer stands identified at the Studio's layer.** The Studio's
`Backend`/`Api` are built per surface — the Studio's own server, the
MCP server, the CLI — and nothing in a call says who is calling. The
only identity is `who()`: the one `[me]` name in the machine's host
file, which every surface shares and any request body may override
(`by=body.get("by") or who()` in `studio/api.py`). The Studio PIN is
one shared secret. A second reviewer signs as the first or renames
everyone (issue #1946's record, which this design builds on).

**The embryo is project-side.** The `[uses]` resolver
(`depthdriver/config/uses.py`, issue #1779) resolves what a project
uses: the gates over workflow kinds and Studio actions (the Studio
hides a closed action, issue #1780), the media routing, and
`agent_can` — the capability list the agent route declares, which
clamps the toggles that route cannot serve (review, video, sound)
and is spoken in plain words in `Uses.clamps`. The skills render
(`depthdriver/skills/__init__.py`, issue #1802) states the resolved lines
and which steps and actions stand open. All of it declares the
project's law and the agent route's claim as the project holds it.
None of it knows who is calling, holds a per-consumer standing, or
judges an operation at the moment it is called.

**Tunability is unfiltered.** A run's parameters — the step's
overrides, the run arguments, the workflow inputs — stand open on the
same operations to every caller alike. Nothing distinguishes the
local route's tuned execution from any other caller's parameters,
and nothing refuses a parameter in plain words: a parameter a caller
may not set is not a case the tree can state today.

**Tuned prompts have no home.** The one proved specimen of
agent-authored prompt tuning for local models is the VL judging
line: its asks were tuned against known-verdict material until the
surface passed its bar (#802's rebuilt evaluation, #2340's line),
and they live as constants in the smoke package's code (the
case-prompt modules, `depthdriver/smoke/caseprompts.py` and its
media sibling), versioned by the judge identity and the case
fingerprints — carried
by no consumer route, held by no Studio surface. Production prompts
are composed by rule from the project's records
(`depthdriver/style/compose.py` over the recipes and the style
lock). The subject record's own prompts block is legacy — the MCP
`set` tool states it: the block "stays on the record and get shows
it, but set does not write that block and a run does not read it."
Skills point at the recipe files and the style lock, never copy
them. The pointer exists; a tuned-prompt home in the Studio, written
by a contributing consumer and read by the local route, does not.

## The declaration

Three consumer classes stand in the design:

- **The Author** — the person at the Studio's own surface.
- **An agent** — a named agent arriving through the agent surface.
- **The local AI** — the local route's machinery acting through the
  Studio's operations: the generation runs, the local review
  system's judgments, the tunings executed on this machine.

**A call carries its consumer.** Each surface presents the consumer
at its boundary, and the Studio's operations judge the presented
consumer, never a claim made inside a request body:

- The Studio's own surface presents the person, by the per-device
  name #1946's build establishes.
- The agent surface presents the agent's identity with the session,
  the way the MCP server already builds the Studio's `Backend` — the
  identity rides the surface's construction, not a field a tool call
  may set or override.
- The local AI presents nothing: it never arrives over a surface. It
  is the consumer the Studio's own run machinery acts as, in-process,
  and its standing is by class, not by presentation.

The Studio believes the surface's presentation. Hardening identity
against a surface that lies — keys, PINs per person, an agent
claiming another's name — is #1946's build terrain, whose open
questions stand on that card; this design does not re-open them.

**The declaration has two halves, and they live apart on purpose:**

1. **The project's standing declaration** — what the project uses
   and what stands open in it: the `[uses]` lines, the kind and
   action gates, the media routing, and the agent route's capability
   list. This half is *adopted where it stands*: `config/uses.py`
   and `catalog/uses.yaml` keep it, in the project's own files, set
   by whoever sets the project up. It is project law, and setup,
   doctor and the skills render keep reading it as they do today.
2. **The Author-set consumer record** — what the Author grants a
   consumer beyond the project's law: the per-agent approval
   permissions #1946 rules (set per agent, configured outside the
   repo, the record naming who approved), and the two grants this
   design adds — tunability and contribution, below. The grants live
   in the same Author-set place #1946's build settles, so everything
   the Author grants a named consumer stands in one record, set by
   one hand.

**`agent_can`'s reading is superseded.** It stops standing as the
capability layer and becomes one input to it: the project's standing
expectation of the agent route, which the verdict reads beside the
presented consumer. The clamp keeps its form and its plain-words
speech — it becomes a verdict the Studio's layer speaks at the
boundary when an operation is called, not only a scoping note setup
and doctor report.

**The verdict.** For a presented consumer and an operation, the
Studio's layer answers *open* or *closed*, from the project's
declaration, the consumer's class, and the Author-set record. Closed
speaks its ground in plain words, naming the missing capability,
grant or permission — the clamp's standing speech, generalized from
generation toggles to operations. No verdict is silent, and no
parameter is silently dropped: a caller learns what did not stand,
and why.

## The restriction side

The matrix is over operation families, at the Studio's own layer, on
the same routes every consumer uses:

| Operation family | Author | Agent | Local AI |
|---|---|---|---|
| Reads (subjects, views, records) | open | open | open |
| Subject writes (sections, fields, links, chain) | open | open | open |
| Step lifecycle (finish, reopen) | open | open | open |
| Approvals (step approve; picture approve / reject) | open | only where #1946's per-agent permissions grant that approval | closed |
| Runs (start, cancel) | open | open | open |
| Generation parameters (the tunability) | open | only under the tunability grant | open |
| Tuned-prompt writes (the contribution) | open | only under the contribution grant | closed |
| Setup and hardware (profiles, downloads, host settings) | open | closed | closed |

The rows' grounds:

- **Writes and lifecycle stand open to all three under one law.**
  The one rule set (#2872: the step gates and field validation in
  the Studio's operations) binds every consumer alike — the Author
  ruled on 2026-12-13 that agents are bound by the same step gates
  as people and may approve and reopen through the operations. A
  write's lawfulness never depends on its writer again.
- **Approvals are judgments a state turns on.** The Author makes
  them; an agent makes one only where her per-agent permissions
  grant that approval, and the record names who approved (#1946).
  The local AI's judgments stand as review verdicts — the local
  review system's marks and readings, which inform approvals — never
  as approvals themselves: the local route judges pictures, it does
  not sign off steps.
- **A run's route follows the project's media declaration**, not the
  caller's wish: any consumer may start a run, and the declaration
  says whether the local route or the agent route executes it
  (design/generation-backends.md's contract).
- **Setup and hardware are the machine owner's.** Profiles,
  downloads and host settings are law about the machine, set by the
  person who owns it — at her surface or her CLI. An agent cannot
  own the machine it visits, and the local route executes inside
  the setup it is given.

## The tunability

The local AI's extra tunability is exposed through the same routes —
parameters on the same operations, never a second surface:

- The parameters are the run's own: workflow inputs, seeds,
  strengths, model and LoRA picks, sampler settings, and trainer
  knobs where a run trains — the values the step's overrides and run
  arguments already carry.
- They stand open to a consumer whose standing carries the
  **tunability grant**: the local AI carries it by class (tuned
  execution is its work), the Author carries it at her surface, and
  an agent carries it only where the project's declaration grants it
  — spoken as a capability word in the clamp's own vocabulary, so
  the skills render can state it beside the agent route's other
  capabilities.
- A consumer without the grant runs with the step's standing
  settings — the overrides and defaults the Studio's operations
  already resolve — and a parameter it passes is **refused in plain
  words**, naming the grant it lacks. A silently dropped parameter
  is the failure this design refuses: the caller must learn its
  parameter did not stand.

## The contribution side: prompt pre-tuning

What a consumer brings that another cannot stands in the same layer.
The standing example is prompt pre-tuning: an agent uses its
generative capability to tune, ahead of the run, the prompts the
local AI will need.

**The home.** Tuned prompts are project records the Studio holds, in
the project's own tree beside the recipes and the style lock the
skills already point at: `depthdriver/prompts/` in the project, one
record per tuned prompt, naming:

- its **target** — the workflow kind and model, or the judging
  surface, the prompt tunes;
- its **text** — the prompt and its negative;
- its **provenance** — the contributing consumer, the material it
  was tuned against, and when;
- its **standing** — draft or proved, with the proof record below.

The Studio shows and edits these records the way it shows the style
lock; the skills render points at them the way it points at the
recipes — by name, never by copy, so a skill cannot fork the prompt
it names.

**The write route.** A consumer whose standing carries the
**contribution grant** writes tuned prompts through the Studio's
operations — the same operations that write the project's other
records. The agent is the standing contributor; the Author writes at
her surface. The local AI does not write prompts for itself: its
contribution is tuned execution, and the contribution this side
names is generative judgment exercised ahead of the run — the
agent's and the Author's capability in this design.

**The read route.** The run's composer. When a run composes words
for a local model, the composer reads the standing *proved* tuned
prompt for the run's target where one stands, and the run record
names the tuned prompt it used — extending the standing form (a run
already names the row its words were composed from, #2512). Where no
proved tuned prompt stands, the composer composes by rule as it does
today, and the run record says no tuned prompt stood. A *draft* tuned
prompt stands readable — the Studio shows it, and a run uses it only
when its caller names it — and the run record names it as a draft.

**The standing proof.** A tuned prompt earns its standing the way the
judging line's prompts earned theirs: tuned against known-verdict
material for its target, readings taken, the surface's bar passed.
The prompt's record carries the proof — the material, the bar, the
readings — and the prompt's own fingerprint: change the text and the
proof reads stale, as a case prompt's change stales its case's
results. Until the proof stands, the prompt is a draft, and no run
trusts it silently.

**The legacy prompts block is not the home.** It stays as it stands —
on the record, unread by runs, unwritten by `set`. The tuned-prompt
home is a new home beside the recipes; the block's eventual removal
is data cleanup under #2872's rule-set unity, not this design's
build.

## The museum exhibits as a display source

The Studio's preview and display layer has a standing source
outside this design's own builds: the museum's exhibits
(`design/museum.md` — the Author's settlement of 2026-12-29, its
Studio extension act). Each exhibit is one artifact in two homes —
the museum room and the Studio pages in non-game form — and with
the museum's Three.js form the leg is literal: an exhibit's display
component is written to be lifted into the Studio pages unchanged,
the same code in both homes.

The flow is one-way, in the settlement's form. The museum's
implementations — proved small, on real subjects, in the macOS
courses — are candidates for Studio's preview and display terrain:
a proved implementation is adopted through the desk's ordinary
course, priced against Studio's standing terrain as it lands, and
nothing crosses automatically. The Studio does not feed the museum
back, and nothing in the museum waits on the Studio.

This names a source; it does not start the Studio rework. Issue
#1744's layout gate (G-7) is untouched — the rework's start remains
the Author's act, as gated, and the exhibits stand as the terrain's
standing source whenever that act comes.

## What this design refuses

- No consumer reaches the store except through the Studio — the
  ruling itself; #2872, #2873 and #2874 are its enforcement builds.
- No second surface for the local AI: no local-AI API, no separate
  parameter channel. Its tunability arrives as parameters on the
  operations every consumer calls.
- No silent verdicts: every closed operation and every refused
  parameter speaks its ground in plain words.

This design also supersedes `design/subject-operations.md`'s layer
premise — a shared subject-operations layer under the core that the
agent surface would call directly, bypassing the Studio. That
premise fell with #1792's disposition; its open questions (the
layer's package name, the migration timing) fall with it. No open
questions stand in this record: every choice above is the ruling's,
a standing form's, or #1946's — whose questions stand on its own
card, un-reopened here.

## Build pieces

1. **The consumer presentation and the capability verdict** — each
   surface presents its consumer at its boundary; the Studio's layer
   computes (consumer, operation) verdicts from the project's
   declaration and the Author-set consumer record, and speaks closed
   verdicts in plain words; the skills render reads the verdict for
   a named consumer. Filed as its own card.
2. **The tunability grant on the run operations** — run parameters
   filtered per consumer under the grant, refused parameters spoken,
   the run record naming the parameters' standing. Filed as its own
   card; stands behind piece 1.
3. **The tuned-prompt home** — the prompt records in the project's
   tree, the contribution write route, the composer's read route,
   and the proof record with its stale-on-change fingerprint. Filed
   as its own card; its grant is piece 1's, its proof discipline
   stands on the judging line's form.
4. **Approvals and the actor** — already filed: issue #1946 (the
   actor on each approval and edit; the per-agent approval
   permissions, configured outside the repo; the record naming who
   approved). Named here, not re-filed: this design's approval row
   is that card's build.

Named as **not built**, with the ground:

- **A capability declaration for the Author** beyond #1946's
  per-device name: her surface is the reference consumer and
  everything stands open to it — a declaration would declare
  nothing.
- **The subject record's prompts block as the tuned-prompt home**:
  refused above — the block is legacy by its own tools' statement;
  the home is new.
- **A project-side `[uses]` declaration of the local AI's standing**:
  the local consumer's standing is by class, not by project
  declaration — a project cannot declare its local route more or
  less itself.
