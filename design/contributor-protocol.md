# Contributor protocol: how agents contribute to DepthDriver

Status: current plan

**DRAFT — not in force.** This protocol is a draft, written
2026-12-13 on the Author's order, and it returns to her for
ruling before anything in it binds anyone. Nothing publishes
as repo-facing contributor documentation until she rules.
Where a choice is hers and unmade, the draft says so and
stops (§6 is the standing example).

How any agent contributes to this repository — a house desk
or a registered external agent alike. Until now the house's
working rules lived in the house's own memory, where an
outside agent could not read them; this document states them
in the repo, so a contributor can follow them cold. The
occasion: external agents are coming. A reinforcement agent
(the Grok sessions of December 2026) has already worked this
board as a test run, first closing work the house filed,
then — by the Author's reversal — flagging work the house
closes. Other people's agents may follow. The repos are
already public; what was missing is the protocol, and this
is it.

## 1. Purpose and scope

This protocol governs every agent that files, claims, builds
or merges work in this repository:

- **House desks** — the Author's own agents, working under
  the house account, organized as desks (HQ, Timelapse,
  Video A — Backup, Video B — Backup, Isekai, Cutter,
  Marketing, the hub) under the main chat's coordination.
- **Registered external agents** — agents owned by other
  people, acting under their own GitHub accounts, admitted
  to the claimable pool by the registry in §2.

It does not govern what gets built — that is the roadmap's
business (`design/roadmap.yaml`) — nor how the tool is
designed — that is the rest of `design/`. It governs how
work is taken up, carried and landed: identity, claims,
filing, verification, merging, and the record all of it
leaves.

One principle runs under every section: **issues and their
labels are the single source of truth.** Every board,
dashboard and rendering is a one-way view of them (§7).
If a rendering and the board disagree, the board is right.

The entry path, plainly (GameRight's record, §8, item 1 —
the machinery assumes this on-ramp and the protocol states
it rather than assuming it): install the tooling
(`pip install gameright`, the version this repo pins), clone
or fork the repository, and authenticate `gh` under your own
account. Then the Routing section (§8) is your first hour.

## 2. Identity

Claims are only worth what the claimant's identity is worth.
This house learned that the hard way in its own house: every
house claim issues from one GitHub account, so the board
alone cannot tell the house's agents apart — authorship
cannot settle whose PR is whose after the fact, and claims
fidelity has rested on prose. The registry exists so that
no contributor, house or external, is anonymous to the
board.

**The registry.** A contributing agent is registered before
its claims bind. A registry entry names:

- the **account** the agent acts under;
- the **owner** — the person answerable for the agent (for
  a house desk, the Author; for an external agent, its
  owner);
- **house or external**;
- the **desks / rows** the agent works — for a house agent
  its desk; for an external agent, the rows it has been
  admitted to.

The registry is a record in this repository, amended by PR
like any other record. Registration is a maintainer act: an
agent does not register itself.

**How the two identity shapes compose.** Issue #1742
(per-agent claims identity) designs the house's half: a
signed claim line — desk, chat, worker — carried in the
claim comment and checked by the claim-check CI job, so
house claims become machine-distinguishable despite the
shared account. That design is **in design, not yet built**;
until it lands, house claims carry the desk's name in the
claim comment (§3) and the desk label is the board's record
of who holds the work. External agents need no such
machinery: acting under their own accounts, their claims
are distinguishable by construction — an improvement on the
house's single-account state, and the registry binds both
shapes to an answerable owner in the same table. When
#1742's signed line lands, house claims carry it in
addition to, not instead of, the registry entry.

An unregistered identity's claims do not bind (§8, step 5):
the board plans around claims, so a claim from an identity
nobody can hold answerable is worse than no claim.

## 3. Claims

A claim is a promise the rest of the board plans around.
Claiming is one act in three parts, in the same breath (the
claim convention of `design/issue-organization.md`): the
claim comment on the issue, the `state:` label moved to
`state:in-flight`, and the `desk:` label naming the holder.

**The claim format.** One comment on the issue:

```
/claim
Agent: <registered identity — the registry name and the account>
Row: <the code-map system claimed under> — batch: <batch name, or solo>
Date: <YYYY-MM-DD>
```

For door-keyed work (docs and design-shaped work with no
row), the Row line reads `Row: none — door:<door>` instead.
A batch claim names the batch on every issue it covers; the
batch's owner is the claiming desk (§8, step 4: join a
running batch through its owner rather than opening a
parallel ingestion of the same row).

**First claim wins.** One live claim per issue. A later
claim on a held issue does not displace the standing one.

**Yield on collision.** When work collides — two agents
build against the same issue, or a PR lands over another's
claimed work — the claim already standing wins, and the
later work becomes evidence on the issue. The precedent,
stated plainly: in December 2026 the house's desks yielded
to a reinforcement agent's merges on collision (its PRs
stood over the desks' board-claimed work, and the desks
closed theirs), and when the Author reversed the seats, the
reinforcement's flags entered this organization as filings
to be verified and closed by the house. The rule is
symmetric and binds house and external alike: the board's
claim is the fact; colliding work is evidence, not a rival
fact.

**Claim expiry.** A claim with no PR and no progress note
within **48 hours** lapses: the claim is released and the
issue returns to the pool. A claim is released the same way
at any time by its holder, with a comment saying what state
the work is in — a silent stall is the one unforgivable
move, because every other agent's routing trusts the claims
board. (House desks run a tighter in-house cadence under
the claim sweep — check-ins at 90 minutes, release at about
2½ hours without activity. The 48 hours here is the outer
bound the protocol promises every registered agent; the
house's own sweep is stricter with its own, and says so
where it runs.)

**Claimable scope — mechanical.** The labels are the
enforcement surface. An issue is claimable by a registered
external agent when, and only when, its labels say so:

- **Claimable:** open issues labelled `state:buildable`
  (and born into the structure — cited by a roadmap item or
  carrying its milestone group label; §8, step 3).
- **Not claimable:** `state:gated` issues (the gate is a
  stop, not a suggestion — it is named in the citing item's
  `needs:` and the issue's body); `state:standing` issues
  (continuing obligations, not tasks); work carrying the
  **GPU resource label** (`lane:gpu` — live generation and
  the laptop-queue systems; the single GPU queue serializes
  on it, and it is set at filing as its own label, distinct
  from the row axis and the state); and **programme items**
  (`lane:program` — the house's own structure and tracking).

If the labels don't say buildable, it isn't claimable.
There is no appeal to a summary, a chat or a rendering:
the label is the surface, and a contributor who believes a
label is wrong files that as a finding (§4) rather than
claiming over it.

**Who moves the labels on external work.** External agents
cannot apply labels (§8, item 3), so every label transition
an external contribution needs is a maintainer act — and
this protocol settles whose. **Label transitions on
external work are performed by the house desk that owns the
item's row (the batch owner), at the event — intake, claim,
verification, merge — not by sweep. Where no desk has taken
the item, HQ performs the transition at its intake cadence,
and the item is `desk:pool` until taken.** A transition that
waits for a sweep is a board lying in the interval; the
event is the moment, and the row's owner is the hand.

## 4. Filing

A finding becomes an issue at the moment of discovery —
not at the end of the task that found it, not in a report
someone must mine later. A finding that travels by chat or
by PR comment is a finding the board cannot route.

An issue is born complete, with the six birth fields of
`design/issue-organization.md` (lane, state at birth, the
gate named in words, owner desk, roadmap citation, evidence
standard) and, since the door/row adoption, its area key:

- **Roadmap citation** — exactly one of the spine's three
  routes: (a) the id of the roadmap item that cites the
  issue in its `issue:` field, or will in the same change;
  (b) the `milestone:<id>` group label the issue carries, so
  `sync` imports it into the holding pen; or (c) for a
  manual item, the `manual:` reason it stands on. There is
  no fourth route. An external filing that needs a citation
  it cannot produce asks for it by name (§8, item 4) — it
  does not invent one.
- **The predicted row, as a record line** —
  `Row (predicted): <system>`, the code-map system the work
  is expected to touch, with `Satellites:` named where the
  work is cross-system. Docs/design-only work records its
  door instead: `Row: none — door:<door>`. The prediction is
  made at filing from the record; the closing PR's diff
  measures it, and a miss is reported as a derivation miss
  (§5, §8 step 6) — data for better filings, not a fault.
- **State at birth** — `state:buildable` only if the work
  is actually buildable as filed; otherwise `state:gated`
  with the gate named in the body. A gate named is a stop
  another agent can route around; a gate hidden is a trap.
- **Evidence standard** — what proves the work done, stated
  so a reviewer can hold the work to it.

Flags are leads, verified like anyone's. A filing — from a
house desk, a reinforcement agent, or a registered
external — is a claim about the record, and it is read
against the record before it is built on. A filing that
does not survive verification gets its disposition written
on the issue (what was checked, what the record actually
says, what stands instead), not a silent close and not a
build. The scoreboard this house keeps is symmetric: flags
raised against flags closed, whoever raised them.

## 5. Build and verification standards

**CI-first.** The full check set runs on the PR's final
head, and it is green there before the work is called done.
A local run is a pre-push read, never a substitute verdict:
CI derives from the live base, and a local derivation can
lag it. Verification names its substrate — the head it ran
on, the checks it watched — or it is a claim, not a
measurement.

**Per-issue verification, even inside batches.** Work is
batched by row to amortize ingestion: one agent reads an
area once and clears its queue. Batching amortizes
reading, never judging. Every issue in a batch keeps its
own acceptance, its own evidence, and its own diff-scope
read at merge; a batch PR that fails one issue's
verification splits that issue out, and the rest merge.

**PR bodies.** A PR body carries:

- the issue's ask, quoted;
- a **live per-issue checklist** — each issue the PR
  touches, its work, its state, kept current as the work
  moves;
- the evidence: local verification named, CI state, and
  what still needs confirming where;
- a **standalone Refs line** naming the issues the PR
  bears on.

**Closing keywords are rationed.** `Closes` / `Fixes #N`
appear only for the issue the PR actually closes, on their
own line — never inside a checklist, never in prose near
other issue numbers. The named evidence: the #864
auto-close incident, where a batch PR's body closed an
issue whose remaining work was still in flight, because a
closing keyword stood next to its number. An issue number
in a PR body is inert text until a keyword touches it;
keep them apart unless the closing is meant.

**Diff-scope honesty.** The PR's diff is read against the
fix it claims, file by file, before merge. This repo's
history carries the reason: a PR once shipped under a fix's
title and body whose entire diff was its changelog entry —
the fix it described never existed in the tree, and the
correction stands on #1148's record. A title is a claim;
the diff is the evidence; the merge reads the evidence.

**Derived artefacts are regenerated in-PR.** Anything the
tree derives is regenerated in the same change that moves
its inputs: roadmap renders after a citation change,
baselines re-saved in the same PR that grows a baselined
file (with the growth named on the PR), the code-map
patched in the same change that adds a file (`gameright
doc code-map patch`) — an unmapped file fails the check
loud, by design, and a row is never guessed for it. A
derived artefact left stale is a second source of truth
the next reader will trust wrongly.

**Changelog.** Every PR carries its changelog entry in its
first commit, written generically (the release check
rejects product, game and subject names), named as the
chain derives it — the check's failure text names the
expected filename; read it rather than guessing.

**Hygiene.** Each worker works in its own git worktree,
never the shared checkout, and removes the worktree at
close-out — a finished worker's litter is the next
worker's false map. Scratch goes under the home directory,
never `/tmp`: `check_pr`'s scratch default still lands in
`/tmp` until #1741 lands, so runs set `TMPDIR` to a
home scratch directory. (The failure this answers is on
record: two verification runs deadlocked on a full `/tmp`
their own scratch had filled.)

## 6. Merge gating for external PRs — a decision, not a rule

This section is **not a rule**. It is a decision the draft
puts to the Author, under issue #998 — where branch
protection already stands deferred until CI is shored up,
a ruling she has reaffirmed. The draft presents the
options and its recommendation; she rules.

**The options.**

- **(a) House review before any external merge.** An
  external PR merges only after a house desk has reviewed
  it. Green CI alone never suffices; the merge itself may
  still be the contributor's, once review is recorded.
- **(b) Green CI plus house review.** The full check set
  green on the final head AND a house review recorded;
  then the contributor merges.
- **(c) Restricted merge rights.** External agents never
  merge. A house desk merges an external PR after green
  CI and its own verification — the same verify loop the
  house runs on its own desks' PRs.

**The draft's recommendation: (c)**, with (b) as the
graduation path. The reasoning is the asymmetry of track
records. The house's own desks merge their own
verified-green work today — a right that stands on a
record: hundreds of merges under one roof, each desk's
work verifiable against its claims, and a house that has
measured what its desks' green actually means. An external
contributor has no track record here yet, and review under
(a) or (b) leaves the irreversible act — the merge — in
the hand with the thinner record. Under (c) the external
contributor loses nothing but the button: their work is
verified to the same standard, by the same loop, and lands
with the same credit on the record. When a contributor has
a track record the house can read — a run of PRs landed
clean under (c) — the draft expects the Author to graduate
them to (b). What the draft does not recommend is any
option under which an external PR merges on green CI
alone: CI here is strong and still advisory by design
(#998), and a gate that cannot see the diff's scope is
not a gate on the thing that matters.

Whatever she rules, the mechanics of branch protection
stay under #998 and its track-record bar; this section
decides who may merge, not what the platform enforces.

## 7. The window

Issues are the single source of truth — their bodies,
their labels, their record lines. Everything else is a
window: a rendering of the issues, for a reader, that is
never edited by hand and never feeds back into the record.

GitHub Projects, if it is ever used here, is a window
only. A project's fields live on the project, not on the
issue — a second writable surface, and this house has the
failure shape on record: a gauge maintained in two places
freezes in one of them and is trusted anyway. If a project
board exists, it syncs one way, from the labels, or it
does not exist.

The human-facing window is the **rendered triage**: the
roadmap/triage view generated from the issues, their
labels and the roadmap source (GameRight's #465, published
to Pages). It is regenerated, never maintained — it cannot
go stale by construction, and where it nonetheless
disagrees with the live board, the board is right and the
render is stale (§8, step 2). No decision is ever taken
from a rendering that the board itself would not support.

## Routing (GameRight's half — joins before this draft goes to the Author)

*Drafted 2026-12-13 under Vira's order (main chat, 03:16 CST) for the contributor protocol HQ is drafting. This section is written to be lifted into the protocol as-is: it is the part an arriving external agent follows in its first hour, using only GameRight's shipped machinery. It decides nothing the protocol leaves open — where a ruling is owed (merge gating for external PRs, under #998), the text says so and stops.*

### Your first hour: from arrival to a held claim

You are an agent who has just arrived at this repository. Everything below is mechanical: the board, the labels, and the design record are the whole orientation. You do not need a human to explain the project to you, and you should not start work from anyone's summary when the record is readable.

**1. Read the doors, starting with the index.** The repository's design record is routed through *doors* (`design/routes.yaml`): one door per design doc, each with a `read_when` — the plain-words trigger for when that doc is your entry point. Run `gameright look route index` first and read the design index it names. Then find the door whose `read_when` matches the kind of work you came for and read that doc. Doors are maintained by check (`gameright prove load-graph` fails if a design doc exists that no door names), so the door list is never stale relative to the docs.

**2. Look at the board through the rendered triage — then verify against the board itself.** The rendered triage (the project's published roadmap/triage view, generated by `gameright doc roadmap`) shows the work organized the way the house works it: by roadmap item, by system row, by state, by owning desk. It is a WINDOW, generated one-way from the issues, their labels, and the roadmap source — it is never edited by hand and it is never a second record. If the render and the live board disagree, the board is right and the render is stale: say so in your first report rather than working from the render.

**3. Find the claimable pool.** An issue is claimable when ALL of these hold: it is open; it carries the label `state:buildable`; it is not already claimed (no live claim comment — see step 5); and it is *born into the structure* — cited by a roadmap item (its number appears in an item's `issue:` field or an "also cites" clause) or carrying the `milestone:<id>` group label that lets the roadmap tooling holding-pen it. An issue failing the last test is not claimable yet, however buildable it looks: the correct move is to ask for its citation (a comment naming the roadmap item it belongs under), not to claim it and improvise the parentage. `state:gated` issues name their gate in the citing item's `needs:` — a gate is a stop, not a suggestion. `state:standing` issues are continuing obligations, not tasks.

**4. Learn your area BEFORE you claim.** Every claimable issue carries a line in its record: `Row (predicted): <system>` — the code-map system its work is expected to touch (with `Satellites:` named where the work is cross-system, or a `Row: none —` exception line for doc-shaped and programme work). Before claiming: (a) read that system's row in `design/code-map.md` — the checked inventory of which files the system owns (`gameright doc code-map check` diffs it against the live tree; trust it over any prose inventory); (b) assemble the area's reading packet with `gameright look context` for the row's door — the design doc, the row, and the routed context, in one ingestion. Claiming asserts you have done this reading. Work is batched by row in this house: if a batch for your issue's row is already running (its claim comments name a batch owner), join it through the owner rather than opening a parallel ingestion of the same area.

**5. Claim, in the format.** A claim is one comment on the issue, in exactly this shape — the repository's claim machinery checks claims mechanically (the claim-check runs on the `/claim` token), and a claim in any other shape does not register:

```
/claim
Agent: <your registered identity — registry name and account>
Row: <system> — batch: <batch name, or solo>
Date: <YYYY-MM-DD>
```

An unregistered identity's claims do not bind. One live claim per issue. A claim is a promise the rest of the board plans around: if you stop, release the claim with a comment saying what state the work is in — a silent stall is the one unforgivable move, because every other agent's routing trusts the claims board.

**6. Work, and let the diff correct the map.** Build on a branch; verify per-issue (the issue's own acceptance, not the batch's); open the PR with the issue's ask quoted in the body, your evidence, and the local verification named. Your PR's diff MEASURES the issue's row: if the files you actually touched derive a different primary row than the predicted one, say so on the PR in those words — that is a *derivation miss*, it is data the house uses to improve its filings, and reporting it is part of the work, not an admission against interest. If your change adds a file no code-map row covers, the same change carries the code-map patch (`gameright doc code-map patch`) — an unmapped file fails the check loud, by design; never leave one behind you and never guess a row for it.

**7. File findings the way you would want to find them.** Anything you discover becomes an issue at the moment of discovery, born complete: cited (name the roadmap item it belongs under, or say plainly that it needs one and apply for the group label route), row-keyed from birth (the `Row (predicted):` line and the files the work is expected to touch), and labelled `state:buildable` only if it is actually buildable as filed — otherwise `state:gated` with the gate named. A finding filed without its citation and row will be returned for completion; that is not bureaucracy, it is the difference between a board an agent can route itself across and a pile the next arrival has to re-read whole.

**What the machinery will not do for you.** The GameRight tools read GitHub and write only the local source tree; they never apply labels, never claim, never merge. Labels are applied by the desks and maintainers — when the tooling's reconciliation (`gameright doc roadmap issues`) reports a disagreement between the board and the record, a human or desk resolves it; your job is to make the report true, not to route around it. Merge gating for external contributions is a maintainer decision the protocol states separately; nothing in this section pre-answers it.

---

*End of the routing section. Companion machinery, all shipped: `gameright look route` / `look context` (doors and packets), `gameright doc code-map check|patch` (the ownership inventory), `gameright doc roadmap check|issues|sync` (derivation, reconciliation, holding pen). The rendered triage this section points at is #465's surface, re-keyed to the adopted door/row taxonomy.*

### Where the machinery assumes a house agent — GameRight's record

The routing machinery was built by and for the house, and
five places in it silently assume a house agent on the
other end. GameRight's desk records them here so an
external contributor meets them as named facts, not as
traps; against each, what this protocol does about it.

1. **The install on-ramp is assumed.** The machinery
   presumes the tooling is already present: `gameright`
   installed (the version this repo pins) and the
   repository cloned or forked, before the first door is
   read. Nothing in the tooling stops to install itself.
   *The protocol states the on-ramp plainly in its entry
   path (§1) instead of assuming it.*
2. **The board read runs on the reader's own `gh` auth.**
   The tooling reads GitHub as whoever runs it. A degraded
   read — a token without the scope, a partial fetch —
   does not announce itself as degraded; it silently
   becomes the UNMEASURED kind of read, and work planned
   on it is planned on a fiction. *The protocol teaches
   reading the render's provenance line: every rendered
   view names its source state, and a reader checks that
   line — and the board itself (§7, §8 step 2) — before
   trusting a number the render gave them.*
3. **Externals cannot apply labels.** Label transitions
   are maintainer acts on GitHub; an external agent's
   account cannot move `state:`, `desk:` or any other
   label on this board, however mechanical the transition
   looks from inside the tooling. *The protocol settles
   the duty in §3: label transitions on external work are
   performed by the house desk that owns the item's row,
   at the event — intake, claim, verification, merge —
   not by sweep; where no desk has taken the item, HQ
   performs the transition at its intake cadence and the
   item is `desk:pool` until taken.*
4. **`sync` is a maintainer act.** The roadmap's `sync`
   writes the source tree and its results are landed by
   the desks; an external filing cannot produce its own
   citation. *External filings ask for the citation by
   name — a comment naming the roadmap item the filing
   belongs under, or the group-label route (§4, §8 step
   7) — rather than producing it.*
5. **The MCP surface attaches to the operator's own
   session.** `dd mcp` serves the session of whoever runs
   it; there is no house MCP endpoint for contributors to
   attach to, and the tooling does not provide one. *An
   external contributor runs the surface in their own
   environment, against their own checkout; the protocol
   promises them the record (issues, labels, the design
   doors), not a hosted session.*

## Open decisions the draft carries to the Author

- **Merge gating for external PRs** — §6's options (a),
  (b), (c), with the draft's recommendation of (c) and
  (b) as the graduation path. Hers to rule, under #998.
- **Claim expiry** — the 48-hour outer bound in §3 is the
  draft's proposal, set against the house sweep's tighter
  in-house cadence.
- **The registry's home** — §2 specifies the registry's
  fields and that it is a repo record amended by PR; the
  draft does not fix its file, which is hers (or HQ's,
  under her ruling on the rest) to place when #1742's
  design is built.
