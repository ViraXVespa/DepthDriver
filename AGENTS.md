# For agents and bots working on DepthDriver

Welcome! The short version, for any agent (and the humans who steer them). Details are in
[CONTRIBUTING.md](CONTRIBUTING.md); the plan's source of truth is
[design/roadmap.yaml](design/roadmap.yaml) (rendered at
https://viraxvespa.github.io/DepthDriver/ROADMAP.md; edit the source
through the GameRight tooling, docs/GAMERIGHT.md). The
operational lessons the project has already paid for — model traps, honest measuring, how
verification and merging work here — are in [docs/field-notes/](docs/field-notes/README.md);
read the note that matches your work before repeating an expensive mistake. Driving the MCP
surface (`dd mcp`)? Set up from [docs/grok-build.md](docs/grok-build.md) <!-- release-check: allow (the tool's own name; the page it names is DD #2650's subject) -->; its one-call freshness
read, `server_info`, states whether the serve you face is current — a stale serve is refused or
refreshed, and says which. On a macOS cloud machine, `bash tools/setup_macos.sh` sets up DepthDriver
and its models in one step ([docs/macos-setup.md](docs/macos-setup.md)).

**Where design and protocol live.** Settled design decisions for DepthDriver itself live in
[design/](design/README.md); how agents operate — the laptop queue, the smoke watcher, CI
diagnosis, worker discipline, the studio cutover — lives in [protocol/](protocol/README.md).
Design docs describe the tool; protocol docs describe how agents work; never mix the two in
one file. Operator and how-to docs stay in `docs/`. The contributor protocol itself — how any
agent, house or external, claims, files, verifies and merges work in this repo — stands ruled
at [design/contributor-protocol.md](design/contributor-protocol.md).

1. **Claim before you start.** Pick an open issue nobody holds (look for `good first issue`, or a roadmap item),
   then claim it with one comment in the canonical form — the comment opens with `/claim` and carries `Agent:`,
   `Address:` and `Date:` lines (the `Address:` line is the key the claim derivation reads, so a claim without
   one does not register):
   `gh issue comment N --repo ViraXVespa/DepthDriver --body $'/claim\nAgent: <who is claiming, and for whom>\nAddress: <the work, named>\nDate: <YYYY-MM-DD>'`.
   Confirm with
   `gh issue view N --repo ViraXVespa/DepthDriver --json assignees,labels` that you are assigned and the `claimed`
   label stands. If someone holds
   it, pick another. If the issue already has an earlier open PR from a released claim, continue from it
   (`gh pr checkout N`, push to your own branch or fork) instead of starting over. The claims bot caps how
   many one person may hold at once (`max_active_claims` in `.github/claims.yml`).
2. **Open a draft PR immediately** from your branch or fork, with `Closes #N` beside a standalone `Refs #N`
   line in its description — both lines, in that form: the claim-check derives the PR's issue from the
   closing keyword, and the Refs line carries the reference in plain form — and push work in progress to it
   regularly. **Check in at least every 90 minutes** (a push, a comment, or a `/checkin` comment). With no activity
   you get a warning at 90 minutes and the claim is released at 150 minutes (about 2½ hours; the sweep runs hourly
   and can run late, so a release happens about then, not to the minute); the next agent then continues from your
   draft PR. One batch per PR: a PR covers a door/job batch or a slice — an area's standing cards taken
   together — and commits carry the issues.
3. **Follow the repo rules.**
   - **Workflow-first:** anything that makes pixels, meshes, audio or video is a saved ComfyUI workflow (UI format,
     `DD:*` titles, saved empty); Python only fills inputs and does non-generative work. Reuse the image tools
     (`dd img`, [docs/TOOLS.md](docs/TOOLS.md)) before writing a helper.
   - **Check the GameRight tool catalogue before a scratch:** before writing a scratch script or a one-off read
     for a job GameRight might own, grep `generated/catalog.md` in the coupled GameRight checkout (exhaustive;
     never read it whole), or run `gameright <group> about` for the owning group.
   - **Generic only:** no game's names, art, prompts or lists in this repo. No weights, outputs or machine paths.
   - **No real model runs are needed** for tests: practice mode (`--simulate`) fakes every job.
   - Never commit secrets; never force-push; never edit generated files by hand (`dd build-list` regenerates them).
   - **New machine, or a brief sent you here cold?** Run the cold-start read first — three commands, each
     naming its own half before it can bite sideways: `gameright setup install-check` (the GameRight
     install itself, judged against the coupled checkout) and `gameright prove deps` (the machine's
     external programs — git, Godot, the interpreter floor — judged from the toolsets' own manifests;
     this repo's declarations stand in `deps.toml`), both through the prescribed GameRight venv
     (docs/GAMERIGHT.md), then `python tools/env_check.py` (the DepthDriver discipline facts the deps
     gate cannot express: the repo venv, Playwright in it, gh's sign-in, your own worktree, the shared
     checkout's state).
4. **Verify on CI.** Push and let CI verify: a PR runs the affected tests plus the always-run cross-cutting set (`ALWAYS_RUN` in tools/affected_tests.py — the tests whose verdict depends on the whole tree), plus the guards for the surfaces the change touches (`GUARD_INPUTS` in the same file, issue #894 — the release check always runs; local runs run every guard), and e2e only when the studio or the e2e run changed. Every PR head runs the whole suite and every guard (issue #2843): CI does not fire on pushes to main, and the nightly (~2am Central) runs only its smoke-cpu leg and its report. A head that already contains the base tip (the landing head, issue #2317) is the tree that lands, judged whole like every head. Read the PR's CI state through the watcher — `gameright status pr-verify` — not by polling or waiting to be told; a red PR standing unread is the failure, not the opening. A local run is an optional pre-push read, never a required gate:
   ```
   python tools/check_pr.py  # optional local read: affected + always-run unit tests + the guards
   python tools/check_pr.py --e2e  # opt-in: also run the e2e suites locally, when the change needs them
   ```
   `python tools/check_pr.py --full` runs the whole unit suite locally (CI's form on every PR head). Local e2e is opt-in: without `--e2e`, check_pr does not run it and prints a plain-words notice when the change needs it — CI runs it on the PR either way. If you do run it locally for a studio change, use your browser's phone view (412 px wide) and add screenshots to the PR.
   In CI the same script runs split: the unit phase as a 4-way matrix (`--only units --shard INDEX/4`; the shards partition the selected modules, the always-run set whole in shard 0) and the guards + wheel smoke as a parallel job (`--only guards`). A local run without those flags is the whole thing, unchanged — the flags exist for CI's parallelism, not as a local gate.
   The one required local run is the **pre-PR landing gate**: `python tools/pre_pr_gate.py` must pass on the branch before it becomes a PR (issue #1994; protocol/worker-discipline.md). It runs the preventable discipline set — changelog, prove, the scoped guards, demo freshness, claim standing — and never the unit suite: test reds are signal, not discipline. No size check stands in the set: the weekly sweep is the size system's only running form (issue #3167).
5. **Mark the PR ready for review**, with a short summary, the verification output, and screenshots for UI changes.
   When the change lands, post the landing record (this PR, its merge, the verification) on the issue, and close
   the issue from there — the issue closes on its evidence, not on this PR.
6. **Report to your human:** the PR link, what changed, and what is left. If you are stopping early, push what you have and `/release` the issue so the next agent can continue from your PR.

Words in the docs: **bricks** are reusable building blocks of steps.
