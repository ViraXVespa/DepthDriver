# For agents and bots working on DepthDriver

Welcome! The short version, for any agent (and the humans who steer them). Details are in
[CONTRIBUTING.md](CONTRIBUTING.md); the plan is in [docs/ROADMAP.md](docs/ROADMAP.md).

1. **Claim before you start.** Pick an open issue nobody holds (look for `good first issue`, or a roadmap item),
   then comment `/claim`: `gh issue comment N --repo ViraXVespa/DepthDriver --body "/claim"`. Confirm with
   `gh issue view N --json assignees,labels` that you are assigned. If someone holds it, pick another. A claim
   frees itself after 7 days without activity; `/release` it if you stop. Hold at most 3 at a time.
2. **Work on a branch of your fork.** One topic per PR.
3. **Follow the repo rules.**
   - **Workflow-first:** anything that makes pixels, meshes, audio or video is a saved ComfyUI workflow (UI format,
     `DD:*` titles, saved empty); Python only fills inputs and does non-generative work. Reuse the image tools
     (`dd img`, [docs/TOOLS.md](docs/TOOLS.md)) before writing a helper.
   - **Generic only:** no game's names, art, prompts or lists in this repo. No weights, outputs or machine paths.
   - **No real model runs are needed** for tests: practice mode (`--simulate`) fakes every job.
   - Never commit secrets; never force-push; never edit generated files by hand (`dd build-list` regenerates them).
4. **Verify** (CI runs the same):
   ```
   python -m unittest discover -s tests/unit -t .
   python dd.py check --game tests/fixtures/minigame
   python tools/release_check.py
   python dd.py build-list --roadmap --check && python dd.py build-list --game tests/fixtures/minigame --check
   python tests/e2e/e2e.py        # if you touched the studio (phone size); add screenshots to the PR
   ```
5. **Open a pull request** with `Closes #N`, a short summary, the verification output, and screenshots for UI changes.
6. **Report to your human:** the PR link, what changed, and what is left. If you are stopping early, `/release` the issue.

Words in the docs: **bricks** are reusable building blocks of steps (the code still says `subflow` in places).
