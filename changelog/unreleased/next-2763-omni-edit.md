bump: minor
ship: yes
kind: changed

The Z-Image edit workflow runs on a checkpoint trained for editing
(issue #2763): the released Z-Image 6B Omni v3 fine-tune of Z-Image
Base, a full fine-tune trained on the native Omni conditioning the
workflow's encoders carry, at its own sampler recipe (28 steps, cfg
3.5, euler) and its publisher's prompt form — the [TASK: EDIT]
prefix its task selection reads. On the Turbo checkpoint it shared with the still
workflow, the picture tokens read as a picture to reproduce and the
named change never landed — the output was a faithful redraw, not an
edit. The still workflow keeps the Turbo checkpoint; the pair guard
gains a recipe-exemption table beside its file table, so the twins'
deliberate divergence — different checkpoints, each with its own
recipe — stands recorded with its reason and held honest by tests.
Z-Image-Omni-Base and Z-Image-Edit stand unreleased and are adopted
nowhere.
