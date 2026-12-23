# Contributor protocol: how agents contribute to DepthDriver

Status: current plan

**Ruled — in force.** This protocol was written 2026-12-13
on the Author's order as a draft, and she ruled on every
clause the same day; the rulings are recorded on the
tracking issue (#1773) and stated where they land: claim
expiry in §3, the filing shape in §4 (her #1901 rulings),
the registry's placement in §2, merge gating in §6. What
stands here is the ruled text, not a proposal.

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
  the house account, organized as desks (DepthDriver,
  Timelapse, Video A — Backup, Video B — Backup, Isekai,
  Cutter, Marketing, WhatDwellsBelow) under the main chat's <!-- release-check: allow (the desk's name is its repo's name, as the Author's naming rule states it; DD #2712) -->
  coordination.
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
it rather than assuming it): set the tooling up from the
coupled GameRight checkout (`python3 tools/coupling.py
setup` — this repo pins no GameRight version; the coupled
tree is the version, docs/GAMERIGHT.md), clone or fork the
repository, and authenticate `gh` under your own account.
Then the Routing section (§8) is your first hour.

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
agent does not register itself. The registry's placement —
the file it lives in — rides #1742's design: the fields
above are settled, and the home is fixed when that design
is built (the Author's ruling, recorded on #1773).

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
Address: <the address the derivation returns — the door, or door.job where the record names a job> — batch: <batch name, or solo>
Date: <YYYY-MM-DD>
```

Where no address stands, the Address line carries the
derivation's standing exception word instead: `programme`,
`none` or `underdetermined`. The release comment carries
the same form under `/release`, with the claim's exact
`Agent:` line. A batch claim names the batch on every
issue it covers; the batch's owner is the claiming desk
(§8, step 4: join a running batch through its owner rather
than opening a parallel ingestion of the same address).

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
  carrying its milestone group label; §8, step 3). The
  citation attaches at filing or, under §4's sorting, at
  plan intake at the latest; claimable is judged when the
  claim is made, on the labels and citation then standing.
- **Not claimable:** `state:gated` issues (the gate is a
  stop, not a suggestion — it is named in the citing item's
  `needs:` and the issue's body); `state:standing` issues
  (continuing obligations, not tasks — programme trackers
  among them); and work carrying the **GPU resource label**
  (`needs:gpu` — live generation and the laptop-queue
  systems; the single GPU queue serializes on it, and it is
  set at filing as its own one-purpose label family,
  distinct from the row axis and the state).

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
the item, DepthDriver performs the transition at its intake
cadence, and the item is `desk:pool` until taken.** A transition that
waits for a sweep is a board lying in the interval; the
event is the moment, and the row's owner is the hand.

## 4. Filing

A finding becomes an issue at the moment of discovery —
not at the end of the task that found it, not in a report
someone must mine later. A finding that travels by chat or
by PR comment is a finding the board cannot route.

Filing is not a birth block. What a filer supplies — an
agent filing from the CLI, or any external filer — is three
things:

- **what proves the work done** — the evidence standard,
  stated so a reviewer can hold the work to it;
- **any known gate** — named in words, if the filer knows
  one. A gate named is a stop another agent can route
  around; a gate hidden is a trap;
- **the file or area involved** — the ground the sorting
  below derives from.

No fuller block is imposed at filing. Organization is a
**post-filing sorting system** (the Author's rulings on
#1901, 2026-12-13), in two halves:

- **The automatic half** runs on each new issue, plus a
  periodic sweep for misses: the default `state:` and
  `desk:` labels are applied, the form's dropdowns are
  copied into labels, and a **suggested row and door** are
  posted — derived with GameRight's exact code-map parser
  and the row-to-door list in `design/routes.yaml`. A
  machine-guessed row is a **suggestion, never the
  record**, until the judgment half confirms it.
- **The judgment half** runs when the Author asks an agent
  to run it: confirming suggested rows, spotting
  exceptions, naming gates. Confirmed, the row stands as
  the record line — `Row (predicted): <system>`, with
  `Satellites:` named where the work is cross-system;
  docs/design-only work records `Row: none — door:<door>`
  instead. The closing PR's diff measures the prediction,
  and a miss is reported as a derivation miss (§5, §8
  step 6) — data for better filings, not a fault.

**Roadmap citation may wait until plan intake.** It is
added when the issue is taken into the plan, not demanded
at filing. When it attaches, it takes exactly one of the
spine's three routes: (a) the id of the roadmap item that
cites the issue in its `issue:` field; (b) the
`milestone:<id>` group label the issue carries, so `sync`
imports it into the holding pen; or (c) for a manual item,
the `manual:` reason it stands on. There is no fourth
route, and a filer never invents one — an external filing
that needs a citation it cannot produce asks for it by
name (§8, item 4), and the sorting's plan intake is where
it lands.

**Community filings** arrive through the issue templates —
blank issues are off, so every issue comes through one —
and are **sorted on arrival**, with fixed per-template
defaults (a style-pack filing sorts to the Style row, a
benchmark filing to the Bench row), then the two halves
above run as for any filing.

**State** follows the same split: the automatic half
applies the default `state:` label; a filing is
`state:buildable` only if the work is actually buildable
as filed, and where the filer names a gate the judgment
half confirms it as `state:gated` with the gate standing
in the body.

House desks file under the birth rule of
`design/issue-organization.md`; the sorting system is the
net that organizes every other filing — and catches what
any filing, house or external, missed.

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
batched by address to amortize ingestion: one agent reads
an area once and clears its queue. Batching amortizes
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

## 6. Merge gating for external PRs

**The ruling (the Author, 2026-12-13; recorded on #1773):
external agents never merge.** An external PR is merged
by a house desk, after the full check set is green on its
final head and the house's own verification — the same
verify loop the house runs on its own desks' PRs (green
on the final head, mergeable, the diff's scope read
against the issue's ask). This is protocol and practice
under the #998 umbrella, not a branch setting: branch
protection itself stands deferred under #998 until the CI
system is proved, and nothing in this section changes
that bar.

The reasoning is the asymmetry of track records. The
house's own desks merge their own verified-green work
today — a right that stands on a record: hundreds of
merges under one roof, each desk's work verifiable
against its claims, and a house that has measured what
its desks' green actually means. An external contributor
has no track record here yet, and leaving the
irreversible act — the merge — in the hand with the
thinner record buys nothing: under this rule the external
contributor loses nothing but the button. Their work is
verified to the same standard, by the same loop, and
lands with the same credit on the record.

**The graduation path.** When a contributor has a track
record the house can read — a run of PRs landed clean
under the rule above — the Author may graduate them to
the next shape: the full check set green on the final
head **plus** a house review recorded, and then the
contributor merges their own PRs. Graduation is hers to
grant, per contributor, on the record. What stands at no
tier is a merge on green CI alone: CI here is strong and
still advisory by design (#998), and a gate that cannot
see the diff's scope is not a gate on the thing that
matters.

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
labels and the roadmap source (GameRight's #465), live at
https://viraxvespa.github.io/DepthDriver/triage/ and
regenerated automatically — hourly and on issue events.
It is regenerated, never maintained — it cannot go stale
by construction, and where it nonetheless disagrees with
the live board, the board is right and the render is
stale (§8, step 2). No decision is ever taken from a
rendering that the board itself would not support.

## Routing (GameRight's half)

*Drafted 2026-12-13 under Vira's order (main chat, 03:16 CST) for the contributor protocol DepthDriver drafted, and lifted into the protocol as-is: it is the part an arriving external agent follows in its first hour, using only GameRight's shipped machinery. It decides nothing the protocol's sections leave to them — the rulings it waited on (merge gating among them) have been made and are stated in the sections above; step 7 states filing in the shape §4 rules.*

### Your first hour: from arrival to a held claim

You are an agent who has just arrived at this repository. Everything below is mechanical: the board, the labels, and the design record are the whole orientation. You do not need a human to explain the project to you, and you should not start work from anyone's summary when the record is readable.

**1. Read the doors, starting with the index.** The repository's design record is routed through *doors* (`design/routes.yaml`): one door per design doc, each with a `read_when` — the plain-words trigger for when that doc is your entry point. Run `gameright look route index` first and read the design index it names. Then find the door whose `read_when` matches the kind of work you came for and read that doc. Doors are maintained by check (`gameright prove load-graph` fails if a design doc exists that no door names), so the door list is never stale relative to the docs.

**2. Look at the board through the rendered triage — then verify against the board itself.** The rendered triage (the project's published roadmap/triage view, generated by `gameright doc roadmap`) shows the work organized the way the house works it: by roadmap item, by system row, by state, by owning desk. It is a WINDOW, generated one-way from the issues, their labels, and the roadmap source — it is never edited by hand and it is never a second record. If the render and the live board disagree, the board is right and the render is stale: say so in your first report rather than working from the render.

**3. Find the claimable pool.** An issue is claimable when ALL of these hold: it is open; it carries the label `state:buildable`; it is not already claimed (no live claim comment — see step 5); and it is *born into the structure* — cited by a roadmap item (its number appears in an item's `issue:` field or an "also cites" clause) or carrying the `milestone:<id>` group label that lets the roadmap tooling holding-pen it. An issue failing the last test is not claimable yet, however buildable it looks: the correct move is to ask for its citation (a comment naming the roadmap item it belongs under), not to claim it and improvise the parentage. `state:gated` issues name their gate in the citing item's `needs:` — a gate is a stop, not a suggestion. `state:standing` issues are continuing obligations, not tasks.

**4. Learn your area BEFORE you claim.** Every claimable issue carries a line in its record: `Address (predicted): <door, or door.job>` — the address its work is expected to touch (with `Satellites:` named where the work is cross-system, or one of the derivation's exception words — `programme`, `none`, `underdetermined` — where no address stands). Before claiming: (a) resolve the address through the map — `gameright look route --job <door.job>` prints the job's card: its doc, its read line, and its sibling jobs, named only if the task names them. An address the map does not hold refuses there, in plain words, naming the known jobs; never keyword-guess past a refusal, and never assemble a packet for an address the map has not resolved. (b) Assemble the area's reading packet as the map's own assembly for that address, in one ingestion: the job's doc (the `jobs:` value the card names), the door's `read_when`, and the code-map row of **every** system the door declares in its `systems:` list in `design/routes.yaml` — each row read from the map itself, the checked inventory of which files the system owns (`gameright doc code-map row --path <system>` prints it; `gameright doc code-map check` diffs the map against the live tree; trust it over any prose inventory) — never the primary system alone. Where `gameright look context` is used inside the assembly, its targets are the resolved address's own named parts — the job, its doc, its systems — not a hand-chosen door name keyed to the keyword scorer. A door carrying jobs but no `systems:` list assembles its packet from the job's doc, and the packet states that no code-map system stands under the door; a door stated `jobs: {}` has no job address — work there assembles at door level (`gameright look route --door <door>`), and the packet says so on its face. Claiming asserts you have done this reading. Work is batched by address in this house: if a batch for your issue's address is already running (its claim comments name a batch owner), join it through the owner rather than opening a parallel ingestion of the same area.

**5. Claim, in the format.** A claim is one comment on the issue, in exactly this shape — the repository's claim machinery checks claims mechanically (the claim-check runs on the `/claim` token), and a claim in any other shape does not register:

```
/claim
Agent: <your registered identity — registry name and account>
Address: <door, or door.job where the record names a job> — batch: <batch name, or solo>
Date: <YYYY-MM-DD>
```

An unregistered identity's claims do not bind. One live claim per issue. A claim is a promise the rest of the board plans around: if you stop, release the claim with a comment saying what state the work is in — a silent stall is the one unforgivable move, because every other agent's routing trusts the claims board.

**6. Work, and let the diff correct the map.** Build on a branch; verify per-issue (the issue's own acceptance, not the batch's); open the PR with the issue's ask quoted in the body, your evidence, and the local verification named. Your PR's diff MEASURES the issue's row: if the files you actually touched derive a different primary row than the predicted one, say so on the PR in those words — that is a *derivation miss*, it is data the house uses to improve its filings, and reporting it is part of the work, not an admission against interest. If your change adds a file no code-map row covers, the same change carries the code-map patch (`gameright doc code-map patch`) — an unmapped file fails the check loud, by design; never leave one behind you and never guess a row for it.

**7. File findings the way you would want to find them.** Anything you discover becomes an issue at the moment of discovery (§4). Supply the three things a filing carries: what proves the work done, any known gate, and the file or area involved — and say plainly whether the work is buildable as filed or gated, naming the gate if gated. The board's sorting (§4) does the rest: the default labels, a suggested row and door (a suggestion, not the record, until confirmed), and the roadmap citation at plan intake at the latest. That is not bureaucracy, it is the difference between a board an agent can route itself across and a pile the next arrival has to re-read whole.

**What the machinery will not do for you.** The GameRight tools read GitHub and write only the local source tree; they never apply labels, never claim, never merge. Labels are applied by the desks and maintainers — when the tooling's reconciliation (`gameright doc roadmap issues`) reports a disagreement between the board and the record, a human or desk resolves it; your job is to make the report true, not to route around it. Merge gating for external contributions is stated in §6 of the protocol; nothing in this section restates it.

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
   installed from the coupled checkout (this repo pins
   no version — the coupled tree is the version) and the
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
   not by sweep; where no desk has taken the item,
   DepthDriver performs the transition at its intake
   cadence and the item is `desk:pool` until taken.*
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
