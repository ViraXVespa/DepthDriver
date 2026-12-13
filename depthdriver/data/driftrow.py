"""One picture against the drift context (issue #1017): the
per-class measures, the departures in plain words, and the
unmeasured classes, for `data.drift`'s report rows. Split out of
drift.py along the seam (the file-cap ratchet): the report assembly
there, the per-picture measurement here. Accessories are measured
by `data.driftacc` where the subject declares regions (#1679).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from depthdriver.imaging import compare, facereg, palette, stylegate

from .driftacc import measure_accessories

WORD_EPS = 0.02         # a colour word's move worth naming, as a share

ACCESSORIES_UNMEASURED = ("accessories: no accessory regions are "
                          "declared for this subject, so this class "
                          "is not scored")


def measure_row(name: str, im: Image.Image, ctx: dict, *, anchor: bool,
                out_dir=None) -> dict:
    """One picture's row: palette delta against the anchors'
    aggregate (the moved words named), the stylegate check, and the
    face read against the master's where one can be taken."""
    shares = palette.colour_shares(im)
    delta = palette.share_delta(shares, ctx["agg"])
    moved = sorted(((w, ctx["agg"].get(w, 0.0), shares.get(w, 0.0))
                    for w in set(shares) | set(ctx["agg"])
                    if abs(shares.get(w, 0.0) - ctx["agg"].get(w, 0.0))
                    >= WORD_EPS), key=lambda t: -abs(t[2] - t[1]))[:4]
    departures: list[str] = []
    measures: dict = {"palette_share_delta": delta,
                      "palette_band": ctx["band"]}
    if delta > ctx["band"]:
        words = ", ".join(f"{w} {a:.2f} -> {b:.2f}" for w, a, b in moved)
        departures.append(f"palette: the colour-word shares sit {delta:.2f} "
                          f"from the anchors' aggregate, past the band "
                          f"of {ctx['band']:.2f} (moved: {words})")
    style = stylegate.check_style(im, ctx["profile"])
    measures["style"] = style["measurements"]
    if not style["ok"]:
        departures.extend(f"style register: {p}" for p in style["problems"])
    unmeasured = [f"style register: {u}" for u in style["unmeasured"]]
    if ctx.get("accessories") is None:
        unmeasured.append(ACCESSORIES_UNMEASURED)
    else:
        acc_words, acc_measures = measure_accessories(
            im, ctx["regions"], ctx["accessories"])
        measures["accessories"] = acc_measures
        departures.extend(acc_words)
    if ctx["master_read"] is None:
        unmeasured.append("identity (face): no locked reference shows a "
                          "face a read can be taken from")
    elif name == ctx["master_path"]:
        measures["identity"] = {"master": True}
    else:
        read = facereg.face_read(im)
        if read is None:
            unmeasured.append("identity (face): this picture shows no "
                              "face a read can be taken from")
        else:
            fmeasures, fwords = facereg.compare_read(
                read, ctx["master_read"])
            measures["identity"] = fmeasures
            departures.extend(f"identity: {w}" for w in fwords)
    row = {"name": name, "anchor": anchor, "drift": bool(departures),
           "departures": departures, "measures": measures,
           "unmeasured": unmeasured, "evidence": []}
    if departures and out_dir is not None:
        row["evidence"].append(_heatmap(name, im, ctx, out_dir))
    return row


def _heatmap(name: str, im: Image.Image, ctx: dict, out_dir) -> str:
    """The drifting picture against its nearest anchor, changed
    pixels hot — written under out_dir, cited by path."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    shares = palette.colour_shares(im)
    best, best_delta = None, None
    for anchor_im in ctx["anchor_ims"]:
        d = palette.share_delta(shares, palette.colour_shares(anchor_im))
        if best_delta is None or d < best_delta:
            best, best_delta = anchor_im, d
    target = out / f"{Path(name).stem or 'candidate'}-drift-heatmap.png"
    fitted = im if im.size == best.size else im.resize(best.size)
    compare.heatmap(best, fitted).save(target)
    return str(target)
