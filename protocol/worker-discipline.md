# Worker discipline: worktrees, claims, and PR shape

Status: settled — in force (Vira, 2026-12-07 / 2026-12-08 /
2026-12-09).

The claim flow itself — `/claim`, draft PR immediately, check in at
least every 90 minutes, one topic per PR — is the repo-root
`AGENTS.md` (§§1–2). This protocol carries the standing rules around
it that the root file does not.

## Own worktree, never the shared checkout

Workers do DepthDriver work in their **own git worktree**. The shared
main checkouts — the DepthDriver checkout in the agent workspace on
the VM, and the one under Vira's `source\repos` on the laptop — are
**not** workspaces: never switch their branch, never commit in them,
never leave them dirty.

Why: a sibling worker's branch switch under the shared checkout
already cost one job a lost commit (2026-12-07). A worker that finds
the shared checkout dirty or off main reports it; it does not clean
it up as a side quest.

## Claim discipline, extended

- Confirm the claim landed before writing code: the issue carries
  your assignment and the `claimed` label (root `AGENTS.md` §1). An
  account holds at most **10** claims.
- Work is tracked in GitHub issues: every piece of work has an issue
  in this repo, filed before or at dispatch, closed when the work
  lands. **New findings become issues at the moment they are found**
  — an audit gap, a defect, a failure cause that is a code fault —
  each with its evidence, never only a line in a report.
- A dispatched worker without an issue, or a landed PR whose issue
  stays open, is a tracking bug: fix it on sight.

## Charges: premises and handoffs

Two standing rules on the desk's charge form (issue #3016), priced
by DD #3015's course:

- **A charge's priced premises are face-read before the charge is
  sent.** A PR, a card, or a state a charge prices as standing —
  green, mergeable, open, blocked — is read at its face in the
  charging act; a premise the face refuses is corrected in the
  charge, not discovered by the seat. (The #3015 tail charge priced
  PR #2995 as standing green and mergeable; the seat's face-read
  found it superseded whole and refused the literal order — the
  recovery was the seat's, the loss was the charge's.)
- **A handoff's no-action branch never closes a course with acts
  outstanding.** A background-completion handoff is a notification
  inside the course, never the turn's question; a seat with acts
  outstanding continues on it, in the act. The course closes on
  its landing record, not on a notification's branch. (DD #3015's
  first seat answered such a handoff with nothing-to-do — PR
  unsettled, the build unstarted, its named progress reports
  unposted.)

## Acceptance acts name their transport

A charge's acceptance act — the act that proves the work — that
names a target on another machine names its **transport** in the
same breath: the standing route by which the worker stands in
front of the target (the laptop queue's read forms, a served
surface, a copied-down surface with its manifest — whichever the
house already sanctions). A charge that names no transport
carries the absence as a stated gap. A worker who finds its
acceptance target across a machine boundary with no transport
named stops and names the gap to its desk; it does not invent
the route in the course (issue #3017; the specimen is issue
#2993's first seat — the charge's acceptance read named the
served game on the gpu-host and no route, the seat invented
one, and the invented extraction drew the execution-risk flag
the course then spent two successions on).

## PR shape

- **Every PR body carries a live task list**: a markdown checklist of
  the work's pieces, in landing order, checked off as each piece
  lands (model: PRs #271/#272). Vira reads these to see what is
  happening at a glance. Workers keep the list current as they go —
  an out-of-date checklist is worse than none.
- One topic per PR, the whole topic in it. PRs that stack do so
  bottom-up.
- Verification is **CI-first**: push, and PR CI is the gate. A local
  `tools/check_pr.py` run is an optional pre-push read, never a
  substitute verdict. Suite-scale verification is not run locally
  at all (issue #2603): the suites CI carries as board jobs — the
  e2e suites, the full unit suite — are verified by opening the PR
  and reading the board's result through the watcher
  (`gameright status pr-verify`), and the heavy queue refuses a
  suite-class submission that asks for anything else. A suite run
  against a live failure — diagnosis, not verification — is a
  different act: it declares itself at submit, `--class suite
  --diagnostic`, and the declaration is stamped on the job's
  record. The one required local run is the pre-PR
  landing gate (next section): discipline before opening, not a
  verdict. Never merge without all checks green; if CI shows no
  runs at all, see `ci-diagnosis.md` before anything else.
- **Local prove follows the change's reach** (issue #2925, the
  position stated on issue #2853): a local run runs the selection
  the change touches — `tools/affected_tests.py`'s selection and
  `tools/check_pr.py`'s scoped guards, both reading the registry
  in `design/affected.yaml` — never the whole suite as a habit.
  A re-gate after a fix is delta-scoped: the gate's marker
  carries a byte-identical tree's verdict, and an advanced tree
  is judged over the range since the marker (issue #2602). A
  head the watcher reads green on the board is not re-proved
  locally. A full local suite run is a deliberate, named act —
  diagnosis, declared as such — never a default.
- **The changelog label is assigned at the merge, never authored**
  (issue #2180; the weekly mode, GameRight #1994; the merge form,
  issue #2936; the landing-head form, issue #3015; the
  machinery-composed form, issue #3095): an entry flies under the
  working name `next-<slug>.md` through its PR. The assignment is
  the machinery's act, not the seat's: when the PR is armed for
  landing, the machinery runs the merge act on the head merged
  to the current main tip, `gameright doc changelog land
  --merged`, and pushes the composition to the branch under its
  own identity; it re-executes on every move of main beneath
  the armed PR, composing always from the pre-composition head.
  The board judges the composed head whole, the numbered entry
  included: the check verifies the carried label by
  recomputation over the base chain, so the number is the
  machinery's, taken at the serializing point. The PR then
  merges with its entry already numbered — no assignment PR
  follows a landing. A head containing the current main tip is
  judged as a landing head: an entry standing unnumbered at the
  tip fails the check, naming the composition the machinery
  owes, so no uncomposed head is landable by any hand. The
  seat's landing acts are the arming, the verdict read, and the
  cure of the work if the verdict names the work — nobody runs
  the merge act by hand on a landing head. There is no other
  branch-side assignment — the branch step refuses, naming the
  merge act. Nobody renumbers an entry by hand; a red changelog
  check is never cured by renaming the file. The engagement of
  this form — GR #2129's cure first — stands in the pre-PR
  landing gate section below.
- **Baselines land as claims, chained at landing** (issue #2935;
  the landing-head form, issue #3053, its records half
  re-formed to the chain-form judgment with the history
  guard, issue #3069; the machinery-composed form, issue
  #3095; the growth ledger's
  rendered-at-landing form, issues #2211/#2256, stands within
  it): in a branch, a size-baseline
  change is claims only — the save (`gameright prove baselines
  --save --allow-raise "<reason>" --raise-issue #<issue>`)
  writes the decision as a claim under
  `state/baseline-records/<baseline>/`, the change's growth
  record is authored as a claim (baseline, path, to, reason,
  issue — no `from`) in `design/baseline-growth.d/`, and the
  baseline JSONs and `design/baseline-growth.json` stand as
  they stood at the base. Nobody re-saves a baseline JSON in a
  branch, and nobody chains a record by hand against a moving
  base: the old in-branch re-save, and the merge-up
  `--landing-with` re-derivation a seat ran as a cure when two
  sides' chains interleaved, retired with this form. Nobody
  authors a `resolve` record by hand either: a resolve is the
  derivation's cure over a forked chain, not a chaining
  output — where a fork stands, the cure re-forms (the claim
  re-stated so the machinery chains it, or the decision taken
  to a weighing). The
  landing act is the machinery's: on the PR's arming it runs
  over the head merged to the current main tip and is pushed
  to the branch under the machinery's identity — re-executed
  on every move of main beneath the armed PR, composing
  always from the pre-composition head. Its steps, in order:
  the chaining — the coupled landing store over the merged
  head's tree (`gameright prove baselines --save
  --landing-with <the main tip the head contains>`), which chains
  every standing claim from its entry's standing head, in landing
  order, and materializes the baseline JSONs from the folds; the
  assembly — `python tools/baseline_growth.py --assemble
  --base <the landing head's base>`, which assigns each growth
  claim its `from` from the entry's value in that base's
  chain, staging claims on one entry in ascending-`to` order;
  then the render below. The assembly those steps produce is
  the merge act's mechanical production — no part of it is
  authored: an assembled growth record, a materialized JSON
  or the rendered ledger that differs from the machinery's
  production over the merged tree is a hand composition,
  whoever wrote it. The board judges the landing
  head whole, chained claims, folds and render included, and
  judges it in the landing-head form (issue #3053, re-formed
  by issue #3069; the machinery-composed form, issue #3095):
  a head containing the current main tip is judged as a
  landing head in every landing context — its claims chained,
  its assembly the machinery's production, each claimed only
  on exact agreement — and an unchained claim at the tip
  fails, naming the composition the machinery owes. The pawl
  recomputes the growth assembly
  outright from the base's chain and the change's claims and
  claims it only on exact agreement, and judges the records
  chain in the machinery's form — the added records a
  single-after chain from each entry's standing head, in the
  order they stand, the final record carrying the entry's
  landed raises steps whole — naming any record that
  composes over the chain, breaks it, or truncates its
  history. No landing PR follows a merge.
- **The growth ledger is rendered at landing, never carried**
  (issues #2211/#2256; the landing-head form, issue #3015; the
  machinery-composed form, issue #3095): a PR
  carries its size-baseline records as growth records in
  `design/baseline-growth.d/` and leaves
  `design/baseline-growth.json` as it stood at its base while the
  work is in flight. At the landing the render runs as the
  machinery's last step in the landing act, over the composed
  head: first
  `python tools/baseline_pawl.py --landed --allow-unrendered` on
  the merged-up tree (a hand-carried record fails there, in the
  open, instead of being rendered away), then
  `python tools/baseline_growth.py --write`, and the rendered
  ledger rides the work PR inside the machinery's composition
  — no render PR follows a landing. The pawl claims exactly that shape in a
  landing change by recomputation (issue #3053): the ledger
  must be the byte-exact render of the growth records the
  recomputation produces from the base's chain and the
  change's claims, and every other ledger diff is refused,
  so a render bundled
  with any other move in the pawl's surface, or rendered from a
  moved base, comes back: if main moves growth records under an
  armed branch, the machinery re-executes the composition
  against the new tip — no seat re-renders by hand.
  After the merge, `python tools/baseline_pawl.py --landed` on
  main reads the landed ledger whole. Until issue #2256 a
  workflow carried the render by direct push; branch protection
  declines those pushes, so the carry is gone — the render
  rides the branch as the machinery's composition, never a
  push to main behind the merge.
- **The baselines' database form** (issue #3230, GameRight
  #2976's Step 3 cutover): the record populations stand in
  baselines_depthdriver and the tree carries the renders —
  the steps above stand as the file form's record, for the
  trees whose populations stand. A branch's save banks its
  claims as rows under the branch's context through
  GameRight's repointed record acts; chaining is the
  landing act over rows; the fold files and the ledger are
  refreshed as the database's renders. The pawl reads each
  side's form from its tree: in the database form it judges
  the renders and the change's shape (a render deleted
  fails; a hand-edited or stale render is named from the
  tree alone; record files standing over a crossed base
  are refused), and the renders' correspondence to the
  rows — a record in a render with no row carrying it, a
  row no render carries — is adjudicated in the weekly
  consolidation act's seat-side course, where the database
  is reachable. `tools/baseline_growth.py` names the
  database form and writes nothing where the population
  does not stand.
- Branch hygiene: `delete_branch_on_merge` is enabled on this repo,
  so merged PRs clean up automatically. Workers on unmerged or
  abandoned work delete their remote branch when the job ends without
  a merge.

## The pre-PR landing gate

A branch does not become a PR until the preventable set passes
locally on it:

    python tools/pre_pr_gate.py

The gate (issue #1994) runs the deterministic, locally-knowable
discipline checks through the repo's own entry points, exactly as
CI invokes them: the GameRight changelog check and prove umbrella
(its selection over this tree carries no size check — file-cap,
docs-size and script-cap stood down in every course by issue
#3167, under the Author's ruling of 2026-12-30; the weekly sweep
is the size system's only running form),
`tools/check_pr.py`'s scoped guards, and the claim's standing on
the issue. Each check reports PASS / MISS with the failing tool's
own remediation words; a check that cannot run here is reported
NOT RUN, and every check the gate does not run is named with its
reason. The gate is part of DONE-before-open in every claim and
build brief, the way a Critic pass is part of DONE for media.

The two GameRight-grammar checks — prove and the changelog
check — are consumed through the harness's own done-before-open
command, `gameright status landing-check`, over this tree's
declaration at `design/landing.yaml` (issue #2013): the
declaration names each check's command and the fix its miss
prints, and the gate renders landing-check's per-entry verdicts
in its own PASS / MISS / NOT RUN surface. The rest of the set
stays as direct steps in the gate, by shape: the claim check
names the branch's own issue, demo freshness is a probe on the
gate's own interpreter, and the scoped guards are computed from
the change's own files — none is a static command a declaration
can name, and the gate says so where each runs.

The landing verdicts carry the at-the-tip judgment (issue
#3095): a head that contains the current main tip is judged
as a landing head in every landing context — its entry
numbered, its claims chained, its ledger rendered, its
fingerprint seq assigned, each output claimed only on exact
agreement with the context's recomputation — so a
claims-only head passes at any base short of the tip and
fails at the tip, naming the composition the machinery owes.
The composition itself is the machinery's act, in the
standing order — changelog land; baselines chaining; growth
assembly; ledger render; fingerprint land — executed on the
PR's arming trigger over the head merged to the current tip,
pushed to the branch under the machinery's App identity, and
re-executed on every move of main beneath the armed PR,
composing always from the pre-composition head. No
composition rides after a verdict; no bypass identity is
created; no protection setting moves; the merge queue is
not adopted.

The engagement, stated once: this form engages with issue
#3095's build — GR #2129's cure (the land act assigning in
landing order, its verification judging against the check's
recomputation) lands before the at-the-tip judgment engages,
and the build's composition executor carries the composition
the judgment judges. Until that build lands, the crossing
form stands: a seat composes the landing act on the landing
head by hand — the changelog land act, the baselines
chaining and growth assembly, the ledger render, the
fingerprint land, in that order — and the board judges the
composed head whole. PRs in flight at the build's landing
keep the crossing form until they land; the build's own
landing is the crossing form's last, and no new
seat-composed landing arms after it.

The gate is not a substitute verdict — CI still judges the PR, and
the unit suite is deliberately excluded: genuine test failures are
signal, not discipline, and a test-red PR is a normal working
state. What the gate removes is the open → red → fix → green loop
on checks the branch could have run itself (PR #1980 and the
triage wave's first eight PRs are the measured pattern).

A gate run holds one of the host's two gate slots for the whole
run (issue #2349). Finishing passes run in parallel by design,
and before the slot an uncapped drain stacked eight-plus gates
on this 1.5-CPU box until each stretched past a thousand seconds
and a working pass read as a hang. The cap is mechanism, not
convention: at most two gates run their checks on this host at
once, whatever the drain's width. A gate that finds both slots
held prints that it is waiting, and repeats the word every
30 seconds — **a gate printing its waiting lines is queued, not
hung**; read the slot directory (`~/.cache/dd-pre-pr-gate/`)
to see which pids hold the host. Do not kill a waiting gate,
and do not read its silence between heartbeats as a stall.

Re-gating is delta-scoped (issue #2602). A green run writes a
marker in the worktree's git directory, keyed by branch and
carrying the run's head and tree; only a green run writes it.
The next run reads the marker: a tree byte-identical to the
marker's owes no tree-bound check a run — the verdict carries,
and only the claim is read live, because its input is the
board, not the tree — and any other advance is judged over the
union range since the marker's head, the branch's own advance
plus everything the base brought in, instead of the whole set
from the top. A marker that cannot be read, names another
branch, or was left behind by a rebase is answered with a full
run and its reason printed — never a silent reset. This is
also the claim-check trap's cure: a PR-body cure still needs
its empty push to re-fire the board's claim check, but the
gate run that push obliges is now a carried verdict plus one
live claim read, not a full run on an unchanged tree.

Run through the heavy queue, the gate travels under its own
class (issue #2602): submit with `--class gate`, never under a
borrowed suite or release-check class. A gate-class job is
admitted the moment the queue's runner sees it and is never
counted against the queue's cap — the gate starts when the
seat asks, and its concurrency bound is the two host slots
above, not the queue.

The gate pins nothing and installs nothing: it judges with the
GameRight tooling the repo's finder resolves at run time —
$GAMERIGHT_BIN, then PATH, then the dedicated ~/.venvs/gameright
environment, which since the coupling (issue #2112,
protocol/coupling.md) holds editable installs of the coupled
GameRight checkout — never the repo venv, so the house's repos
always test on the current tree. An install that cannot answer a command fails a capability
probe — reported NOT RUN — never a version verdict; pinning is an
optional per-project choice, never a requirement of the gate.

Sequencing with the claim flow (root `AGENTS.md` §§1–2): the
`/claim` still comes first, and `/checkin` comments carry the
claim's liveness while the branch matures locally; the draft PR
opens once the gate passes. A worker who must stop early still
pushes the branch and opens the draft as the handoff, gate or no
gate — the draft exists for that exception, not as the default.

A PR that opens red on a check the gate covers is a **procedure
miss**: the owning desk names it in its hourly batch, so the rate
is visible rather than anecdotal.

## Concurrency: the thread pool

Worker concurrency is a **thread pool** (Vira, 2026-12-09 — this
replaces the flat stream caps of 2026-12-07/08):

- Each side chat holds **1 reserved worker** — always available to
  that chat, never borrowed.
- A shared **pool of 10 extra worker threads** sits on top; any
  single side chat may draw **at most 5 pool threads** at once, so a
  chat's ceiling is **6 concurrent workers** (1 reserved + 5 pool).
- At most **1 DepthDriver task that requires the GPU** runs at a
  time — there is one GPU, so GPU work serializes (the laptop queue
  already enforces this for live laptop work). This hardware rule
  survives the pool model.
- Before dispatching, count the chat's live workers against its
  reserved slot + pool draw and the pool's remaining threads.
  In-flight work is never killed to satisfy the pool — it drains;
  the pool gates new starts.

## Environment

- All DepthDriver Python runs through the repo venv: the `python` in
  the checkout's `.venv`. System python has no Playwright; do not
  create a fresh venv per run. (A cold start on a new machine: the
  three-command read in root `AGENTS.md` §3 — `gameright setup
  install-check`, `gameright prove deps`, `tools/env_check.py`.)
- Use the repo's own MCP server (`dd mcp`, via the repo venv,
  read-only unless `--write` is needed) for catalogs, roadmap,
  status, Verify, feedback, and game data instead of grepping files.
  The server spec is `design/mcp-server.md`.
- `gh` is the primary GitHub route (logged in as ViraXVespa); plain
  `git push` over the MCP snapshot push.

## Decided

- 2026-12-07 (Vira): workers work in their own git worktree, never
  the shared checkouts — a sibling worker's branch switch under the
  shared checkout cost a job a lost commit the same day.
- 2026-12-08 (Vira): work is tracked in GitHub issues — every piece
  of work has an issue in this repo, filed before or at dispatch,
  and new findings become issues at the moment they are found, each
  with its evidence.
- 2026-12-08 (Vira): every PR body carries a live task list in
  landing order, and verification is CI-first — PR CI is the gate, a
  local check is an optional pre-push read.
- 2026-12-08 (Vira): at most 6 concurrent DepthDriver work streams;
  count the live streams before dispatching, and in-flight work
  drains — the cap gates new starts, never kills running work.
- 2026-12-09 (Vira): the flat stream caps are replaced by the thread
  pool — 1 reserved worker per side chat plus a shared pool of 10
  extra threads, at most 5 pool threads per chat (a chat's ceiling
  is 6 concurrent workers); at most 1 concurrently-running
  DepthDriver task that requires the GPU. Count a chat's live
  workers before dispatching; in-flight work drains — the pool
  gates new starts, never kills running work.
- 2026-12-14 (Vira): the pre-PR landing gate — a branch does not
  become a PR until the preventable set passes locally
  (`tools/pre_pr_gate.py`, issue #1994); a preventable red on an
  opened PR is a procedure miss, named in the owning desk's hourly
  batch. Test failures stay signal, never discipline.
