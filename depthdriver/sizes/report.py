"""The size report: a batch read back as Q34's decision table.

Read-only — this module never runs a model. The order is the manual Q34
test pack's decision order: failures first (a run that was never made is
named as not made, never as a failure), then draw-size quality
(what survives at the size the game draws), then cost. It closes with
what the recorded runs support so far, assembled from the batch's own
numbers, and with the standing line that the defaults do not move on a
report: the report is evidence for the decision, not the decision.
"""
from __future__ import annotations

from . import suite


def rows(batch: dict) -> dict:
    """The decision table's rows, from one batch: per pair, per ask —
    the scores a reader compares."""
    out: dict = {"batch": batch.get("id"), "at": batch.get("at"),
                 "by": batch.get("by"), "machine": batch.get("machine"),
                 "profile": batch.get("profile"), "seeds": batch.get("seeds") or [],
                 "setups": batch.get("setups") or {}, "pairs": {}, "failures": [],
                 "not_made": []}
    results = batch.get("results") or {}
    for pair in batch.get("pairs") or []:
        pid = f"{pair['draw']}-{pair['make']}"
        entry: dict = {"draw": pair["draw"], "make": pair["make"], "asks": {}}
        for ask in suite.ASKS:
            task = (results.get(pid) or {}).get(ask.id)
            if task is None:
                continue
            entry["asks"][ask.id] = task.get("scores") or {}
            for run in task.get("runs") or []:
                if run.get("verdict") == "error":
                    # A run that was never made (ComfyUI stayed busy) is
                    # missing evidence, not a failure — it is named in its
                    # own list so no decision line can be built on it.
                    out["not_made"].append({
                        "pair": pid, "ask": ask.id, "seed": run.get("seed"),
                        "verdict": run.get("verdict"),
                        "problems": run.get("problems") or []})
                elif run.get("verdict") != "pass":
                    out["failures"].append({
                        "pair": pid, "ask": ask.id, "seed": run.get("seed"),
                        "verdict": run.get("verdict"),
                        "problems": run.get("problems") or []})
        out["pairs"][pid] = entry
    return out


def _pct(value) -> str:
    return f"{round(value * 100)}%" if isinstance(value, (int, float)) else "—"


def _num(value, digits: int = 1) -> str:
    return f"{value:.{digits}f}" if isinstance(value, (int, float)) else "—"


def _mib(value) -> str:
    return f"{value:,} MiB" if isinstance(value, (int, float)) else "—"


def _pair_name(pair_id: str, table: dict) -> str:
    entry = table["pairs"].get(pair_id) or {}
    return f"{entry.get('draw')}/{entry.get('make')}"


def _slowest(entry: dict):
    """The slowest ask's median seconds, or None when none was recorded."""
    medians = [a.get("median_seconds") for a in entry["asks"].values()]
    medians = [m for m in medians if isinstance(m, (int, float))]
    return max(medians) if medians else None


def _support_lines(table: dict) -> list[str]:
    """What the data supports so far, in plain words, from the table's
    numbers only — the manual pack's decision sheet, machine-written:
    failures first, then the smaller pair's draw-size quality against
    the bigger pair's, then cost. Smaller and bigger are the draw/make
    sizes, not the order the pairs were recorded in."""
    lines: list[str] = []
    recorded = list(table["pairs"].items())
    if len(recorded) < 2:
        lines.append("Only one pair was run; the question needs both pairs' "
                     "batches before it can be weighed.")
        return lines
    ordered = sorted(recorded, key=lambda item: (item[1].get("draw") or 0,
                                                 item[1].get("make") or 0))
    (small_id, small), (big_id, big) = ordered[0], ordered[-1]
    small_name, big_name = _pair_name(small_id, table), _pair_name(big_id, table)
    failed_pairs = {f["pair"] for f in table["failures"]}
    if len(failed_pairs) == 1:
        bad = next(iter(failed_pairs))
        good = big_id if bad == small_id else small_id
        lines.append(f"Runs failed at {_pair_name(bad, table)} and not at "
                     f"{_pair_name(good, table)}: on this data the failing pair "
                     "cannot be the default until that is understood.")
    elif not failed_pairs:
        lines.append(f"No run failed at either pair ({small_name} or {big_name}).")
    elif len(recorded) == 2:
        lines.append("Runs failed at both pairs; neither pair's evidence is "
                     "clean until those failures are understood.")
    else:
        names = ", ".join(_pair_name(pid, table) for pid, _ in ordered if pid in failed_pairs)
        lines.append(f"Runs failed at {names}; that evidence is not "
                     "clean until those failures are understood.")
    not_made_pairs = {f["pair"] for f in table["not_made"]}
    if not_made_pairs:
        names = ", ".join(_pair_name(pid, table) for pid, _ in ordered
                          if pid in not_made_pairs)
        lines.append(f"Runs were not made at {names} (ComfyUI stayed busy), so "
                     "the evidence from there is incomplete — a run that never "
                     "ran is not a failure.")
    for ask in suite.ASKS:
        s = (small["asks"].get(ask.id) or {}).get("draw_quality") or {}
        b = (big["asks"].get(ask.id) or {}).get("draw_quality") or {}
        if s.get("draw_contrast") is None or b.get("draw_contrast") is None:
            continue
        lines.append(
            f"{ask.label}: at draw size, the {big_name} picture carries "
            f"contrast {_num(b.get('draw_contrast'))} and detail {_num(b.get('draw_detail'))}, "
            f"against {_num(s.get('draw_contrast'))} and {_num(s.get('draw_detail'))} for "
            f"{small_name}; the finish keeps {_pct(b.get('contrast_kept'))} of the made "
            f"picture's contrast at {big_name}, {_pct(s.get('contrast_kept'))} at {small_name}.")
    tile_small = (small["asks"].get("tile") or {}).get("seam") or {}
    tile_big = (big["asks"].get("tile") or {}).get("seam") or {}
    if tile_small.get("worst") is not None and tile_big.get("worst") is not None:
        lines.append(
            f"Seam at draw size: worst {_num(tile_small['worst'], 2)} at {small_name}, "
            f"worst {_num(tile_big['worst'], 2)} at {big_name} (about 1 is invisible; "
            "over 2.5 it shows).")
    small_sec, big_sec = _slowest(small), _slowest(big)
    if isinstance(small_sec, (int, float)) and isinstance(big_sec, (int, float)) and small_sec:
        lines.append(f"Cost: the slowest ask's median run is {_num(small_sec)} s at "
                     f"{small_name} and {_num(big_sec)} s at {big_name} — "
                     f"about {big_sec / small_sec:.1f}× the time for the bigger pair.")
    return lines


def render_text(batch: dict | None) -> str:
    if not batch:
        return ("No size batch has been recorded on this machine yet. "
                "Run `dd sizes` when the card is idle.")
    table = rows(batch)
    lines = [f"Size batch {table['batch']} — {str(table['at'])[:10]}"
             + (f" on {table['machine']}" if table.get("machine") else "")
             + (f" (profile {table['profile']})" if table.get("profile") else "")
             + f", seeds {', '.join(str(s) for s in table['seeds'])}",
             "The question (Q34): the default draw/make sizes for a game with no style pack.",
             "Pairs tested: " + ", ".join(
                 f"{e['draw']}/{e['make']}" for e in table["pairs"].values()) + ".",
             "",
             "Failures first"]
    if table["failures"]:
        for f in table["failures"]:
            why = "; ".join(f["problems"]) or f["verdict"]
            lines.append(f"  {_pair_name(f['pair'], table)} {f['ask']} seed {f['seed']}: {why}")
    else:
        lines.append("  No run failed at either pair.")
    if table["not_made"]:
        lines += ["", "Not made"]
        for f in table["not_made"]:
            why = "; ".join(f["problems"]) or f["verdict"]
            lines.append(f"  {_pair_name(f['pair'], table)} {f['ask']} seed {f['seed']}: {why}")
    lines += ["", "Draw-size quality (what survives at the size the game draws)"]
    for ask in suite.ASKS:
        cells = []
        for pid, entry in table["pairs"].items():
            scores = entry["asks"].get(ask.id)
            if scores is None:
                continue
            q = scores.get("draw_quality") or {}
            cell = (f"{_pair_name(pid, table)}: keeps {_pct(q.get('contrast_kept'))} of the made "
                    f"picture's contrast; at draw size, contrast {_num(q.get('draw_contrast'))}, "
                    f"detail {_num(q.get('draw_detail'))}")
            seam = scores.get("seam") or {}
            if seam.get("worst") is not None:
                cell += f"; seam worst {_num(seam['worst'], 2)}"
            cells.append(cell)
        if cells:
            lines.append(f"  {ask.id:<7} " + "  |  ".join(cells))
    lines += ["", "Cost"]
    for pid, entry in table["pairs"].items():
        asks = entry["asks"]
        medians = [a.get("median_seconds") for a in asks.values()]
        medians = [m for m in medians if isinstance(m, (int, float))]
        peaks = [a.get("peak_vram_mib") for a in asks.values()]
        peaks = [p for p in peaks if isinstance(p, (int, float))]
        lines.append(f"  {_pair_name(pid, table)}: slowest ask's median "
                     f"{_num(max(medians) if medians else None)} s a run; "
                     f"peak {_mib(max(peaks) if peaks else None)}")
    lines += ["", "What the data supports so far"]
    lines += [f"  {line}" for line in _support_lines(table)]
    lines.append("The defaults in DepthDriver stay 128/256 until a separate decision "
                 "lands — this report is evidence for that decision, not the decision itself.")
    return "\n".join(lines)
