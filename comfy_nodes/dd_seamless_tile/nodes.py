"""ComfyUI nodes for seamless tiles: latent rolling + a wrap-padded VAE decode.

Original to DepthDriver (Apache-2.0), written from scratch. The technique — roll the
latent by a timestep-derived offset at every sampling step so the model itself paints
across the moving wrap seam, then wrap-pad the latent before the VAE decode so the
decode does not reintroduce a seam — is an approach, not copied code or workflow JSON.

The pure maths lives in `seam_math.py` (no torch), so this repo's unit tests can cover
it without a ComfyUI install. This module is the thin ComfyUI shell around it and is
only ever imported by ComfyUI itself.
"""
from __future__ import annotations

from .seam_math import centre_crop_hw, crop_amounts, isfinite_number, roll_offsets, roll_spatial, wrap_pad


def _timestep_value(timestep) -> float:
    """One step's timestep as a float (the first element when it arrives as a tensor)."""
    try:
        flat = timestep.flatten()
        return float(flat[0]) if len(flat) else 0.0
    except (AttributeError, TypeError, ValueError):
        return float(timestep) if isfinite_number(timestep) else 0.0


def _run_wrapped(executor, x, timestep, kwargs):
    """Call the wrapped model function, whichever executor shape this ComfyUI uses."""
    execute = getattr(executor, "execute", None)
    if callable(execute):
        return execute(x, timestep, **kwargs)
    return executor(x, timestep, **kwargs)


def _rolled(x, timestep, patch_size, call):
    """Run `call` on the latent rolled by this step's offset; roll the answer back.

    `call` takes the (possibly rolled) latent and returns the model's answer.
    A latent that is not a plain spatial grid, and a step whose offset is zero,
    reach `call` untouched.
    """
    if x is None or getattr(x, "dim", lambda: 0)() < 4:
        return call(x)
    dy, dx = roll_offsets(_timestep_value(timestep), int(x.shape[-2]), int(x.shape[-1]),
                          int(patch_size))
    if not dy and not dx:
        return call(x)
    out = call(roll_spatial(x, dy, dx))
    if getattr(out, "shape", None) == x.shape:
        return roll_spatial(out, -dy, -dx)
    return out


class DDSeamlessTileModel:
    """Patch a model so every sampling step sees the latent rolled by a new offset.

    The wrap seam — the latent's edge, where a tile's left side must continue its
    right side — moves into the middle of the picture at each step, and the model
    paints across it there. The model's answer is rolled back before it is handed
    to the sampler, so the sampler's own bookkeeping never sees the roll. A latent
    that is not a plain spatial grid (fewer than 4 dimensions) is passed through
    untouched rather than guessed at.
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "model": ("MODEL",),
            "patch_size": ("INT", {"default": 2, "min": 1, "max": 8, "step": 1,
                                   "tooltip": "Roll offsets are whole multiples of the model's patch size."}),
        }}

    RETURN_TYPES = ("MODEL",)
    RETURN_NAMES = ("model",)
    FUNCTION = "patch"
    CATEGORY = "model/patches"
    DESCRIPTION = "Make a model tileable: roll the latent by a new offset at every sampling step."

    def patch(self, model, patch_size):
        patched = model.clone()

        def wrapper(executor, x=None, timestep=None, **kwargs):
            # ComfyUI's sampler calls a unet function wrapper in the dict style:
            # wrapper(apply_model, {"input": x, "timestep": t, "c": {...}}) — two
            # positional arguments, where the plain call would be
            # apply_model(input, timestep, **c). Support that first; the executor
            # style (wrapper(executor, x, timestep, **kwargs)) is the other shape
            # a ComfyUI can use, so accept both and share the roll.
            if isinstance(x, dict) and "input" in x:
                args = x
                cond = args.get("c") or {}
                step = args.get("timestep")
                return _rolled(args.get("input"), step, patch_size,
                               lambda rolled: executor(rolled, step, **cond))
            return _rolled(x, timestep, patch_size,
                           lambda rolled: _run_wrapped(executor, rolled, timestep, kwargs))

        patched.set_model_unet_function_wrapper(wrapper)
        return (patched,)


class DDSeamlessVAEDecode:
    """Decode a latent whose edges wrap: pad with the opposite edge, decode, crop back.

    A plain decode treats the latent's border as the picture's border and shades it
    like one, which puts a seam back into a tile whose sampling was seamless. The
    pad gives the decoder the wrapped neighbourhood; the crop removes exactly the
    pad again, measured from the decoded size so no scale factor is assumed.
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "samples": ("LATENT",),
            "vae": ("VAE",),
            "pad": ("INT", {"default": 4, "min": 0, "max": 32, "step": 1,
                            "tooltip": "Latent cells of wrap padding on each side before decoding. 0 decodes plainly."}),
        }}

    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("image",)
    FUNCTION = "decode"
    CATEGORY = "latent"
    DESCRIPTION = "VAE decode for a tileable latent: wrap-pad, decode, crop back."

    def decode(self, samples, vae, pad):
        latent = samples["samples"]
        if int(pad) <= 0 or getattr(latent, "dim", lambda: 0)() != 4:
            return (vae.decode(latent),)
        padded = wrap_pad(latent, int(pad))
        image = vae.decode(padded)
        # ComfyUI hands images back channels-last (BHWC): height and width are
        # the two middle axes and the last axis is colour (three or four
        # channels). Crop the spatial axes only — reading the last two axes as
        # (height, width) instead slices the width and the channel axis, which
        # cut the Qwen VAE's RGBA output down to two channels (the saved tile
        # rendered grayscale) and never cropped the height at all.
        ih, iw = int(image.shape[-3]), int(image.shape[-2])
        py, px = crop_amounts((int(padded.shape[-2]), int(padded.shape[-1])),
                              (ih, iw), int(pad))
        if py or px:
            target = (ih - 2 * py, iw - 2 * px)
            top, left, height, width = centre_crop_hw((ih, iw), target)
            image = image[..., top:top + height, left:left + width, :]
        return (image.contiguous(),)


NODE_CLASS_MAPPINGS = {
    "DDSeamlessTileModel": DDSeamlessTileModel,
    "DDSeamlessVAEDecode": DDSeamlessVAEDecode,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "DDSeamlessTileModel": "Seamless tile (latent roll)",
    "DDSeamlessVAEDecode": "VAE Decode (seamless tile)",
}
