bump: minor
kind: changed
ship: yes

The zimage-turbo-edit workflow runs on Qwen-Image-Edit-2511 (issue
\#2763): Comfy-Org's int8 single-file form of Qwen's released edit
model, at its own shipped recipe (40 steps, cfg 3.0, euler). The row
keeps its id and its case; its architecture is replaced whole, on the
Author's ruling — on the Z-Image Turbo checkpoint it was born with,
the picture tokens read as a picture to reproduce and the named
change never landed (the output was a faithful redraw, not an edit),
and no released Z-Image-architecture candidate carries a measured
record of performing the edit. The still workflow keeps the Turbo
checkpoint and its recipe; the pair guard's recipe-exemption table
stands beside its file table, so the twins' deliberate divergence —
different architectures, each with its own recipe — stands recorded
with its reasons and held honest by tests. Z-Image-Omni-Base and
Z-Image-Edit stand unreleased and are adopted nowhere.
