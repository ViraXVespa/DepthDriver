# The coupling pattern — coupled repos as live trees

**Status: settled** (DepthDriver #2112, with the GameRight companion
PR; the Author's brief of 2026-12-15). This is the house pattern:
every repo pair that consumes each other instantiates this document
rather than inventing its own arrangement. WhatDwellsBelow (both of
its dependencies) and isekai-time instantiate it in their own builds
after this one; the GameRight side of this build is the same
pattern's other face.

## Why

Two repos that consume each other used to trade **installed
copies**: the consumer pinned, installed, or vendored a snapshot of
the producer, and every verdict the consumer issued was denominated
in a copy that could silently lag the producer's main. The pin was
abolished and then the snapshot remained — latest-always installs
still judge with whatever a package index last served. The
Author's ruling replaces the snapshot with the tree itself:

- changes to the dependency made from inside the host's setup go
  to the dependency's own repo;
- pulling main on either repo pulls main on both;
- neither pull ever fails on the other repo's account.

## The four terms

Every instantiation denominates itself in these four terms:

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
  when the tree moved.
- **Reverse carrier** — what advances the host on a dependency
  pull. The same pattern's other face: the dependency carries the
  identical hooks and tool, with the host declared as *its*
  partner, so a pull in the dependency's checkout advances the
  host checkout the same way.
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
2. **`tools/coupling.py`**: the one moving part, stdlib-only,
   carried identically by every coupled repo. Three verbs:
   - `setup` — the one-time per-clone act: set `core.hooksPath` to
     the committed `.githooks`, record each partner's path in git
     config (`coupling.<name>.path`), clone a partner that is
     missing into its sibling directory, and build the consuming
     venv as editable installs of the partner tree, stamping it
     with a `coupling.json` marker (partner, path, HEAD).
   - `advance` — the hooks' verb: for each partner, fetch, and
     fast-forward to origin main **only** when the checkout is on
     the declared branch, clean, and not diverged. Anything else —
     missing, offline, dirty, wrong branch, diverged — prints a
     note naming the state and leaves the tree alone. Advance
     always exits 0: **a coupling failure is a note, never a
     failed pull.**
   - `status` — the read: each partner's path, HEAD, relation to
     its origin main, and the venv's coupling state.
3. **`.githooks/post-merge` and `.githooks/post-checkout`**: thin
   shims that run `advance` and always exit 0. Post-merge is the
   pull carrier; post-checkout (branch checkouts only) is the
   work-starting carrier. Between them, advancement fires when a
   pull merges and when a branch is checked out; a no-op pull
   advances nothing, and `advance` is the manual verb for that
   case — the pattern denominates this limit rather than hiding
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
(`tools/coupling.py setup --partner-path … --no-config`, with
`--venv …` or `--current` choosing where the editable installs
land). CI therefore judges with the partner's main exactly as a
coupled workstation does — no surface keeps a published-copy
route.

## Guards, stated once for every instantiation

- Fast-forward only; never a merge, never a push, never a touch of
  a dirty tree.
- A partner on the wrong branch, diverged, offline, or missing is
  a printed note; the pull or checkout that triggered the advance
  succeeds regardless.
- The advance's consumption refresh reinstalls the editable
  packages with `--no-deps` (metadata currency only), and only
  into a venv whose coupling marker names the tree that advanced —
  a venv coupled to another checkout of the partner is not the
  advance's business. A partner change that alters the dependency
  set itself is a `setup` re-run — denominated here so nobody
  reads a stale dependency set as the pattern failing silently.
- Per-clone setup is one command and idempotent; a fresh clone is
  uncoupled until it runs, and says so (`status`) rather than
  pretending.

## Environment note

On hosts whose git is wrapped, per-clone config does not stand
the way plain git would keep it. This VM's agent shells are the
measured case (verified 2026-12-15): the wrapper forces
`core.hooksPath=/dev/null` for plain invocations and quarantines
repo-local keys it does not recognise — a written
`coupling.<name>.path` is gone at read-back. Two things carry such
a host, and the pattern denominates both rather than pretending
the wrapper away: the **declared sibling default** (every house
layout keeps coupled checkouts as siblings, so resolution lands
without config), and the caller's lever for the hooks,
`git -c core.hooksPath=.githooks pull` — the same note
WhatDwellsBelow PR #170 recorded for its hooks. `setup` verifies
every config write by reading it back and names what actually
stands. On an ordinary clone (the laptop's plain git, CI) the
one-time config suffices as written.

## The roster

- **DepthDriver ⇄ GameRight** — this build (DD #2112 + the
  GameRight companion). DepthDriver consumes GameRight's six
  generic toolsets; GameRight consumes no DepthDriver code, so its
  face is the reverse carrier alone.
- **WhatDwellsBelow** — the hub instantiates the pattern for both
  its dependencies (DepthDriver, GameRight). Its PR #170 submodule
  arrangement predates this pattern and is superseded by the
  instantiation there.
- **isekai-time** — its desk instantiates the pattern for its
  couplings.
- **WhatDwellsBelow-demo** — outside the coupling on fact, not
  exemption: it holds no GameRight, and its tree collides with
  like every file. Nothing to couple, everything to collide with.
- **theoviralogy** — consumes no code dependencies; out of scope
  on that ground alone.
