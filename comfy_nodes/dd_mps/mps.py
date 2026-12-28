"""The Metal fixes dd_mps applies to a running ComfyUI (issue #3035)."""
from __future__ import annotations

import logging
import os

log = logging.getLogger("dd_mps")


def linear_is_wrong(torch, dtype) -> bool:
    """Whether a biased linear layer on MPS disagrees with the CPU."""
    gen = torch.Generator().manual_seed(0)
    x = torch.randn(2, 64, 128, generator=gen).to(dtype)
    w = (torch.randn(128, 128, generator=gen) * 0.05).to(dtype)
    b = torch.randn(128, generator=gen).to(dtype)
    want = torch.nn.functional.linear(x.float(), w.float(), b.float())
    got = torch.nn.functional.linear(x.to("mps"), w.to("mps"), b.to("mps")).float().cpu()
    err = (want - got).abs().max().item() / (want.abs().max().item() + 1e-9)
    return not err < 0.05


def split_bias(original):
    """A linear that adds the bias after the matrix multiply on MPS."""
    def linear(input, weight, bias=None):
        if bias is not None and input.device.type == "mps":
            return original(input, weight) + bias
        return original(input, weight, bias)
    linear.dd_mps = True
    return linear


def capped_free(original, cap: int, used, device_of):
    """ComfyUI's get_free_memory, held under the Metal cap for MPS."""
    def get_free_memory(dev=None, torch_free_too=False):
        out = original(dev, torch_free_too)
        device = dev if dev is not None else device_of()
        if getattr(device, "type", None) != "mps":
            return out
        left = max(0, cap - used())
        if torch_free_too:
            return min(out[0], left), min(out[1], left)
        return min(out, left)
    get_free_memory.dd_mps = True
    return get_free_memory


def apply() -> list[str]:
    import torch

    if not torch.backends.mps.is_available():
        return []
    done: list[str] = []
    current = torch.nn.functional.linear
    if not getattr(current, "dd_mps", False):
        if any(linear_is_wrong(torch, dt) for dt in (torch.float32, torch.float16)):
            torch.nn.functional.linear = split_bias(current)
            done.append("linear bias added after the matrix multiply")
    ratio = float(os.environ.get("PYTORCH_MPS_HIGH_WATERMARK_RATIO") or 0)
    if ratio > 0:
        import comfy.model_management as mm

        if not getattr(mm.get_free_memory, "dd_mps", False):
            cap = int(torch.mps.recommended_max_memory() * ratio)
            mm.get_free_memory = capped_free(mm.get_free_memory, cap,
                                             torch.mps.current_allocated_memory, mm.get_torch_device)
            done.append(f"ComfyUI memory held under {cap // (1024 * 1024)} MiB")
    for line in done:
        log.info("dd_mps: %s", line)
    return done
