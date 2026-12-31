# The coupling pattern — coupled repos as live trees

**Status: settled** (DepthDriver #2112, with the GameRight companion
PR; the Author's brief of 2026-12-15). **Re-priced and re-settled
2026-12-30 — decision A, stated in the next section.** This is the house pattern:
every repo pair that consumes each other instantiates this document
rather than inventing its own arrangement. the game hub (both of
its dependencies) and isekai-time instantiate it in their own builds
after this one; the GameRight side of this build is the same
pattern's other face.

## The settled form — decision A (2026-12-30)

The pricing of 2026-12-30 (DepthDriver #2112, on its face) measured
this pattern against the Author's sentence:

> "The idea is that one pull from main on DD should also pull in
> the GameRight repo. I dunno where all of your extra steps and a
> venv came into this."

Her decision, 2026-12-30, verbatim: **"A — the idea kept whole;
accretions retired."** What stands settled under A:

- **The pull-carry is the design.** One pull on this repo's main
  pulls the GameRight repo with it; the githooks advance is that
  idea's form. The pull alone cannot carry exactly two things,
  and both stand inside its machinery, not beside it: a change to
  the distribution *set* (the advance's install-metadata refresh)
  and a program the gates can execute (the prescribed venv's
  editable installs — the pull's view, one setup act per clone).
  Every other step past the pull justifies itself in the pull's
  terms or retires.
- **The nested repo is a working repo.** The Author's
  declaration, 2026-12-30, verbatim: "Another part of this
  setup's concept is that DD workers should be able to fix GR
  issues they encounter in place (within the GR repo nested
  within the DD repo) so they can get those freebies when they
  arise." The coupled checkout is a checkout, never a worktree:
  all work in it happens in worktrees off it, on either repo's
  courses. A DepthDriver seat that meets a GameRight defect in
  its course fixes it in place, in this form:
  1. Claim the GameRight card in place, in GameRight's fixed
     claim form, gated on GameRight's standing claims for the
     same door/job read in the act — an in-place claim is gated
     for anything conflicting. The claim itself is the GameRight
     desk's notification; no relay stands between.
  2. Fix in a GameRight worktree off the coupled checkout (its
     own venv where the fix's gates need one, scoped to the
     course and removed at the landing).
  3. Land the fix through GameRight's own doors whole — its
     gates, its watcher verdict, its strict landing.
  4. Consume the fix only once landed, via the pull. The
     encountering course's own gates keep judging with the
     coupled tree at its landed head until then.

  Routing a GameRight defect to the GameRight desk is retired as
  the default: in-place is the default, and routing stands for
  named exceptions only — a conflicting claim standing, a
  GameRight design question, a fix larger than the course that
  met it.
- **The two-installs rule.** No handed or gate invocation runs
  with two GameRight installs on its path. A fix worktree's venv
  is scoped to its course and removed at landing.
- **The venv layer's scope.** Its statements stand on this
  house's own consumption alone: the gates execute a `gameright`
  program, and the editable install makes the pulled tree that
  program. The published-distribution form is the release-time
  form and carries no weight in the present pricing (the
  Author's correction, 2026-12-30).
- **Accretions named for retirement** — named here so they are
  not carried as standing practice beside the settlement; each
  retirement's home card is the DepthDriver desk's filing,
  pointed from #2112's face:
  - the status venv's dedicated second checkout and its
    pull-plus-reinstall refresh discipline — **retired**
    (DD #3181): the status read runs from the coupled tree in
    the path form, the caller's environment taking the tree's
    path set and entry point with no install standing beside
    it; the second checkout and the venv are removed in the
    retirement's landing act. The packet's run stays its
    consumer's act;
  - per-act venvs standing beyond the two-installs rule — the
    standing population is swept under the rule;
  - `tools/coupling.py`'s hand-carried byte-identity — the verb
    stands in each tree (each tree's hooks run it); its identity
    re-homes onto GameRight's toolsets or relaxes to a versioned
    copy, the form decided with the GameRight desk.

## Why

Two repos that consume each other used to trade **installed
copies**: the consumer pinned, installed, or vendored a snapshot of
the producer, and every verdict the consumer issued was issued against
a copy that could silently lag the producer's main. The pin was
abolished and then the snapshot remained — latest-always installs
still judge with whatever a package index last served. The
Author's ruling replaces the snapshot with the tree itself:

- changes to the dependency made from inside the host's setup go
  to the dependency's own repo;
- pulling main on either repo pulls main on both;
- neither pull ever fails on the other repo's account.

## The four terms

Every instantiation states itself in these four terms:

- **Residence** — how the dependency sits in the host setup. The
  dependency is a **live checkout beside the host** (a sibling
  clone of its own repo), never a copy inside the host's tree and
  never an installed snapshot. Where the host consumes the
  dependency's tooling, the host's prescribed venv holds
  **editable installs of that checkout**, so the venv is a view on
  the tree: advancing the tree advances the tooling, and the gates
  name the tree's version and HEAD as the verdict's provenance.
- **Forward carrier** — what advances the dependency on a host
  pull. The host's committed hooks (`.githooks/post-merge`,
  `.githooks/post-checkout`) run the host's `tools/coupling.py
  advance`, which fast-forwards the dependency checkout to its
  origin main and refreshes the consuming venv's install metadata
  when the tree moved. Where the host's coupling tool copy is
  generated from that dependency (the tool's home is GameRight's
  tree), the same advance refreshes the generated copy from the
  advanced tree.
- **Reverse carrier** — what advances the host on a dependency
  pull. The same pattern's other face: the dependency carries the
  same hooks, and the tool in its own standing — the source in
  the tool's home tree, a generated copy in the other trees —
  with the host declared as *its* partner, so a pull in the
  dependency's checkout advances the host checkout the same way.
- **Edit flow** — how edits in the dependency commit and push
  home. There is no vendored copy to edit: the dependency's files
  are edited **in its own checkout**, which is an ordinary clone
  of its repo, so its work commits and pushes to its own repo
  through its own doors (branches, its own gates, its own PRs).
  Working on the dependency from the host setup is opening its
  checkout — the host's tooling already runs from that tree, so a
  fix made there is the tooling the host judges with the moment it
  lands.

## The parts every instantiation carries

1. **`coupling.toml`** at the repo root: the declaration. Partners
   by name, repo URL, default sibling directory, and branch; plus,
   for a partner whose tooling this repo consumes, the package
   paths inside the partner tree and the prescribed venv. Only
   what is true everywhere is committed — machine-specific state
   (where a checkout actually lives here) is git config, never
   committed.
2. **`tools/coupling.py`**: the one moving part, stdlib-only.
   Its one home is GameRight's tree (DD #3183, retiring GR
   #2022's byte-identical hand-carry): every other coupled repo
   carries a **generated copy** of it — written by `setup` from
   the coupled GameRight tree, refreshed by `advance` when that
   tree moves, marked as generated in its header, and never
   edited where it stands generated. A fix to the tool lands in
   GameRight's tree through GameRight's doors and reaches the
   other trees by the pull, as content; a source that does not
   yet carry the generated form is not generated from — the copy
   stands as committed and the verbs name the standing. Four
   verbs:
   - `setup` — the one-time per-clone act: set `core.hooksPath` to
     the committed `.githooks`, record each partner's path in git
     config (`coupling.<name>.path`), clone a partner that is
     missing into its sibling directory, and — for a partner this
     repo consumes — state the path set the partner tree's own
     declaration derives (the path form, GR #2924: no venv is
     built and nothing is installed). Where this tree's tool copy
     is generated from a partner the run located, setup is also
     the act that writes the copy.
   - `path` — print one consumed partner's path set, one line and
     nothing else, for a consumer's shim to put on its import
     path (GR #2924).
   - `advance` — the hooks' verb: for each partner, fetch, and
     fast-forward to origin main **only** when the checkout is on
     the declared branch, clean, and not diverged. Anything else —
     missing, offline, dirty, wrong branch, diverged — prints a
     note naming the state and leaves the tree alone. Advance
     always exits 0: **a coupling failure is a note, never a
     failed pull.**
   - `status` — the read: each partner's path, HEAD, relation to
     its origin main, and the venv's coupling state — and, where
     the tree's tool copy is generated, its drift against its
     source, named: current, behind (the differing files), or
     unreadable against a source that does not stand or does not
     yet carry the form.
3. **`.githooks/post-merge` and `.githooks/post-checkout`**: thin
   shims that run `advance` and always exit 0. Post-merge is the
   pull carrier; post-checkout (branch checkouts only) is the
   work-starting carrier. Between them, advancement fires when a
   pull merges and when a branch is checked out; a no-op pull
   advances nothing, and `advance` is the manual verb for that
   case — the pattern names this limit rather than hiding
   it.
4. **The finder rule** for consumed tooling: the consumer's gate
   tools resolve the partner's executable in their standing order
   (an explicit override first — DepthDriver's is `$GAMERIGHT_BIN`
   — then PATH, then the prescribed venv), and the verdict names
   the tooling's version **and**, when the venv carries its
   coupling marker, the coupled tree's live HEAD.

## The CI form

CI has no standing checkouts, so a workflow instantiates the same
shape transiently: check the partner out at its main beside the
consumer (DepthDriver's workflows use `.coupling/<Partner>`,
gitignored), then run the consumer's own setup in its CI form
(`tools/coupling.py setup --partner-path … --no-config`). The
same setup regenerates the tree's coupling tool copy
from the checked-out partner where that partner carries the
generated form, so CI runs the source's current tool form as a
coupled workstation's pull leaves it. CI therefore judges with the
partner's main exactly as a coupled workstation does — no surface
keeps a published-copy route.

## Guards, stated once for every instantiation

- Fast-forward only; never a merge, never a push, never a touch of
  a dirty tree.
- A partner on the wrong branch, diverged, offline, or missing is
  a printed note; the pull or checkout that triggered the advance
  succeeds regardless.
- No consumption refresh follows the advance (the path form,
  GR #2924): a consumer reads the partner tree as it stands at
  invocation, so a tree that moved is consumed moved, with no
  install standing between to restate. The one refresh the
  advance performs is the generated tool copy's, where a tree's
  copy is generated from the partner that advanced.
- Per-clone setup is one command and idempotent; a fresh clone is
  uncoupled until it runs, and says so (`status`) rather than
  pretending.
- A generated tool copy is machinery output: never hand-edited
  in the tree that carries it. A hand edit is drift — named by
  `status`, cured by regeneration from the source, never by
  carrying the edit back by hand.

## Environment note

On hosts whose git is wrapped, per-clone config does not stand
the way plain git would keep it. This VM's agent shells are the
measured case (verified 2026-12-15): the wrapper forces
`core.hooksPath=/dev/null` for plain invocations and quarantines
repo-local keys it does not recognise — a written
`coupling.<name>.path` is gone at read-back. Two things carry such
a host, and the pattern names both rather than pretending
the wrapper away: the **declared sibling default** (every house
layout keeps coupled checkouts as siblings, so resolution lands
without config), and the caller's lever for the hooks,
`git -c core.hooksPath=.githooks pull` — the same note
the hub repo's PR #170 recorded for its hooks. `setup` verifies
every config write by reading it back and names what actually
stands. On an ordinary clone (the laptop's plain git, CI) the
one-time config suffices as written.

## The roster

- **DepthDriver ⇄ GameRight** — this build (DD #2112 + the
  GameRight companion). DepthDriver consumes GameRight's six
  generic toolsets; GameRight consumes no DepthDriver code, so its
  face is the reverse carrier alone.
- **The game hub's repo** — the hub instantiates the pattern for
  both its dependencies (DepthDriver, GameRight). Its PR #170 submodule
  arrangement predates this pattern and is superseded by the
  instantiation there.
- **isekai-time** — its desk instantiates the pattern for its
  couplings.
- **The demo repo** — outside the coupling on fact, not
  exemption: it holds no GameRight, and its tree collides with
  like every file. Nothing to couple, everything to collide with.
- **theoviralogy** — consumes no code dependencies; out of scope
  on that ground alone.
