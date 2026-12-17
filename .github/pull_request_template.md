## What this changes

<!-- One topic per PR. What and why, in a few lines. Reference the issue on its own line below — a Refs line, not a closing keyword. -->

Refs #...

## Claim

- [ ] I claimed the issue this PR references (comment `/claim` on the issue first). The issue closes on its evidence, not on this PR: when the change lands, the landing record (this PR, its merge, the verification) is posted on the issue, and the issue is closed from there.
- [ ] I opened it as a **draft** right after claiming and pushed in progress; I check in (push, comment or `/checkin`)
      at least every 90 minutes, and I mark it **ready for review** only when the checks below pass.

## How I checked it

- [ ] `python -m unittest discover -s tests/unit -t .`
- [ ] `python tools/release_check.py`
- [ ] `python tools/roadmap_check.py` (the GameRight roadmap gate) and `python dd.py build-list --game tests/fixtures/minigame --check`
      (regenerated and committed if they changed)
- [ ] `python dd.py profiles --check` (if profiles or the workflow catalog changed)
- [ ] `python tests/e2e/e2e.py` (if the studio changed), and on a fresh `dd init` game for type changes
- [ ] A real ComfyUI run, if this adds or changes a workflow. Card and peak: <!-- e.g. RTX 4060 Ti 16 GB, 8,024 MiB -->

## Rules

- [ ] Workflow-first: anything that generates pixels, meshes, audio or video is a saved ComfyUI workflow; Python
      only fills `DD:*` inputs and does non-generative work.
- [ ] Generic: no game's names, lists, prompts or art; no outputs, weights or host files.
- [ ] Numbers are measured, or marked as estimates.
- [ ] New models are in the README license table with their limits.
- [ ] Docs updated (CONFIG, WORKFLOWS, VRAM, CONTRIBUTING) where behavior changed.
