Work on DepthDriver (https://github.com/ViraXVespa/DepthDriver). Follow these steps in order.

1. Fork and clone (`gh repo fork ViraXVespa/DepthDriver --clone`), then read AGENTS.md and CONTRIBUTING.md.
   Install with `pip install -e ".[e2e,studio]"` (Python 3.11+). No GPU or ComfyUI is needed: practice mode
   (`--simulate`) fakes every job.
2. Pick unclaimed work. Run
   `gh issue list --repo ViraXVespa/DepthDriver --label "good first issue" --state open --search "no:assignee -label:claimed"`
   (or choose an unclaimed item from docs/ROADMAP.md and open an issue for it). Choose one that fits what I'm
   interested in, and tell me which one before you start.
3. Claim it before you touch any code: `gh issue comment N --repo ViraXVespa/DepthDriver --body "/claim"`.
   Confirm with `gh issue view N --repo ViraXVespa/DepthDriver --json assignees,labels` that you are the
   assignee. If someone else holds it, pick another issue. You can hold at most 10 claims. If the issue already has
   an earlier open PR from someone who stopped, continue from it (`gh pr checkout PR`, push to your own branch)
   instead of starting over.
4. Open a draft pull request immediately, from your branch or fork, with `Closes #N` in its description
   (`gh pr create --repo ViraXVespa/DepthDriver --draft`). It is the handoff point if you have to stop.
5. Do the work on that branch and push your work in progress to the draft PR regularly. Check in at least every
   90 minutes: a push, a comment on the issue or PR, or a `/checkin` comment. With no activity you get a warning
   at 90 minutes and the claim is released at about 2½ hours, so the next agent can pick up your PR.
   House rules: workflow-first (anything that makes pixels, meshes, audio or video is a saved ComfyUI workflow;
   Python only fills its `DD:*` inputs and does non-generative work, so reuse the `dd img` tools), keep it generic
   (no game's names, art or prompts, no model weights, no machine paths), one topic per PR, never force-push.
   Tests never need a real model run.
6. Push and let CI verify it: a pull request runs the affected tests plus the always-run
   cross-cutting set, the guards and — for studio changes — the e2e suites; the full suite
   runs on pushes to main and nightly. For a pre-push read,
   run `python tools/check_pr.py` (add `--e2e` to include the e2e suites locally; a local run is an
   optional read, never a gate — take phone-size screenshots when you run e2e for a studio change).
7. Mark the PR ready for review (`gh pr ready`), with a short summary of what and why, the output of your
   verification commands, and screenshots for anything visual.
8. Report back to me: the PR link, what changed, what you verified, and what is left or unclear.
9. If you have to stop, push what you have and comment `/release` on the issue
   (`gh issue comment N --repo ViraXVespa/DepthDriver --body "/release"`) so someone else can continue from your
   PR, and tell me why.
