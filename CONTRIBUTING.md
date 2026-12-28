# Contributing to DepthDriver

Thanks for helping. DepthDriver is an operations layer for AI media production, built to be driven by an
agent: at its centre a store of subjects — one record per subject, carrying its features, style lock and
references, so a character or object stays the same subject across every image and video made from it —
worked through an MCP server and the `dd` command line, reviewed and approved by a human in the Studio,
proved by Smoke's recorded verdicts, and exported into game projects. It builds toward producing an entire
game's media. Start with the concepts: [What is DepthDriver?](docs/what-is-depthdriver.md) — what it is and
why it is; then [How does DepthDriver work?](docs/how-it-works.md) — its systems at a glance. The standing
work stands in [the published roadmap](https://viraxvespa.github.io/DepthDriver/ROADMAP.md); there is plenty to do, and some of the most useful help needs no code.

**What you can add.** DepthDriver grows by combining contributed features into routes for what a project needs:
subject types, reusable step **bricks**, ComfyUI workflows, nodes (ComfyUI custom nodes and
non-generative pipeline steps), and art style packs. Types and workflows can be added today; for bricks,
nodes, style packs and routing, the design record in [design/](design/README.md) states where each stands,
and proposals are welcome now.

**Contributions that help most right now**

- **Hardware numbers.** Run models on your card and report the peaks. See [Add a hardware profile](#add-a-hardware-profile).
- **Workflows.** Save a ComfyUI workflow that follows [the contract](docs/WORKFLOWS.md). See [Add a workflow](#add-a-workflow).
- **Studio polish.** The Studio is a React + TypeScript app whose committed bundle is what the shell serves, checked at phone size by the e2e run.
- **Issues labeled [good first issue](https://github.com/ViraXVespa/DepthDriver/labels/good%20first%20issue).**

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Security problems go through [SECURITY.md](SECURITY.md),
not public issues.

## Claim before you start

So two people (or two agents) never build the same thing without knowing, **claim an issue before you work on it**,
and keep a **draft pull request** open so anyone can take over if you go quiet. Claiming is a comment on the issue;
GitHub Actions does the rest with the built-in token.

1. **Claim with one comment in the canonical form**: the comment opens with **`/claim`** and carries `Agent:`,
   `Address:` and `Date:` lines —

   ```
   /claim
   Agent: <who is claiming, and for whom>
   Address: <the work, named>
   Date: <YYYY-MM-DD>
   ```

   The `Address:` line is the key the claim derivation reads, so a claim without one does not register. You are
   assigned and the issue gets the `claimed` label. If someone already holds it, you get a friendly note naming
   them and roughly when it frees up. One claimant per issue; one person can hold up to **40** open claims.
2. **Open a draft PR right away**, from your branch or fork, with `Closes #N` beside a standalone `Refs #N`
   line in its description — both lines, in that form: the claim-check derives the PR's issue from the
   closing keyword, and the Refs line carries the reference in plain form — and **push your work in
   progress to it regularly**. That draft PR is the handoff point.
3. **Check in at least every 90 minutes.** Any of these counts as activity: a push to the PR, a comment from you on
   the issue or the PR, or a `/checkin` comment (on the issue or the PR).
4. **A claim frees itself when work goes quiet.** With no activity you get a warning at **90 minutes**, and the claim
   is released at **150 minutes** (about 2½ hours; unassigned, `claimed` label removed). The release comment links your draft PR, and the
   next person continues from it instead of starting over (`gh pr checkout N`, push to their own branch or fork, open
   a new draft PR that mentions yours, or ask a maintainer for access).
5. **Finished?** Run the checks, mark the PR **ready for review**, and tell whoever sent you. **Stopping?** Comment
   `/release` so someone else can take over right away (the holder or a maintainer can release).

Good to know:

- A sweep runs hourly, and GitHub's scheduler can run late, so a release happens **about** 150 minutes (about
  2½ hours) after the last activity, not to the minute. The timings live in [.github/claims.yml](.github/claims.yml) (`warn_minutes`,
  `release_minutes`, `max_active_claims`); the schedule is in `.github/workflows/claims.yml`.
- Closing the issue frees the claim whole at the close — unassigned, `claimed` label removed — whether or not
  the work went quiet.
- A push counts by its commit time, so pushing old commits does not keep a claim alive; a comment does.
- No issue for it yet? Open one, then claim it. Issues a maintainer assigned by hand are not claimable.
- A soft check on every PR warns (it never fails) when the PR is not linked (`Closes #N`) to an issue its author claimed.
- **From the command line**, or for an agent: `gh issue comment N --repo ViraXVespa/DepthDriver --body $'/claim\nAgent: <who is claiming, and for whom>\nAddress: <the work, named>\nDate: <YYYY-MM-DD>'`, then
  `gh issue view N --repo ViraXVespa/DepthDriver --json assignees,labels` to confirm you were assigned. The logic is
  `tools/claims.py`, tested without GitHub by `tests/unit/test_claims.py`.

The claim form above is the short version. The ruled contributor protocol — identity, claims, filing,
verification, merging, and the record all of it leaves — stands at
[design/contributor-protocol.md](design/contributor-protocol.md).

Working with an agent? [AGENTS.md](AGENTS.md) is the short version it should read first, and the README has a
message you can paste to it. A session driving the MCP surface (`dd mcp`) sets up from
[docs/grok-build.md](docs/grok-build.md) <!-- release-check: allow (the tool's own name; the page it names is DD #2650's subject) -->; its one-call freshness read is `server_info`, which states whether
the serve it faces is current.

## Dev setup

```
git clone https://github.com/ViraXVespa/DepthDriver
cd DepthDriver
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[e2e,studio]"                     # the dd command, Playwright for the phone tests, and the studio
python -m playwright install chromium              # or pass --chrome /path/to/chrome to the e2e run
```

Python 3.11 or newer. No GPU, ComfyUI or Blender is needed for development: practice mode fakes every job.

Not sure the machine in front of you is set up — or an agent brief sent you here?
The cold-start read is three commands, each reporting its own half as found or
missing, in plain words, with the fix for every miss — and each only reports;
none installs or repairs anything. Through the prescribed GameRight venv
(docs/GAMERIGHT.md): `gameright setup install-check` judges the GameRight
install against the coupled checkout, and `gameright prove deps` judges the
machine's external programs (git, Godot, the interpreter floor) from the
toolsets' own manifests — this repo's declarations stand in `deps.toml`.
`python tools/env_check.py` then reports the DepthDriver discipline facts the
deps gate cannot express: the venv and its Python, Playwright and its browser,
gh's sign-in, your worktree, the shared checkout's state. And before writing a
scratch script or a one-off helper for a job the house tooling might already
own, check the GameRight tool catalogue first — `generated/catalog.md` in the
coupled GameRight checkout (grep it; it is exhaustive), or
`gameright <group> about` for the owning group.

```
python dd.py studio --game tests/fixtures/minigame --simulate --host 127.0.0.1
```

opens the studio on the tiny fake game. Use your browser's phone view (412 px wide) for anything visual.

## Run the checks

CI is the verification gate: a pull request runs the affected tests plus
the always-run cross-cutting set, the guards below and the e2e suites when
the change needs them, and the full suite runs on pushes to main and
nightly. Push and let CI verify — and read the result through the PR
watcher, `gameright status pr-verify`: that is the standing route by which
a session learns a PR went red, not polling or waiting to be told.

For a pre-push read, this is the one local entry point — the same PR-path
checks CI runs on a pull request:

```
python tools/check_pr.py
```

It runs the unit tests your change touches (picked by `tools/affected_tests.py`)
plus the fast cross-cutting guards: release check,
generated lists, hardware profiles, `dd check` on the fake game and a fresh
`dd init`, and the wheel build + install smoke. On the PR path in CI the
guards are scoped to the surfaces your change touches (issue #894: each
guard's inputs are declared in `tools/affected_tests.py`'s GUARD_INPUTS, and
a guard whose inputs the change never touches is skipped — the release check
always runs, since its scope is the PR's own files). A local run and a push
to main run every guard. It also tells you whether the
e2e runs are needed for your change. The e2e suites are opt-in locally: pass
`--e2e` and check_pr runs them (when the change needs them) as its last
steps; without it, a change that needs them gets a plain-words notice that
they were not run — CI runs them on the pull request either way. `python
tools/check_pr.py --full` runs the whole unit suite instead (what CI runs on
a push to main). CI installs ffmpeg and Tesseract so their tests run; on your
machine those tests skip when the program is missing. In CI, check_pr runs
split for speed — the unit tests as four parallel shards (`--only units
--shard INDEX/4`) and the guards as their own job (`--only guards`) — but a
local run needs none of those flags and behaves exactly as described above.

The full list, for when you want one piece instead of the entry point:

```
python -m unittest discover -s tests/unit -t .             # unit tests
python tools/release_check.py                              # secrets, machine paths, game words, weights, sizes
python tools/roadmap_check.py                              # the roadmap (design/roadmap.yaml) and its renders are current
python dd.py build-list --game tests/fixtures/minigame --check
python dd.py profiles --check                              # every hardware profile is valid
python tests/e2e/e2e.py                                    # phone-size run of the studio (Pixel 7), fake game
python dd.py init /tmp/starter --name Starter --no-host && python tests/e2e/e2e.py --game /tmp/starter   # the starter types
```

Add `--chrome /path/to/chrome` to the e2e runs if Playwright's own Chromium is not installed.

If the release check fails on a hashed game word, it cannot name the phrase (the list stays
hashed, so the words are never published). `python tools/find_flagged.py <file>` names the exact
words in your own text that trip the list, with line and columns.

**What CI runs when.** A PR runs the affected unit tests, the always-run
cross-cutting set (`ALWAYS_RUN` in `tools/affected_tests.py`: the tests
whose verdict depends on the tree as a whole — the roadmap source and its
surfaces, the vocabularies, the golden archive, the demo snapshot, the selector's own
expectations — which the import-based selection cannot be trusted to pick),
plus the guards above, and the e2e runs only when the studio or the e2e run
itself changed. One PR shape runs more: a head that already contains the
base tip (the landing head, issue #2317) runs the whole suite and every
guard, the push form, on the exact tree that would land. The full unit suite (both Pythons) and both e2e runs happen
on every push to main and once a night at about 2am Central
(`.github/workflows/nightly.yml`); a nightly failure opens a tracking issue
labelled `ci-nightly`, so a broken main is visible the next morning. A green
PR plus a red nightly means the breakage came from a cross-cutting change
outside even the always-run set — the guards and the nightly exist for
exactly that case.

- **Generated files.** Some generated surfaces render at the publish and are never committed: the
  roadmap (from `design/roadmap.yaml`, by the GameRight tooling) and the other publish-rendered
  surfaces `python tools/resolve_generated.py --list` no longer names — their sources are what a
  change edits, and the publish renders them from the landed tree. The rest are generated and
  committed: `tests/fixtures/minigame/depthdriver/BUILD.md` among them. If a check says a committed
  one is stale, re-render it with its generator or run
  `python dd.py build-list --game tests/fixtures/minigame`, and commit the result. Never edit them by hand.
  `python tools/resolve_generated.py --list` prints every generated path and its generator.
- **Merge conflicts in generated files** resolve by regeneration, never by hand-merging generated text: a
  generated file's correct merged content is whatever its generator produces from the merged sources. When a
  merge stops on one, resolve any *source* conflicts by hand, then run `python tools/resolve_generated.py` —
  it regenerates every conflicted generated file from the tree's current sources and stages the results, and
  refuses (loudly, changing nothing) any whose sources are themselves conflicted or that one side deleted.
  To keep git from text-merging these files in the first place, run `python tools/setup_merge_drivers.py`
  once per clone: it wires the `generated` merge driver named in `.gitattributes`, which refuses mid-merge
  and points at the resolver (a driver runs before the merged sources are in the tree, so regenerating there
  would bake in one side's sources).
- **The e2e run** fails on page errors, console errors, technical words on screen (`.png`, `null`, `{`...),
  sideways scrolling and tap targets under 36 px. Screens are for people, not for debugging.
- **The release check** refuses model weights, `.env` files, absolute machine paths, anything over 1 MB, and
  pictures anywhere but `docs/media/` (each under 400 KB). DepthDriver is generic: no game's names, lists or
  prompts belong here.

## Test principles

The suite exists to prove the system works, not to keep a record of
everything ever checked. These 23 principles govern what gets tested,
what a guard has to earn, and how verdicts are read. They were adopted
by the Author's ruling on issue #1846 (2026-12-14): "Adopt the 23
principles as written." The short form lives in
[tests/README.md](tests/README.md); this is the full text.

### What a test proves

1. A test proves behaviour a user or agent depends on: a command's result, a file written, an API response field a client reads, a refusal that protects data, a state change.
   *Answers: the suite's drift into checking everything ever done — 4,087 unit test functions at filing — instead of the system working. (Proposed rule 1.)*
2. A test proves contracts other code consumes: export formats, schemas, CLI and MCP arguments, file layouts on disk.
   *Answers: breakage discovered by consumers instead of by the suite. (Proposed rule 2.)*
3. A bug that shipped returns as a test of the behaviour that broke, never as a test of the shape of the fix.
   *Answers: regression tests that pin the patch and forbid the next, better fix. (Proposed rule 3.)*
4. Each behaviour is tested once, at the layer closest to the user.
   *Answers: the same behaviour asserted at several layers, so one design change breaks it in several places. (Proposed rule 8.)*
5. Every claim is judged at the cheapest layer that can judge it exactly: a deterministic check wherever the fixture gives a known answer; the VL review only for the content claims no deterministic check can carry.
   *Answers: the division of proof (#1069) applied in reverse — geometric claims about suite-drawn fixtures left to sanity checks and an unreproducible reviewer. (#1767.)*
6. A test must be able to fail. A check that returns "pass" on a known-wrong input proves nothing, and a judge that cannot discriminate is a rubber stamp with a verdict's authority.
   *Answers: sam3-segment's judge passing both the whole-figure mask (15.2% coverage) and its inverse (84.8%) against a purpose that names the head box exactly. (#1767.)*

### What a test may assume — and must not reach for

7. Exact wording, copy, headings and tooltips are not tested unless the text itself is the contract (a machine-parsed format). Assert that the message appears and carries the key fact — the id, the count, the path.
   *Answers: copy edits breaking suites that never cared about the behaviour. (Proposed rule 4.)*
8. CSS, layout, DOM structure, class names, element order and pixel positions are not tested. The e2e README already states the form: assert behaviour — what can be done and seen on the surface — not the surface's shape.
   *Answers: ~75 of 116 e2e steps and ~4,500 lines covering one page's shape at filing. (Proposed rule 5.)*
9. Private functions, internal call order, and mock call counts on internals are not tested; they are how the behaviour is produced, not the behaviour.
   *Answers: refactors with no behaviour change breaking suites wholesale. (Proposed rule 6.)*
10. Doc phrasing, "this string must appear in this file" rules, and pinned file, line, test or item counts are not tested.
    *Answers: counts that must be hand-stepped on every ordinary change and teach the suite to lie about what it protects. (Proposed rule 7.)*

### When a guard tool is justified

11. A guard is justified only when the drift it catches has actually reached users, and only when the second copy cannot simply be generated. Prefer generating the copy, or deleting it, over hand-keeping it plus a checker.
    *Answers: guards written against hypothetical drift, maintained forever against a harm that never occurred. (Proposed rule 9.)*
12. A guard that needs a hand edit — a registry entry, an allowlist line, a ledger record, a count — for an ordinary change pays that cost on every change; it justifies the cost in its own text or it is removed. The standing exemplar of a justified one is the pawl: its ledger record is not ceremony, it is the authority for the move itself.
    *Answers: 33 of 58 baseline-touching landings raising an entry while the design text said the baseline only moves down — the drift reached users of the record before a guard priced it. (#1730; proposed rule 10.)*

### Verdict integrity

13. A verdict names its cause class. A setup failure — a missing model, a missing node pack, a dead server — is never recorded as `fail`; blocked and set-aside are verdicts of their own, and a failure the environment caused does not mark the artefact failed.
    *Answers: a half-set-up machine filling the ledger with false failures indistinguishable from regressions, and the coverage page blaming the model files. (#1753.)*
14. A verdict is only as good as its fingerprint. Everything a result depends on — the code the case runs through, the judge's code, the config, and the environment's versions — is inside the fingerprint; anything outside it leaves old passes reading fresh after the ground moved.
    *Answers: editing drivers/run.py, comfy/workflows.py or comfy/client.py staling 0 of 122 cases, with no ComfyUI or node-pack version on the ledger entry. (#1754; the judge's code entered the fingerprint under #717.)*
15. Every outcome traces to a record, a set-aside, or an alarm. A verdict class that records without consequence, an exception that escapes the runner, or a case retried forever at the head of the queue is a defect in the suite, not weather.
    *Answers: 309 identical blocked attempts on one case over two days while the queue behind it starved. (#1979, with #1981 and #1982.)*
16. A VL verdict is evidence of a stated declaration, not ground truth. It carries its substrate — model, prompt assembly, fingerprint — on its face, and it can be refuted on its face; the ledger of its misses is kept so its reliability is measured, not assumed.
    *Answers: the VL-miss ledger (#1008) — 58 entries at this drafting — and the unreliable-judge flags the geometric cases were leaning on. (#876, #879, #1693, via #1767.)*

### Failures, flakes, and upkeep

17. Genuine test failures are signal, not discipline. The preventable set — changelog, baselines, derivation, claim — is discipline and is gated locally before a PR opens; a test-red PR is a normal working state, and no procedure treats a red test as a conduct failure.
    *Answers: the open → red → fix → green loop on preventable checks (eight PRs in one wave) that the landing gate was built to close — and the equal and opposite error of gating on tests. (#1994, PR #2007; the gate's scope limit as written in tools/pre_pr_gate.py.)*
18. A re-run pass is evidence about the flake, not about the code. A flake is named where it flaked, with its scope relative to the diff, and is never silently re-run into a green claim; a suite that flakes teaches its readers to disbelieve its real failures.
    *Answers: e2e-minigame failing once on a step outside PR #2001's diff and passing on the same tree's re-run — recorded as a flake, not as the PR's green. (PR #2001.)*
19. If a design change breaks a test without breaking behaviour, the test was wrong. Loosen or delete it in the same PR; no separate issue is needed.
    *Answers: design improvements locked behind tests that were checking the old design's shape. (Proposed rule 11.)*
20. Every test file and guard opens with one line naming the user-visible break it prevents. If nobody can name one, it goes.
    *Answers: tests whose protective purpose no living reader can state. (Proposed rule 12.)*
21. Fewer, wider scenario tests beat many single-detail ones. Suite growth is not a goal, and a PR that only removes tests is a good PR.
    *Answers: the suite as a living, growing pool of every test ever done — the Author's words at this issue's head. (Proposed rule 13.)*

### Where the principles bind

22. CI is the judge of record. A local run is the same checks consumed early — the landing gate runs CI's own entry points, exactly as CI invokes them — never a competing verdict; a local green does not certify what CI has not run, and a local red on a preventable check is fixed before the PR exists, not after.
    *Answers: local and CI verdicts diverging until "green" meant whichever machine was asked last. (CI-first verification; #1994.)*
23. Coverage must reach the floor the project promises. A check that only runs on the newest interpreter leaves the floor surface unproved, so the floor leg runs at PR time and the nightly runs as the wider net behind it; a failure that only the floor produces is a suite gap, not an environment quirk.
    *Answers: Path.read_text(newline=) in a tool passing every PR gate and surfacing a day later in the nightly's 3.11 matrix, after presenting as a local quirk on every machine that hit it. (#1684; the floor leg, #1687.)*

## The workflow-first rule

Anything that makes **pixels, meshes, audio or video** is a saved ComfyUI workflow in UI format, stored under
`workflows/` and listed in `workflows/catalog.yaml`. Python only fills the nodes titled `DD:*`, queues the
workflow, and post-processes the result.

- No graphs built in Python, no per-type copies of a workflow, no generation outside ComfyUI.
- Allowed outside ComfyUI, because none of it generates: Blender (rigging, rendering), downscale, palette,
  packing, restack paste, Godot TileSet writing, and OpenCV checks.
  The built-in [image tools](docs/TOOLS.md) (`dd img`, `depthdriver/imaging/`) cover crop, stacking, comparing,
  keying and palette work; reuse them before writing a new helper.

If your change generates something and it is not a workflow, it will be asked to become one.

## Add an image tool

The non-generative image steps live in `depthdriver/imaging/`, one focused module per kind of job, and are exposed as
`dd img <tool>` in `depthdriver/imaging/cli.py`. A new tool:

1. Goes in the module that fits (or a new small one), takes and returns Pillow images or plain data, and takes sizes,
   colours and palettes as **parameters**. No pixel-art-only defaults and no game's names or colours.
2. Gets a `dd img` entry: a `t_<name>` function returning a dict, a `_setup_<name>` for its options, and a line in the
   registry. Use plain words in help text. A failed check sets `fail` (exit 1). Needing OpenCV means calling
   `need_cv("name")` so the message is the install command, not a traceback.
3. Gets a unit test on a tiny picture drawn in the test (no picture files), and a row in [docs/TOOLS.md](docs/TOOLS.md).

Check it with `python -m unittest tests.unit.test_imaging`; run it once more with OpenCV hidden (the CLI test does this) so
nothing outside the optional extra starts to need it.

The other tool families work the same way and share `depthdriver/cli/runner.py` (`run_tool`: text or `--json` output and
the exit codes 0 done, 1 check failed, 2 bad input, 3 an optional program is missing):

- **`dd clip`** (`depthdriver/clip/`): ffmpeg is an optional external program, never a Python dependency. Run it only
  through `clip.run` / `clip.probe` so a missing program raises `NeedsFFmpeg` with the install message. Captions and labels
  are Pillow pictures that ffmpeg overlays, so no font or `drawtext` build is needed. Tests make their clips with ffmpeg's
  own `lavfi` sources and skip when ffmpeg is absent; keep one test that hides ffmpeg and checks the message and exit 3.
- **Tesseract** (`dd img ocr`): same rule, `NeedsTesseract`, found through `DD_TESSERACT` or PATH.
- **`dd mesh`** (`depthdriver/mesh/`): numpy only. Tests write their `.glb` with `glb.write_glb`.
- **Review filters** (`imaging/filters.py`): Pillow and numpy only, so a view is byte-identical on every machine. A new
  filter is a function of a picture plus a row in `PARAMS` (setting name, kind, default, help, choices).

## Add an op

An **op** is an image (or mesh) tool as a named pipeline step, in `depthdriver/ops/builtin.py`: an id, a one-line
description in plain words, typed settings (`Param`), what it takes (`picture`, `pictures`, `file`, `none`) and makes
(`picture`, `pictures`, `data`), and a `run(ctx, item, **settings)` that returns a picture, a list of pictures, a dict of
facts (the pictures pass on), `(picture, facts)` or an `OpResult`. A `fail` key in the facts marks a failed check. `ctx` is
the narrow view of the game an op may see (`root`, `wip`, `canvas_px`, `source_px`, `palette`); do not reach into the game
from an op. Ops that need an optional program list it in `needs`. An op id is final (recipes name it), so choose it once.

1. Write the tool first (a function in `imaging/` or `mesh/`), then register the op with `@op(...)` in `builtin.py`.
2. List the op on the action that uses it with `ops: [...]` in `depthdriver/catalog/actions.yaml`. An op has no mark of its
   own: it is marked Working or Broken through its actions. A unit test checks that every listed id exists.
3. A test in `tests/unit/test_ops.py` (the registry test already runs every op that needs nothing but a picture) and a line
   in [docs/TOOLS.md](docs/TOOLS.md).

**Third-party ops** are a module with `OPS = [Op(...), ...]`, loaded only when the **host file** turns them on: `[ops]
folder = true` loads the current game's `<content>/ops/*.py`, and `[ops] allow` lists `"pkg:op"` entries from an installed
package (entry point group `depthdriver.ops`); a package no entry names is not imported. Both switches live in the host file, never in a game repo, so a cloned repo cannot
enable its own code. A leftover `[ops] folder` in `depthdriver.toml` is ignored and noted by `dd check` and `dd doctor`.
They run in process with your permissions, so they are off by default and the docs say so; an id that a built-in uses is
refused, and a module that fails to load is reported and skipped. Do not add a loading path that runs code without one of
these switches.

A **filter preset** (a named chain such as `edges`) goes in `depthdriver/catalog/filters.yaml`; the test that runs every
shipped preset on a picture will catch a bad setting. Clip tools (`dd clip`) stay CLI-only and are not registered as ops.

## Add a workflow

1. **Build and save it in ComfyUI** with *Workflow > Save* (UI format, a `nodes` list), not *Export (API)*.
2. **Title the inputs.** Every node DepthDriver fills gets a title starting with `DD:`: `DD:prompt`,
   `DD:negative`, `DD:image`, `DD:image2`..., `DD:mask`, `DD:mesh`, `DD:seed`, `DD:steps`, `DD:strength`,
   `DD:width`, `DD:height`, and the output `DD:save`. The full table is in [docs/WORKFLOWS.md](docs/WORKFLOWS.md).
3. **Save it empty.** No prompt text, load nodes on the placeholder `dd-input.png` or `dd-input.glb`, no machine
   paths. Default prompts live in each game's recipes.
4. **Add or update its catalog entry** in `workflows/catalog.yaml`: `id`, `kind`, `label` (plain words, shown on a
   phone), `family` (the one-at-a-time GPU lock), `file`, `models` (`plain` name and the `files` `dd doctor` looks
   for), `nodes` (custom node packs it needs), and `vram_mib` if you measured the peak.
5. **Check the model license** and add it to the license table in docs/MODELS.md if it is new. Say plainly if it is
   non-commercial or region-limited.
6. **Run it once for real**, then mark it Working or Broken with a note in your game's studio. In a PR, say what
   card you ran it on and the peak you saw.
7. Run the checks above. `docs/ROADMAP.md` will change (one fewer missing workflow); commit it.

Open a [New workflow or model](https://github.com/ViraXVespa/DepthDriver/issues/new?template=workflow.yml) issue
first if you are unsure where it fits.

## Add a hardware profile

Profiles live in `profiles/<id>.toml` (schema [schemas/profile.schema.json](schemas/profile.schema.json); fields
and the fit rule in [docs/VRAM.md](docs/VRAM.md#hardware-profiles)). **16 GB is the official baseline**: the one
setup DepthDriver is built and tested on. 8, 12 and 24 GB are **community setup recommendations**, untested and
waiting for people with those cards. `macos-6gb` is a community profile measured on a macOS cloud machine
([docs/macos-setup.md](docs/macos-setup.md)); its peaks go in the catalog's `mps_mib`.

**Measure a peak** (the most useful thing you can send):

```
nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 500 > peaks.txt
# in another terminal or window: run the workflow once in ComfyUI, then stop nvidia-smi
sort -n peaks.txt | tail -1                         # the peak in MiB
```

Note the card, driver, ComfyUI flags (`--lowvram`...), resolution, and whether the text encoder was on the CPU.
Send it in a [Hardware profile](https://github.com/ViraXVespa/DepthDriver/issues/new?template=hardware-profile.yml)
issue (or a [Benchmark result](https://github.com/ViraXVespa/DepthDriver/issues/new?template=benchmark.yml) issue
when you compared setups), or as a PR that updates `vram_mib` in `workflows/catalog.yaml` and the table in `docs/VRAM.md`.

**Improve a community profile.** Run its `[models]` picks on that size of card and send the peaks. Measured
numbers go into the `[why]` lines (and `vram_mib` in the catalog when they hold on any card); every pick keeps a
`[why]` line that says what it rests on. Community profiles keep `status = "community"`; only the 16 GB baseline
is `reference`.

**Add a new size.** Copy the closest profile, set `id` (the file name), `label`, `vram_gb`, `ram_gb`,
`status = "community"`, and the `[models]` and `[why]` for each kind it can run. Leave a kind out (with a `why`)
when nothing in the catalog fits. Then:

```
python dd.py profiles --check
DD_GPU_PROFILE=<id> python dd.py profiles     # what it picks and how each pick fits
DD_GPU_PROFILE=<id> python dd.py doctor --game tests/fixtures/minigame
```

Never write a number you did not measure as measured. Estimates go in `vram_est_mib` and are shown as estimates.

## Add a subject type

Most types belong in **your game's repo** (`depthdriver/types/<id>.yaml` plus recipes); DepthDriver never needs
to know about them. The **starter types** that `dd init` copies live in `depthdriver/templates/project/`. Add or
change a starter type only when it is useful to any game:

1. Write `depthdriver/templates/project/depthdriver/types/<id>.yaml` (schema `dd.type/1`, see
   [docs/CONFIG.md](docs/CONFIG.md#type-file-ddtype1)): steps, fields (shared presets with `use:`), actions from
   `depthdriver/catalog/actions.yaml`, and `needs` (what Approve this step waits for).
2. Add a default prompt per pictures step in `depthdriver/templates/project/depthdriver/recipes/<id>/<step>.yaml`.
3. Add the id to `[types] order` and, if it needs one, a `[style.types.<id>]` block in
   `depthdriver/templates/project/depthdriver.toml`.
4. Check it: `dd init` a temp folder, `dd check --game` it, and run `python tests/e2e/e2e.py --game` on it. The
   e2e run walks every type from Start to Send to the game.

Bricks (reusable building blocks of steps) that a type can include (for example a layered paper-doll or an 8-direction animation set)
are being designed; propose one with a [Brick or node](https://github.com/ViraXVespa/DepthDriver/issues/new?template=brick-node.yml) issue.

## Add an art style pack (planned)

DepthDriver assumes no art style. Pixel art is one example: it is the baseline of the game DepthDriver grew
out of. A style pack will be a contributable preset that a game's style lock builds on:

- prompt and avoid-list text, and optional reference pictures you have the right to share,
- the finish pass: for example pixel-art downscale and palette snap, an outline pass, or none,
- export sizes (`canvas_px`, `source_px`) and how previews are drawn (crisp pixels or smooth),
- suggested workflows and models per kind, and which hardware profiles they suit.

The file format is not settled yet. Until it is, propose a pack with a
[Style pack](https://github.com/ViraXVespa/DepthDriver/issues/new?template=style-pack.yml) issue: describe the
look, the settings you use today, and example results you are allowed to share. Generic code never assumes a
style; if you find a place that does, open a bug.

## Marks and the Build list

Every workflow and every action on a step is **Working**, **Broken** or **Untested** in the game's
`depthdriver/status.json`, with notes; the studio rewrites the game's `depthdriver/BUILD.md` on every change.

- Work from the top of a game's `BUILD.md`: Broken first, then Untested, then what is missing.
- An item is done by the build-list rule in [docs/BUILD-SESSIONS.md](docs/BUILD-SESSIONS.md).
- DepthDriver's own roadmap (the published roadmap, rendered at the publish from its source,
  `design/roadmap.yaml`) lists the work still to come. Good first issues come from that list.
- Practice mode keeps its own marks in `depthdriver/wip/_sim/`; they never reach the real list.

## Studio code

`depthdriver/studio/app/` is the studio: a React + TypeScript app whose committed bundle (`app/dist/`) is what the shell serves. The old hand-rolled `web/` tree was retired at the cutover (issue #2477); the app is the only frontend.

- Phone first: 412 px wide, tap targets of at least 36 px, no sideways scrolling.
- Plain words on screen. File names, ids and JSON stay in the hidden *Details* panels.
- Every screen works in practice mode. Add a step to `tests/e2e/e2e.py` for anything new you can tap.
- README screenshots come from `python tools/readme_shots.py` (a made-up game in practice mode).

## Pull requests

- One batch per PR, with clean commits: a PR covers a door/job batch or a slice — an area's standing cards
  taken together — and the commits carry the issues. Fill in the PR checklist.
- Claim the issue first ([Claim before you start](#claim-before-you-start)) and put `Closes #N` beside a standalone `Refs #N` line in the description of a draft PR you open straight away.
- Say what you ran (`dd` checks, e2e, a real ComfyUI run and on which card).
- Generic only: nothing from a specific game, no outputs, no weights, no host files.
- By contributing you agree your work is released under the [Apache-2.0 license](LICENSE).

## Superseded docs say so

Decisions land over time, and the doc they replace is not rewritten — it is signposted, so nobody
(human or agent) acts on stale authority by accident.

- Whoever lands the replacing change adds the signpost in the same PR.
- A superseded doc (or section) carries a note at its top: **Superseded (YYYY-MM-DD):** what
  replaced it, and where the current truth lives. The old text stays as written below the note.
  A question that was open and is now settled gets the same treatment, worded **Decided**.
- In [docs/decisions.md](docs/decisions.md) the old entry keeps its text and gains
  "(Superseded YYYY-MM-DD: …; see …)" at its end — the form that file already uses.
- A superseded issue or PR gets a comment naming its replacement, and is closed if nothing
  else keeps it open.
