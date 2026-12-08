"""The trial cast's pictures, drawn by the trial setup step.

The repo's rule is that pictures live in docs/media/ or demo/files/
— trial art is neither, so the trial ships no picture files:
`dd godot trial` draws these simple shapes itself when it builds
the trial game (they are generated files in the placed copy). The
drawings are the testbed sample's (sample_art.py) — one drawing
implementation for both, since the trial cast mirrors the sample's
shapes: a hero, two worn pieces, a slime. Each picture is a 128×128
transparent canvas with one flat shape, so the stage, the layer
ordering and the variant colours read at a glance.

These are practice pictures on purpose: the trial exists so a
person can watch the whole loop — subjects in a store, an export,
art on a stage in their own project — before any model runs. The
guide (docs/TRIAL.md) shows how to replace them with real
generations in the studio.
"""
from __future__ import annotations

from depthdriver.godot import sample_art

# subject id -> PNG bytes for the subject's one picture. Pieces are
# drawn full-canvas, the way paperdoll layer art works: the whole
# subject canvas with only that slot's piece drawn.
PICTURES = {
    "trial-hero": sample_art._hero(),
    "trial-red-hair": sample_art._hair((196, 44, 36, 255)),
    "trial-cape": sample_art._cape(),
    "trial-slime": sample_art._slime(),
}
