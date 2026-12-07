"""The seam maths for the seamless-tile node pack: pure, no torch, no ComfyUI.

Written from scratch for DepthDriver (Apache-2.0). The idea — roll the latent by a
different offset at every sampling step so the wrap seam keeps moving into the middle
of the picture, where the model paints across it — is a technique, not code; nothing
here is copied from any other project.

Two pieces:

* `roll_offsets` picks one step's offset from the step's timestep. The offset is a
  deterministic function of the timestep alone, so every call the sampler makes at
  the same timestep (the conditional and unconditional passes, a restarted run with
  the same seed and settings) rolls by the same amount, and successive steps — whose
  timesteps always differ — roll by different amounts. The fractions use irrational
  multipliers (a Weyl sequence), so the offsets walk around the picture instead of
  cycling through a short pattern. Offsets are aligned to the model's patch size:
  rolling by a non-multiple of the patch would put the seam between patch cells,
  where a patch-based model cannot paint across it as cleanly.
* `roll_spatial` / `wrap_pad` / `crop_amounts` do the tensor work in whichever
  library the caller has: torch inside ComfyUI, numpy in this repo's unit tests.
"""
from __future__ import annotations

import math

# Irrational step multipliers for the two axes (golden ratio conjugate and a second
# Weyl constant), so the x and y offsets do not move in lockstep.
_STEP_Y = 0.6180339887498949
_STEP_X = 0.7548776662466927


def _aligned_offset(timestep: float, step: float, size: int, patch: int) -> int:
    if size <= 0:
        return 0
    patch = max(1, int(patch))
    cells = size // patch
    if cells <= 1:
        return 0
    phase = (float(timestep) * step) % 1.0
    return (int(phase * cells) * patch) % size


def roll_offsets(timestep: float, height: int, width: int, patch: int = 2) -> tuple[int, int]:
    """(dy, dx) to roll a latent of `height` x `width` cells at `timestep`.

    Both offsets are multiples of `patch` (or 0 when the latent is too small to
    roll in whole patches), and each is smaller than its dimension.
    """
    return (_aligned_offset(timestep, _STEP_Y, int(height), patch),
            _aligned_offset(timestep, _STEP_X, int(width), patch))


def roll_spatial(x, dy: int, dx: int):
    """Circularly roll the last two (spatial) axes of a torch tensor or numpy array."""
    if not dy and not dx:
        return x
    if type(x).__module__.startswith("torch"):
        return x.roll(shifts=(int(dy), int(dx)), dims=(-2, -1))
    import numpy as np

    return np.roll(x, shift=(int(dy), int(dx)), axis=(-2, -1))


def wrap_pad(x, pad: int):
    """Circularly pad the last two axes by `pad` cells on every side.

    Padding with the picture's own opposite edge is what lets a VAE decode see
    across the wrap instead of inventing a border, which would reintroduce a seam.
    """
    pad = int(pad)
    if pad <= 0:
        return x
    if type(x).__module__.startswith("torch"):
        import torch

        return torch.nn.functional.pad(x, (pad, pad, pad, pad), mode="circular")
    import numpy as np

    widths = [(0, 0)] * (x.ndim - 2) + [(pad, pad), (pad, pad)]
    return np.pad(x, widths, mode="wrap")


def crop_amounts(decoded_latent_hw: tuple[int, int], image_hw: tuple[int, int], pad: int) -> tuple[int, int]:
    """Pixels to crop off each side of a decoded wrap-padded latent.

    `decoded_latent_hw` is the size of the latent that was actually decoded — the
    padded one. The decode scale is measured from the actual shapes (decoded size
    / decoded latent size), never assumed, so a VAE whose scale is not a whole
    number still crops the pad back off exactly.
    """
    lh, lw = decoded_latent_hw
    ih, iw = image_hw
    if pad <= 0 or lh <= 0 or lw <= 0:
        return (0, 0)
    return (int(round(pad * ih / lh)), int(round(pad * iw / lw)))


def centre_crop_hw(image_hw: tuple[int, int], target_hw: tuple[int, int]) -> tuple[int, int, int, int]:
    """(top, left, height, width) of the centre crop of `image_hw` down to `target_hw`."""
    ih, iw = image_hw
    th, tw = target_hw
    th, tw = min(th, ih), min(tw, iw)
    return ((ih - th) // 2, (iw - tw) // 2, th, tw)


def isfinite_number(value: object) -> bool:
    try:
        return math.isfinite(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
