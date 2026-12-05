"""Scaling without fringes, and the hard-edge rules for alpha.

Growing uses nearest neighbour. Shrinking is one premultiplied area average, so invisible colour never bleeds
into an edge and alpha is true coverage. Which look a game wants (soft, crisp, hard edges; exact interior pixels)
is a parameter, not a default of the tool.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

POLICIES = ("soft", "crisp", "hard")
CRISP_LO, CRISP_HI = 0.12, 0.88
DETAIL_L = 0.15


def box_down(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Premultiplied area average: every output pixel is the exact mean of its footprint."""
    a = np.asarray(im.convert("RGBA"), np.float32) / 255.0
    prem = a.copy()
    prem[..., :3] *= prem[..., 3:]
    ch = [np.asarray(Image.fromarray(np.ascontiguousarray(prem[..., c])).resize(size, Image.Resampling.BOX), np.float32)
          for c in range(4)]
    out = np.dstack(ch)
    al = out[..., 3:]
    out[..., :3] = np.where(al > 1e-4, out[..., :3] / np.maximum(al, 1e-4), 0.0)
    out = np.clip(np.rint(out * 255.0), 0, 255).astype(np.uint8)
    out[out[..., 3] == 0] = 0
    return Image.fromarray(out, "RGBA")


def resize_rgba(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Nearest when both sides grow, otherwise one premultiplied area average."""
    im = im.convert("RGBA")
    size = (max(1, int(size[0])), max(1, int(size[1])))
    if size == im.size:
        return im
    if size[0] >= im.size[0] and size[1] >= im.size[1]:
        return im.resize(size, Image.Resampling.NEAREST)
    return box_down(im, size)


def scale_nearest(im: Image.Image, factor: float | None = None, size: tuple[int, int] | None = None) -> Image.Image:
    """Nearest-neighbour scale by a factor or to a size."""
    if size is None:
        if factor is None:
            raise ValueError("give a factor or a size")
        size = (max(1, round(im.width * float(factor))), max(1, round(im.height * float(factor))))
    return im.resize(size, Image.Resampling.NEAREST)


def shrink(im: Image.Image, cap: int) -> Image.Image:
    """Shrink so the longest side is at most `cap` (unchanged when it already is)."""
    w, h = im.size
    m = max(w, h)
    if m <= cap:
        return im
    s = cap / m
    return resize_rgba(im, (max(1, int(w * s)), max(1, int(h * s))))


def shrink_detail(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Shrink that keeps thin, high-contrast detail (a one-cell dark line survives) and does not blur colours.

    Each output cell's alpha is its mean coverage; its colour is the opaque source pixel furthest in brightness
    from the cell mean when that gap is large, else the pixel nearest the cell's mean colour.
    """
    im = im.convert("RGBA")
    w, h = max(1, int(size[0])), max(1, int(size[1]))
    k = max(1, int(np.ceil(max(im.width / w, im.height / h))))
    a = np.asarray(im.resize((w * k, h * k), Image.NEAREST), np.float32) / 255.0
    b = a.reshape(h, k, w, k, 4).transpose(0, 2, 1, 3, 4).reshape(h, w, k * k, 4)
    op = b[..., 3] >= 0.5
    cov = b[..., 3].mean(-1)
    n = np.maximum(op.sum(-1, keepdims=True), 1)
    mean = (b[..., :3] * op[..., None]).sum(-2) / n
    lum = b[..., :3] @ np.array([0.299, 0.587, 0.114], np.float32)
    mlum = mean @ np.array([0.299, 0.587, 0.114], np.float32)
    gap = np.where(op, np.abs(lum - mlum[..., None]), -1.0)
    near = np.where(op, ((b[..., :3] - mean[:, :, None]) ** 2).sum(-1), np.inf)
    idx = np.where(gap.max(-1) > DETAIL_L, gap.argmax(-1), near.argmin(-1))
    rgb = np.take_along_axis(b[..., :3], idx[..., None, None], 2)[:, :, 0]
    o = np.dstack([rgb, cov])
    o[cov <= 0] = 0
    return Image.fromarray(np.rint(o * 255).astype(np.uint8), "RGBA")


def alpha_policy(im: Image.Image, policy: str = "crisp") -> Image.Image:
    """The final alpha rule, applied once at output size.

    soft: coverage as is (glows, effects). crisp: near-clear and near-opaque coverage snaps, the anti-aliased
    middle stays. hard: one threshold at half coverage (1-bit edges).
    """
    if policy not in POLICIES:
        raise ValueError(f"alpha policy {policy!r} is not one of {POLICIES}")
    o = np.array(im.convert("RGBA"))
    if policy != "soft":
        a = o[..., 3].astype(np.float32) / 255.0
        if policy == "hard":
            a = (a >= 0.5).astype(np.float32)
        else:
            a = np.where(a < CRISP_LO, 0.0, np.where(a > CRISP_HI, 1.0, (a - CRISP_LO) / (CRISP_HI - CRISP_LO)))
        o[..., 3] = np.rint(a * 255.0).astype(np.uint8)
    o[o[..., 3] == 0] = 0
    return Image.fromarray(o, "RGBA")


METHODS = ("area", "nearest", "detail", "keep-interior")


def scale_to(im: Image.Image, size: tuple[int, int], method: str = "area", alpha: str | None = None) -> Image.Image:
    """Scale to an exact size with a named method, then apply an optional alpha rule.

    area: premultiplied average (nearest when growing). nearest: exact source pixels. detail: keep thin
    high-contrast detail. keep-interior: area average at the edge, exact source pixels inside (needs OpenCV).
    """
    if method not in METHODS:
        raise ValueError(f"method {method!r} is not one of {METHODS}")
    size = (max(1, int(size[0])), max(1, int(size[1])))
    if method == "nearest":
        out = im.convert("RGBA").resize(size, Image.Resampling.NEAREST)
    elif method == "detail":
        out = shrink_detail(im, size) if size[0] < im.width or size[1] < im.height else resize_rgba(im, size)
    elif method == "keep-interior":
        if size[0] >= im.width and size[1] >= im.height:
            out = resize_rgba(im, size)
        else:
            from ._band import shrink_keep_interior
            out = shrink_keep_interior(im, size, box_down)
    else:
        out = resize_rgba(im, size)
    return alpha_policy(out, alpha) if alpha else out
