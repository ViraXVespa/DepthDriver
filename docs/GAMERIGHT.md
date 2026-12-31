# GameRight tooling

DepthDriver uses [GameRight](https://github.com/ViraXVespa/GameRight) as
**coupled tooling** for its roadmap, code map, design documentation,
and changelog (the adoption is issue #585). GameRight is never a DepthDriver runtime
dependency: nothing in the shipped `dd` package imports it, it is not in
`requirements.txt` or `pyproject.toml`, and this repo carries no copy
of it — the GameRight checkout beside this one is GameRight's own
clone, and it is the tooling (issue #2112).

## The coupling: GameRight as a live tree

DepthDriver and GameRight are coupled under the house pattern
([`protocol/coupling.md`](../protocol/coupling.md)): neither repo
consumes an installed copy of the other. The GameRight checkout
sits beside this one; this repo's hooks advance it to GameRight
main on every pull, GameRight's hooks advance this repo the same
way, and edits to GameRight are made in that checkout and pushed
to the GameRight repo through its own doors.

DepthDriver is a non-Godot project, so it consumes GameRight's seven
generic toolsets — no Godot toolsets, no metapackage:

- `gameright-core` (arrives with any toolset; listed for completeness)
- `gameright-look`, `gameright-prove`, `gameright-doc`,
  `gameright-media`, `gameright-img`, `gameright-signal`

The toolset list lives in [`coupling.toml`](../coupling.toml) as
package paths inside the GameRight tree. The prescribed venv
(`~/.venvs/gameright`, never the repo venv) holds **editable
installs** of that tree, so the venv is a view on the checkout:
pulling GameRight main is updating the tooling, with no install
step and no version named anywhere — the tree is the version, and
the gates name its version and HEAD on every run (the naming
discipline of issue #1222, carried from installs to the tree; the
dated sections below record how the route got here). An install
whose version cannot be named still fails plainly instead of
silently judging with old tooling.

Set a clone up once:

```
python3 tools/coupling.py setup
```

That points git at the committed hooks, clones GameRight beside
this checkout if it is missing, records where it lives in this
clone's git config, and builds the venv. The same setup writes
this repo's coupling tool copy from the GameRight tree — the
tool's one home (DD #3183) — and `advance` refreshes that copy
when the tree moves. `python3 tools/coupling.py
status` reads the coupling's state, the generated copy's drift
against its source included; `advance` is the verb the
hooks run.

## Where the roadmap lives in the tooling split

- **Editing and rendering** the roadmap is the tooling's job:
  `gameright doc roadmap` (add / set / render / check) over
  `design/roadmap.yaml`, the single source of truth (issue #587).
- **The gate** is `tools/roadmap_check.py` (run by `tools/check_pr.py`):
  it locates the coupled tooling, names its version and the coupled
  tree's HEAD, and runs
  `gameright doc roadmap check`,
  which validates the source and judges it alone: since the publish
  form (issue #2937) the renders (the published ROADMAP.md and
  roadmap-badge.json) render at the Pages publish from the landed
  tree and stand unversioned — a missing render in a tree is the
  publish's input, not a change's defect. It replaced the retired
  `dd build-list --roadmap --check`
  gate in issue #588.
- **Reading inside `dd`** is `depthdriver/core/roadmap.py`: the MCP
  `roadmap` / `roadmap_item` tools and the studio's Verify plan list
  read `design/roadmap.yaml` directly with PyYAML. Nothing in the
  shipped package imports GameRight.

## The gate in CI (2026-12-10, issue #996)

The gate's local rule — no install whose version can be named, no
judgement, a plain-words pass — silently held in CI too, because the
jobs running `tools/check_pr.py` never installed the tooling:
"roadmap is current"
was green on every push and nightly without examining anything, and
the stored progress line froze at 65 of 114 while the board-derived
truth was 88. The workflows now install
`tools/requirements-gameright.txt` into `~/.venvs/gameright` before
the check steps (the guards job in each of `ci.yml` and
`nightly.yml`)
and set `ROADMAP_CHECK_REQUIRED=1` on those steps; with the flag
set, the wrapper returns failure when it cannot run — no install,
or an install whose version cannot be named. Local runs are
unchanged. The install reads the toolset file, so the deriving
check that arrived with issue #898 rides the same wiring.

## The changelog surface (2026-12-09, issue #592)

The changelog discipline runs from the 0.3.0 line: a root
`CHANGELOG.md` (the release record; its newest heading, 0.2.0, is
the derivation base — this repo has no `v*` tags for the fallback
to read) plus one entry file per change in `changelog/unreleased/`,
each declaring `bump:` and `ship:`. The working summary is
[`changelog/README.md`](../changelog/README.md). The version is
derived, never stamped between releases:

```
$ gameright doc changelog next --root .
base: 0.2.0 (from CHANGELOG.md)
pending entries: 6
next version: 0.3.0
ships: yes
RESULT INFO action=next base=0.2.0 base_from=changelog version=0.3.0 ships=yes
```

The six pending entries seed the surface from the 0.3.0 work that
had already landed when the discipline was adopted (the studio
rebuild, `dd setup`, the `bench_result` telemetry event, the smoke
review flow, the studio name prompt, and the adoption itself);
from here on, every change carries its own entry in its own PR.
Wiring `doc changelog check` into CI was the adoption's CI step
(issue #593): `.github/workflows/gameright.yml`, generated by
`gameright setup ci` under the 0.1.5 tooling, now runs one job
per adopted surface on every pull request — changelog, roadmap,
code-map, contracts, and file-cap (the last advisory until DD's
pin reaches a GameRight release carrying the dupe-scope fix —
GameRight #143/#173, DD issue #677; the workflow file itself
records why, and design/routes.yaml now declares the tree's
file_types so the check's size half reads over=0). The pin those jobs install is the generator's own 0.1.5;
the tree pin in `tools/requirements-gameright.txt` moves to
0.1.5 with issue #606.

## The pin abolished: latest-always (2026-12-11, issue #1222)

The pin is gone, on Vira's ruling (hub chat, 2026-12-11): "This
pin bullshit is stupid as fuck. I hate it. Get rid of it
everywhere. Everything stays updated everywhere automatically."
(The sentence before those names the game repo's main pull as the
trigger — this repo's generic-only rule does not let it print the
game's name.) GameRight's side landed the same day (GameRight
#392, PR #393); this is DepthDriver's half.

- **Every surface the pin lived on moved.** The toolset file names
  the six dists unpinned; the guards jobs in `ci.yml` and
  `nightly.yml` install it as before and now carry a report step
  naming all six resolved versions in the log and the job summary,
  failing the job if any cannot be named;
  `.github/workflows/gameright.yml`'s six installs are
  `pip install gameright` with the same report step after each,
  hand-kept in the shape GameRight's generator emits since its
  abolition (the file's header records the drift); the prescribed
  laptop venv is the same two commands, resolving the latest
  release at install time.
- **The gate's contract changed with it.** `tools/roadmap_check.py`
  no longer reads a pin or refuses a version for differing from it:
  it judges with any install whose version it can name, prints that
  version on every judging run, and treats an unnameable version
  like no install — in CI (`ROADMAP_CHECK_REQUIRED=1`) both fail.
- **The pin-move support line is closed.** Issues #502, #544 and
  #545 existed to support the next pin move; there will not be one,
  and they are closed as moot with this change.

The RESULT lines as they came back from a fresh venv installed from
the unpinned toolset file itself (the newest published release at
the time, 0.2.3 — the pin it replaces stood at 0.2.1):

```
$ ~/.venvs/gameright/bin/pip install -r tools/requirements-gameright.txt
$ (the workflows' report step)
gameright-core 0.2.3
gameright-look 0.2.3
gameright-prove 0.2.3
gameright-doc 0.2.3
gameright-media 0.2.3
gameright-img 0.2.3

$ python tools/roadmap_check.py   (GAMERIGHT_BIN = the fresh install, in a scratch venv)
roadmap_check: judging with GameRight 0.2.3 at /tmp/gr1222/bin/gameright (latest-always install — docs/GAMERIGHT.md).
RESULT INFO action=check milestones=12 items=114 done=65 pen=4 pen_done=3 problems=0
```

(The check reads INFO, not PASS: several roadmap items cite issues
the 2026-12-11 purge deleted, so those items' states
read from the source's stored status, named in the check's own
output as UNMEASURED against the board. That is the board's state,
not the install's: the gate ran, named its tooling, and reported no
problems.)

## The 0.2.1 bump: the roadmap derives from the board (2026-12-10, issue #898)

The pin moved to **0.2.1** — the first published release carrying
roadmap derivation (GameRight #260): a cited item's state is
computed at generation time from its issues' live states — done
when every cited issue is closed, in-progress when some are,
planned when none are — instead of trusting the source's stored
`status:`. The citation derivation reads is the `issue:` field
plus any "also cites #N" clauses in the item's prose
(GameRight #268), the convention this tree's source already
carries; no source-shape migration was needed.

- **The pin moved in both places it lives.** The six dists in
  `tools/requirements-gameright.txt` went to 0.2.1 (wheel URL +
  sha256 from PyPI's JSON API, as before), and the six installs
  plus the generated-by stamp in `.github/workflows/gameright.yml`
  went to `gameright==0.2.1`. The workflow was **not** regenerated
  with `--force`: it is owned, and carries deliberate drift since
  the 0.2.0 regeneration (the #894 surface gating — whose gate
  step needs `fetch-depth: 0` on every job to reach the PR base
  sha — and the #906 block scalars). A fresh 0.2.1 generation was
  produced in a scratch worktree and diffed against the owned
  file: the same six jobs and the same six check commands, and
  every remaining difference is the recorded deliberate drift.
  So `gameright setup ci --check` reports the file stale, by
  design — that has been true since #894, and the bump keeps it
  true for the same reasons.
- **The renders were regenerated with derivation live.**
  `gameright doc roadmap render` read the board and refreshed
  all three surfaces: the Progress line moves from the stored
  **65 of 114 done** to the derived **88 of 114 done (77%)**,
  and the render names the 28 items whose derived state differs
  from their stored status. The stored status remains in the
  source as the offline fallback; it is no longer the authority
  for a cited item. `design/roadmap.yaml` itself is untouched.
- **The local gate needed no change; the CI gate needed the
  board.** `tools/roadmap_check.py` reads the pinned version
  from the pin file's wheel names, so the bump flows through it:
  with the 0.2.1 install it judges and passes. The CI roadmap
  job is a different story — this PR's first CI run failed all
  three surfaces as stale, because the job could not read the
  board (no `gh` sign-in, and the workflow's token carried no
  issues permission), so the check fell back to comparing the
  renders against stored status — the pre-derivation world.
  The job now carries `issues: read` and hands its check step
  `GH_TOKEN`, so the gate derives in CI the same way it does
  locally. Both directions were proven before the fix landed:
  the derived render passes with the board readable, and the
  old stored-status render fails against the derived state.
- **The same wiring reached the guards job mid-flight.** While
  this PR was open, #996 landed on main: the guards job (and
  the nightly) now installs the pinned tooling and fails
  closed when the roadmap guard cannot run. On this PR's merge
  commit that wiring met the deriving pin — the check could
  not read the board from `ci.yml` either, fell back to stored
  status, and failed the derived render. So the guards job
  and the nightly's test job carry the same board read
  (`issues: read`, `GH_TOKEN` on the check steps). The plan
  had been to leave `ci.yml` to #996; #996 landing first made
  the two changes one gate, and the adoption completes it.
- **Two in-suite tests were re-based.** `test_config.py`'s
  roadmap reads recomputed the render from the stored statuses;
  under derivation that checks a claim the render no longer
  makes, and the suite cannot read the board hermetically.
  They now hold the render to its internal consistency (the
  headline against the milestone table it summarises, the pen
  split against the source's pen membership, milestone states
  against the derived rule applied to the table's own counts)
  and to the source's structure; board agreement belongs to
  the deriving gate above.
- **The count was derived twice.** An independent derivation —
  a separate parse of the source's citations (field + also-cites
  clauses) against a full `gh issue list --state all` dump
  (611 issues, 448 closed) — reproduces the tool's count
  exactly: 88 of 114 done, 4 in the holding pen (3 done), and
  the identical 28-item differ list.

The RESULT lines as they came back from the pinned 0.2.1 install
(a fresh venv installed from `tools/requirements-gameright.txt`
itself, every wheel hash-checked by pip):

```
$ gameright doc roadmap render
RESULT PASS action=render changed=3

$ gameright doc roadmap check --root .
RESULT PASS action=check milestones=12 items=114 done=88 pen=4 pen_done=3 problems=0

$ python tools/roadmap_check.py   (GAMERIGHT_BIN = the pinned install)
RESULT PASS action=check milestones=12 items=114 done=88 pen=4 pen_done=3 problems=0

$ gameright prove file-cap --root .
RESULT PASS checked=210 types=2 over=0 dupes=0 roots=depthdriver,tools

$ gameright doc code-map check --root .
RESULT PASS action=check rows=24 scripts=210 mapped=210 unmapped=0 missing=0 duplicate=0 roots=depthdriver,tools found=1

$ gameright prove contracts
RESULT PASS commands=41 problems=0

$ gameright prove load-graph --root .
RESULT PASS doors=16 jobs=0 docs=16 buckets=0 untruthful=0 problems=0 indexes=2 index_rows=23

$ gameright setup ci --check
RESULT FAIL workflow=.github/workflows/gameright.yml surfaces=changelog,roadmap,code-map,contracts,load-graph,file-cap jobs=6 version=0.2.1 changed=0 error=workflow-stale
(the owned file's deliberate drift, above — reported, not written over)
```

## The 0.2.0 bump: file-cap blocking again, and the load-graph job (2026-12-09, issue #689)

The pin moved to **0.2.0** — the first published release carrying
the per-type duplicate-basename scopes (GameRight #173), which the
file-cap job had been waiting on since issue #677:

- **File-cap is a blocking job again.** Under the pinned 0.2.0
  install the check reads `over=0 dupes=0` on this tree (under
  0.1.5 it read `over=0 dupes=12` — the 12 were the same basename
  in different packages, which the new per-type scopes no longer
  count against each other). `.github/workflows/gameright.yml`
  was regenerated with `gameright setup ci --force` under 0.2.0:
  the file-cap job lost its `continue-on-error` and the advisory
  comment block, returning to the generated blocking shape, and
  `gameright setup ci --check` reads clean — the one deliberate
  drift recorded in issue #677 is gone.
- **A load-graph job joined the workflow.** 0.2.0's generator
  detects a routing-graph surface in this tree that 0.1.5's did
  not wire, so the regenerated workflow carries a sixth job,
  `gameright prove load-graph`; the check passes on this tree.
- **The roadmap renders were refreshed.** 0.2.0's renderer counts
  done holding-pen items separately ("4 in the holding pen
  (3 done)"), so `gameright doc roadmap render` reworded that one
  line in ROADMAP.md and the README progress block; the progress
  content (65 of 114) is unchanged, and `design/roadmap.yaml` is
  untouched. Its header still names GameRight 0.1.5 — that records
  the version the v3 model was adopted under (issue #606), not
  the pin.
- **The gate needed no change.** `tools/roadmap_check.py` reads
  the pinned version from the pin file's wheel names, so the bump
  flows through it: with the 0.2.0 install it judges and passes.

The RESULT lines as they came back from the pinned 0.2.0 install
(a fresh venv installed from `tools/requirements-gameright.txt`
itself, every wheel hash-checked by pip):

```
$ gameright prove file-cap --root .
RESULT PASS checked=195 types=2 over=0 dupes=0 roots=depthdriver,tools

$ gameright setup ci --check
RESULT PASS workflow=.github/workflows/gameright.yml surfaces=changelog,roadmap,code-map,contracts,load-graph,file-cap jobs=6 version=0.2.0 changed=0

$ gameright doc roadmap check --root .
RESULT PASS action=check milestones=12 items=114 done=65 pen=4 pen_done=3 problems=0

$ gameright doc code-map check --root .
RESULT PASS action=check rows=24 scripts=195 mapped=195 unmapped=0 missing=0 duplicate=0 roots=depthdriver,tools found=1

$ gameright prove contracts
RESULT PASS commands=41 problems=0

$ gameright prove load-graph --root .
RESULT PASS doors=16 jobs=0 docs=16 buckets=0 untruthful=0 problems=0 indexes=2 index_rows=23
```

## The 0.1.5 bump: roadmap v3 and the issue tagging integration (2026-12-09, issue #606)

The pin moved to **0.1.5** and the roadmap went onto the v3
machinery the release carries:

- **Period and pace.** `design/roadmap.yaml` declares
  `mode: milestones` and carries the roadmap's period natively —
  `start: 2026-12-08`, `deadline: 2026-12-10` (the 48-hour deadline
  window; the deadline moment is 2026-12-10 14:50 CST). `list` /
  `show` and ROADMAP.md's Pace section read expected-vs-actual
  progress against it. As rendered by this change: *"As of
  2026-12-09: 52 of 65 pieces done; the schedule expects ~32 by
  now — ahead by ~20 piece(s). At the current rate the remaining
  work lands around 2026-12-10."*
- **The GitHub tie.** Every item names the issue it tracks in an
  `issue:` field, and the issues of each milestone carry the
  `milestone:<id>` label on GitHub (labels are a human act — the
  tooling never writes to GitHub; this change created
  `milestone:M11`–`milestone:M15` and applied them to exactly the
  65 issues the milestoned items claim). The holding pen's items
  carry `issue:` fields but no label — the pen has no group.
  `gameright doc roadmap issues` is the read-only drift read;
  `sync` is the one bridge back (tag on GitHub, sync, render).
- **Stretch.** The post-sprint items (#565, #566, #567) sit in the
  holding pen with `stretch: true` (Vira's 2026-12-09 ruling):
  beyond the plan, counted only once every non-stretch item is
  done.
- **New items.** The roadmap also caught up with the board: the
  Smoke review surfaces (#581–#584, #604, #622) are items under
  M13, and the adoption steps (#586–#593) are the new milestone
  M15. The in-`dd` reader (`depthdriver/core/roadmap.py`) is
  unchanged — it reads items and milestone ids only, and the sync
  machinery supersedes no piece of it.

The RESULT lines as they came back from the pinned 0.1.5 install:

```
$ gameright doc roadmap check --root .
RESULT PASS action=check milestones=5 items=65 done=52 pen=7 problems=0

$ gameright doc roadmap issues --root .
RESULT PASS action=issues repo=ViraXVespa/DepthDriver issues=72 drift=0

$ gameright doc roadmap sync --root .
RESULT PASS action=sync repo=ViraXVespa/DepthDriver issues=72 changed=0 pulled=0 imported=0 conflicts=0 dry_run=False
```

The gate (`tools/roadmap_check.py`) reads the pinned version from
the pin file's wheel names, so the bump flows through it: with the
0.1.5 install it judges and passes; with an older install it says
so in plain words and does not judge.

## First checks on this tree (2026-12-09, issue #586)

Run from the pinned install above, against this repo. Every GameRight
command ends in a `RESULT` line; these are the lines as they came back:

```
$ gameright prove deps
RESULT PASS checked=11 missing_required=0 missing_optional=1

$ gameright prove contracts
RESULT PASS commands=37 problems=0

$ gameright look context roadmap --root .
RESULT INFO target=roadmap matches=8 missing="design/routes.yaml,design/codemap.md or design/code-map.md,generated/catalog.md,CONVENTIONS.md"
```

Notes on the three:

- `prove deps` is the machine gate: it reads GameRight's own bundled
  manifest, so it takes no `--root` in 0.1.4. On this machine every
  required program is present (Python, git, ffmpeg/ffprobe, Godot 4,
  Tesseract). The one missing item is **optional** `godot-qa`, which
  lives in the Godot toolset this pin deliberately does not install;
  the two GDScript hygiene checkers degrade to a plain-words note
  without it. The manifest is one repo-wide list (Godot/Tesseract/
  ffmpeg are `required` even on the generic path) — that seam is
  GameRight's #96, recorded on #586.
- `prove contracts` checks GameRight's own command registry (every
  handler resolves, every command is in the CLI parser); it also takes
  no `--root` in 0.1.4. 37 commands — the generic surface this pin
  installs.
- `look context` is the tree-reading check: it read this repo's
  README and `design/` docs and assembled a packet, degrading to INFO
  in plain words for the surfaces this repo does not carry yet —
  `design/routes.yaml` and the code map are later #585 steps (#589,
  #590), not failures of this one.

## The real Python cap: floor declared, debt baselined (2026-12-12, issue #913)

Vira's ruling ("Set a real cap and enforce it.", 2026-12-11,
confirming her standing caps doctrine) replaced the 301,000-byte
python ratchet in `design/routes.yaml` with the prescribed
10,000-byte floor — the same floor the gdscript type already
carried. The tree stands over the floor, and the prove's own
ratchet is the honest way to land a floor on a tree that is over
it: `design/file-cap-baseline.json` records every over-cap file
at its size on the day the cap landed, and the verdict ratchets
against it.

```
$ gameright prove file-cap --root . --save-baseline design/file-cap-baseline.json
RESULT PASS checked=234 types=2 over=112 band=51 dupes=0 roots=depthdriver,tools baseline=design/file-cap-baseline.json baselined=112

$ gameright prove file-cap --root .
RESULT PASS checked=234 types=2 over=112 band=51 dupes=0 roots=depthdriver,tools baseline=design/file-cap-baseline.json baselined=112 unbaselined=0 stale=0
```

Enforcement, probed on the landing tree before the PR opened:
a baselined file grown by one line fails (`unbaselined=1`); a new
file over the floor fails (`unbaselined=1`); a baselined file
shrunk fails as `stale=1` until the baseline is re-saved at the
smaller size. The baseline therefore only ever moves down. The
cuts themselves proceed biggest-first as their own changes —
`depthdriver/studio/backend.py` (297,074 bytes) stands first —
each re-saving the baseline lower as it lands. The CI job needed
no change: it already runs the prove bare, and the baseline is
the prove's default path when the file stands. One wrinkle the
landing surfaced: the baseline's entry for the smoke package's
media module trips the release check's hashed game-word list on
the filename alone, so that entry stands on one line carrying a
`release-check: allow` note the prove's parser tolerates — a
re-save regenerates the file without it, and the note must be
re-added (the release check names the line when it is missing).

## The prove ruleset and the doc budgets (2026-12-12, issue #914)

Issue #914 completes the harness #913 began. Three things
landed. The cutter constitution — the Cutter desk's candidate
from the 2026-12-09 value audit — is adopted at
`protocol/cutter.md`, substance intact; its one superseded
proposal (a 100 KB first ship floor) is not carried, because
Vira's 2026-12-11 correction and #913's landed declaration
already replaced it, and the adopted text points at the
declared caps instead of restating numbers. The tree declares
its prove ruleset as data in `design/prove_rules.yaml` — the
umbrella's default selection, with docs-size extended by
tiers. And a prove job joins `.github/workflows/gameright.yml`
in the changelog job's shape (PR-only, full checkout,
latest-always install), running `gameright prove prove` over
each PR's range under that ruleset.

The tiers translate BOT.md's doc shape to this tree's doc
set: a **door** budget of 4,000 bytes for the entry docs
(`README.md`, `design/README.md`, `docs/INDEX.md`, the
`docs/` index doors), a **spec** budget of 12,000 for the
design record (`design/*.md` — the hard stop above both,
because a design doc is ingested whole), and the standing
8,000 **default** for every other doc. Declaring tiers makes
docs-size a budget with the same ratchet as the file cap:
`design/docs-baseline.json` records the standing over-budget
debt at today's sizes, and the verdict ratchets against it.

```
$ gameright prove docs-size --root . --save-baseline design/docs-baseline.json
baseline: wrote 26 standing over-budget doc(s) to design/docs-baseline.json
RESULT PASS files=77 over=26 limit=8000 tiers="['door', 'spec']" over_by_tier="{'spec': 8, 'door': 3, 'default': 15}" baseline=design/docs-baseline.json baselined=26

$ gameright prove prove --root . --range origin/main...HEAD
prove: 9 changed path(s) in the range origin/main...HEAD, 2 check(s) selected
check load-graph: PASS
check docs-size: PASS
RESULT PASS changed=9 checks=2 failed=0 ruleset=design/prove_rules.yaml failed_classes=[]
```

Enforcement, probed on the landing tree before the PR opened,
on a baselined doc (`docs/SIZES.md`, recorded at 8,388 bytes):
grown by one line, the umbrella fails docs-size —
`GREW 8451 docs/SIZES.md — the baseline records 8388 bytes;
growth on baselined debt is new debt`; shrunk below its
recorded size, it fails as stale — `STALE docs/SIZES.md — the
baseline records 8388 bytes, the file now stands at 8000
bytes` — until the baseline is re-saved at the smaller size;
restored, it passes. The baseline therefore only ever moves
down, exactly as the file cap's does.

The issue's third leg does not land, on the record: textsize
and warnscan are Godot-runtime surfaces in the tooling, and
this tree carries neither a text-size contract
(`tools/data/text-size.json`) nor a `project.godot` for
warnscan to gate — both commands answer INFO with nothing to
check, and `--save-baseline` writes nothing. Wiring them
would be a vacuous green. The measured evidence and the
decision they wait on (a studio text-size contract, and/or a
real Godot project for the .gd testbed) stand on issue #914;
this section's own growth past GAMERIGHT.md's recorded size
is recorded in the same change, in the re-saved baseline.

## The testbed Godot project and the warnscan baseline (2026-12-12, issue #1622)

Issue #914's third leg waited on a real Godot project for the
.gd testbed; issue #1622 is that project. The testbed now
carries a minimal `project.godot` of its own
(`depthdriver/godot/testbed/project.godot`): no main scene, no
autoloads — warnscan's import sweep is the scan. The file never
leaves this repo: the delivery step (`dd godot testbed`) does
not place it, because a placed copy is not inert — Godot's
import scan reads any `project.godot` inside a host project as
a nested project and ignores the folder holding it, testbed
classes and all (issue #1995). The editor's generated `.godot/`
import cache is gitignored at the root.

With a project standing, the scan returns a real verdict
instead of the INFO it answered before:

```
$ gameright prove warnscan --root depthdriver/godot/testbed
warnscan: import EXIT=0
findings: 0 distinct (0 lines) — none
RESULT PASS findings=0 new=0 fixed=0 godot=…/Godot_v4.7.2-stable_linux.x86_64

$ gameright prove warnscan --root depthdriver/godot/testbed --save-baseline design/warnscan-baseline.json
baseline saved: design/warnscan-baseline.json (0 findings)
RESULT PASS findings=0 new=0 fixed=0

$ gameright prove warnscan --root depthdriver/godot/testbed --baseline design/warnscan-baseline.json
baseline diff: 0 new finding(s), 0 fixed
RESULT PASS findings=0 new=0 fixed=0
```

The baseline stands at the conventional home,
`design/warnscan-baseline.json` — the path the harness's
status tooling reads — and records an empty findings list:
the sweep over the testbed's scripts and scenes produces no
warnings or errors today, so any finding a future change
produces is NEW against the baseline and fails the scan.

The empty result is a measurement, not a vacuous green, and
was probed before this section was written: a corrupt image
file planted in a scratch copy of the project (never in the
tree) makes the same command report four findings, two of
them hard, and fail:

```
findings: 4 distinct (4 lines) — engine-condition=1, error=2, warning=1
2 hard finding(s) fail the scan (no baseline given)
RESULT FAIL findings=4 new=0 fixed=0
```

What the sweep measures is what an editor import produces:
resource and import breakage, engine conditions, and the
warnings a load emits. It does not compile script bodies past
registration — a script's own warnings surface when a project
runs its scenes, and this project declares no scene to run.
That is the honest shape of the gate for a deliverable whose
scenes run inside host projects, and it is the same sweep the
harness's other Godot trees are judged by.

This section's own growth past GAMERIGHT.md's recorded size
is recorded in the same change, in the re-saved baseline.

## The public-surface sweep: adopted for the surfaces it reads, the local guards stand (2026-12-16, issue #2232)

The homebrew census paired two local tools to `gameright sweep`
for retirement: `tools/release_check.py`, the pre-push guard over
everything git would publish, and `tools/find_flagged.py`, the
writer's diagnostic that names the exact spans in a text that trip
the guard's game-word list. The adoption discipline is the
census's own: a local form retires only when the replacement is
adopted and proved in its place, verdict for verdict, on the
standing tree and on planted carriers. That proof was run before
this section was written, on a scratch copy of this tree (the
plants never stood in the tree), and it does not carry the
retirement. This section records what was proved, what is
adopted, and what stands.

What the sweep is: the mechanized form of the hand sweeps of
2026-12-14 (GameRight issue #676). Given a corpus of literal
patterns, each tagged by class, it enumerates the hits across a
repo's issue and PR bodies and issue comments through the GitHub
API, and — with `--history` — across committed files at the tip
and through history, by grepping a local clone. It classifies
each hit by shape, excises the one mechanical shape (a banned
block standing alone), and queues the rest for a hand's
judgement. It is a remediation tool: a completed run reports
PASS with hits standing in its queue and its history report. It
carries no fail-on-hit verdict, and it is a write on the surfaces
it edits, so it cannot stand in a gate or in CI in a guard's
place.

What the local tools judge is a different surface with different
semantics. The release check reads the would-publish file set
(tracked plus untracked-but-not-ignored) and fails on: secrets
(eight pattern classes), absolute machine paths, game words
(a list kept hashed — `tools/denylist.sha256` — plus an optional
local plain list, read as tokenized one-to-three-word groups
under two readings, lowered and camelCase-split), project names
(a second hashed list, enforced over the public-copy scope only
— `README.md`, `ROADMAP.md`, `docs/`, `design/` — with a
reasoned allowlist whose stale entries fail), saved-workflow
shape, file-size and picture placement caps, environment and
weights files, scratch directories, and the generated-surface
and dependency-list agreements. A line that must keep a hit
carries the `release-check: allow` marker and is listed with its
reason. `find_flagged` is the same game-word guard read from the
writer's side: pointed at files, a folder, `--text` or `--stdin`,
it prints the exact spans (file, line, columns) that trip the
list, so a writer whose line failed on a hashed word can see the
words — quoted from their own text, never from the list.

The planted-carrier proof, class by class (invented carriers
only; the counts are the experiment's):

- **Standing tree.** The release check reads OK over 1,981
  files (17 hashed game words, 5 project names standing);
  `find_flagged --all` names 22 spans, every one on an
  allow-marked line, and fails nothing.
- **Secrets and paths.** Two planted strings of one secret
  class, differing in every character: the guard fails both —
  it judges the class. A literal corpus names instances one by
  one, so the sweep's file read caught the one the corpus
  named and missed the other. The planted machine paths read
  the same way: both fail the guard, one of two is a corpus hit.
- **Game words.** The guard and `find_flagged` catch the exact
  form, the camelCase-joined form, and the punctuation-split
  form, and correctly pass a longer token that merely contains
  the word. The corpus's substring read missed the camelCase
  form (matching is literal and case-sensitive) and flagged
  the longer token — a miss and a false hit against the
  guard's token semantics, in the same carrier file.
- **Project names.** The guard failed the name planted in the
  public copy and passed the same name planted outside the
  scope, as the scope rules say. The corpus has no scope: it
  reported both alike.
- **The allow marker.** The planted keeper line — a banned
  phrase confessed with its reason — is listed by the guard
  and by `find_flagged` and fails neither. The corpus read
  reports it as a plain hit; the sweep has no marker semantics.
- **The non-text classes.** The planted environment file,
  weights file, oversized file, misplaced picture, scratch
  file, and saved-workflow carriers each fail the guard; a
  literal text corpus expresses none of them.

And one bar stands before any of the matching questions: the
game-word and project-name lists are hashed precisely so the
words themselves are never published in this repo. A pattern
corpus must carry its patterns literally, so a corpus naming
the real lists' entries cannot be committed here — and the
hashed lists cannot be turned back into one. The corpus for
the guard's own classes cannot be assembled from the repo at
all.

The verdict: verdict-equivalence fails for every class the two
tools enforce, so neither retires — `tools/release_check.py`
stands for all its classes (run by `tools/check_pr.py`'s
release leg, and in CI), and `tools/find_flagged.py` stands as
its diagnostic. The gap is recorded on issue #2232, class by
class, so the pairing is not re-proposed on the census's word
alone: a future retirement needs a replacement that judges
pattern classes over the would-publish set, reads hashed lists
as token groups under both readings, honours the scope and the
allow marker, and fails on a hit.

What is adopted: for the job the sweep actually does — taking
a banned literal class off this repo's GitHub surfaces (issue
and PR bodies, comments) and enumerating it in committed
history — `gameright sweep surface` is this repo's standing
tool, the mechanized successor to the hand method of
2026-12-14, its pattern corpus held outside the repo as the
hand sweeps held theirs. When such a class must come off
DepthDriver's public surfaces, the sweep runs; a hand pass is
no longer the method. The commit-message door keeps its own
guard (`tools/message_scan.py`, issue #2133): a different
surface, untouched by this adoption.
