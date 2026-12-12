"""Declared accessory regions, read for the drift report (issue #1679).

Accessories were the drift check's named gap (#1017): nothing read
them as such, so the class stood UNMEASURED on every row rather than
dressing palette or face evidence as an accessory metric. This is
the read that closes it, built on the census's instruments
(`imaging.census`): a subject declares its accessory regions on its
record — a list of {name, box}, the box fractions of the frame, read
from the style profile's homes (the record's top level, a facet, a
section's data). Each region is read per picture three ways: its
material-class shares (`census.classify` in the window), its mean
colour compared on chromaticity (`census.census`'s bright-pixel
mean — a piece filling less of its window reads darker without
being a different colour), and its presence (the filled share).

The bands calibrate from the locked references the way the palette
class's do: twice the anchors' own spread, floored — the share band
at `SHARE_FLOOR` (the palette floor's value, so a share move means
the same in both classes) and the colour band at the census's own
`DIFFER_TOL` (the distance its production cases measured as two
station colours reading different). A departure names the region
and shows the evidence: the shares, the hexes, the distances. A
subject declaring no regions keeps the class UNMEASURED, named.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.imaging import census, palette
from depthdriver.imaging.imgio import hex_of

SHARE_FLOOR = 0.10     # the class-share band's floor (drift's PALETTE_FLOOR)
SPREAD = 2.0           # the bands sit at this multiple of the anchors' spread
WORD_EPS = 0.02        # a class share's move worth naming (driftrow's WORD_EPS)
FILLED = 0.5           # an anchor region at least this filled is a presence
GONE_SHARE = 0.5       # under this share of the anchors' least fill: gone


def accessory_regions(doc) -> list[dict] | None:
    """The accessory regions a subject record declares, or None: a
    top-level `accessories` list, an `accessories` facet, or an
    accessories section's data — the style profile's homes, read in
    that order. Each entry is {name, box} with the box four fractions
    of the frame [left, top, right, bottom]. A declaration that is
    present but malformed refuses in plain words."""
    if not isinstance(doc, dict):
        return None
    candidates = [doc.get("accessories")]
    facets = doc.get("facets")
    if isinstance(facets, dict):
        candidates.append(facets.get("accessories"))
    sections = doc.get("sections")
    if isinstance(sections, dict):
        section = sections.get("accessories")
        if isinstance(section, dict):
            data = section.get("data")
            if isinstance(data, dict):
                candidates.append(data.get("accessories"))
    for cand in candidates:
        if cand is not None:
            return _validate(cand)
    return None


def _validate(cand) -> list[dict]:
    if not isinstance(cand, list) or not cand:
        raise ValueError("accessories must be a non-empty list of "
                         "{name, box} objects")
    out, seen = [], set()
    for entry in cand:
        if not isinstance(entry, dict):
            raise ValueError("each accessory must be a {name, box} object")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("each accessory needs a name")
        if name in seen:
            raise ValueError(f"accessory {name!r} is declared twice")
        seen.add(name)
        box = entry.get("box")
        if (not isinstance(box, (list, tuple)) or len(box) != 4
                or any(not isinstance(v, (int, float)) or isinstance(v, bool)
                       for v in box)):
            raise ValueError(f"accessory {name!r}: box must be four "
                             "fractions [left, top, right, bottom]")
        l, t, r, b = (float(v) for v in box)
        if not (0.0 <= l < r <= 1.0 and 0.0 <= t < b <= 1.0):
            raise ValueError(f"accessory {name!r}: box fractions must sit "
                             "inside the frame, left before right and top "
                             "before bottom")
        out.append({"name": name, "box": (l, t, r, b)})
    return out


def _px_box(box, size) -> tuple[int, int, int, int]:
    w, h = size
    l, t, r, b = box
    return (max(0, int(l * w)), max(0, int(t * h)),
            min(w, max(int(l * w) + 1, round(r * w))),
            min(h, max(int(t * h) + 1, round(b * h))))


def region_read(im: Image.Image, regions: list[dict]) -> dict:
    """One picture's read of every declared region: the material-class
    shares and the filled share of the window (census.classify), and
    the bright pixels' mean colour with its chromaticity
    (census.census's station read)."""
    out = {}
    for reg in regions:
        box = _px_box(reg["box"], im.size)
        cls = census.classify(im, box=box)
        area = (box[2] - box[0]) * (box[3] - box[1])
        station = census.census(im, [(reg["name"], box)])["stations"][0]
        mean = station["mean"]
        chroma = None
        if mean is not None:
            total = float(sum(mean))
            chroma = [v / total for v in mean] if total > 0 else None
        out[reg["name"]] = {"box": list(box), "fractions": cls["fractions"],
                            "fill": round(cls["pixels"] / area, 4),
                            "mean": mean, "hex": station["hex"],
                            "chroma": chroma,
                            "bright_px": station["bright_px"]}
    return out


def accessory_context(reads: list[dict]) -> dict:
    """The anchors' aggregate per region, with the bands: each band
    is twice the anchors' own spread, floored — the share band at
    SHARE_FLOOR, the colour band at the census's DIFFER_TOL."""
    ctx = {}
    for name in reads[0]:
        agg = {c: sum(r[name]["fractions"].get(c, 0.0) for r in reads)
               / len(reads) for c in census.CLASSES}
        spread = max(palette.share_delta(r[name]["fractions"], agg)
                     for r in reads)
        chromas = [r[name]["chroma"] for r in reads
                   if r[name]["chroma"] is not None]
        cagg, cspread, agg_hex = None, 0.0, None
        if chromas:
            raw = np.mean(chromas, axis=0)
            cagg = [float(v) for v in raw / raw.sum()]
            cspread = max(float(np.linalg.norm(np.array(c) - np.array(cagg)))
                          for c in chromas)
            means = [r[name]["mean"] for r in reads
                     if r[name]["mean"] is not None]
            agg_hex = hex_of(tuple(round(float(v)) for v in
                                   np.mean(means, axis=0)))
        ctx[name] = {"agg": agg,
                     "class_band": max(SHARE_FLOOR, SPREAD * spread),
                     "chroma": cagg,
                     "chroma_band": max(census.DIFFER_TOL, SPREAD * cspread),
                     "min_fill": min(r[name]["fill"] for r in reads),
                     "agg_hex": agg_hex}
    return ctx


def measure_accessories(im: Image.Image, regions: list[dict],
                        actx: dict) -> tuple[list[str], dict]:
    """One picture against the anchors' accessory context: the
    departures in plain words (each naming its region, with the
    evidence) and the per-region measures with their bands."""
    read = region_read(im, regions)
    departures: list[str] = []
    measures: dict = {}
    for reg in regions:
        name = reg["name"]
        r, a = read[name], actx[name]
        m = {"fill": r["fill"], "class_band": round(a["class_band"], 4),
             "chroma_band": round(a["chroma_band"], 4)}
        measures[name] = m
        if a["min_fill"] >= FILLED and r["fill"] < GONE_SHARE * a["min_fill"]:
            departures.append(
                f"accessories: the {name} is gone — it fills "
                f"{r['fill']:.2f} of its window against at least "
                f"{a['min_fill']:.2f} in every locked reference")
            continue
        delta = palette.share_delta(r["fractions"], a["agg"])
        m["class_delta"] = round(delta, 4)
        if delta > a["class_band"]:
            moved = sorted(((c, a["agg"].get(c, 0.0), r["fractions"].get(c, 0.0))
                            for c in set(r["fractions"]) | set(a["agg"])
                            if abs(r["fractions"].get(c, 0.0)
                                   - a["agg"].get(c, 0.0)) >= WORD_EPS),
                           key=lambda t: -abs(t[2] - t[1]))[:3]
            words = ", ".join(f"{c} {x:.2f} -> {y:.2f}" for c, x, y in moved)
            departures.append(
                f"accessories: the {name}'s makeup moved — its class "
                f"shares sit {delta:.2f} from the locked references', "
                f"past the band of {a['class_band']:.2f} (moved: {words})")
        if a["chroma"] is not None:
            if r["chroma"] is None:
                departures.append(
                    f"accessories: the {name} reads empty — no bright "
                    f"pixels in its window, where the locked references "
                    f"read {a['agg_hex']}")
            else:
                d = float(np.linalg.norm(np.array(r["chroma"])
                                         - np.array(a["chroma"])))
                m["chroma_distance"] = round(d, 4)
                if d > a["chroma_band"]:
                    departures.append(
                        f"accessories: the {name} changed colour — its "
                        f"chromatic distance from the locked references "
                        f"is {d:.3f}, past the band of "
                        f"{a['chroma_band']:.3f} (was {a['agg_hex']}, "
                        f"reads {r['hex']} now)")
    return departures, measures
