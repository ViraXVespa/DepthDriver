"""The benchmark report: a batch read as scores, hardware-profile fits and
mark candidates — the same rows the CLI prints, the studio page shows and
the MCP bench_report tool returns.

The fits and candidates are the results' feed into the hardware profiles
and the Working / Broken marks, and they are deliberately read-only: the
report never writes the catalog, a profile, or a game's marks (marks live
in a game's own store, and benchmarks run in a scratch game). Promoting a
measured peak into the catalog stays a deliberate one-line edit, the way
`dd smoke --vram` leaves it.
"""
from __future__ import annotations

from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles


def fit_for(peak_mib: int | None) -> dict | None:
    """The smallest shipped hardware profile whose card holds a measured
    peak: {id, label, vram_gb} — or {id: None, ...} when no shipped profile
    fits. None when there is no measurement to fit."""
    if peak_mib is None:
        return None
    for p in profiles.generic().values():
        if int(p["vram_gb"]) * 1024 >= peak_mib:
            return {"id": p["id"], "label": p["label"], "vram_gb": p["vram_gb"]}
    return {"id": None, "label": "no shipped profile fits", "vram_gb": None}


def candidate_for(make_scores: dict | None) -> str | None:
    """The mark candidate a setup's make task earns: every judged run
    failed -> a Broken candidate; every judged run passed -> a Working
    candidate; anything mixed (or unjudged) names no candidate."""
    if not make_scores or not make_scores.get("judged"):
        return None
    if make_scores.get("accuracy") == 0.0:
        return "Broken"
    if make_scores.get("accuracy") == 1.0:
        return "Working"
    return None


def rows(batch: dict) -> list[dict]:
    """One row per setup in the batch: its task scores, its catalog peak,
    the profile its measured peak fits, and its mark candidate.

    No batch (the store is empty, so latest() is None) is no rows. The
    MCP bench_report tool asks for rows of that None."""
    if not isinstance(batch, dict):
        return []
    out: list[dict] = []
    for setup_id, tasks in (batch.get("setups") or {}).items():
        row = catalog.workflow(setup_id) or {}
        make = (tasks.get("make") or {}).get("scores") or {}
        peak = make.get("peak_vram_mib")
        out.append({
            "id": setup_id,
            "label": row.get("label", setup_id),
            "kind": row.get("kind"),
            "tasks": {name: (t or {}).get("scores") or {} for name, t in tasks.items()},
            "catalog_mib": row.get("vram_mib"),
            "catalog_est_mib": row.get("vram_est_mib") if row.get("vram_mib") is None else None,
            "fit": fit_for(peak),
            "candidate": candidate_for(make),
        })
    return out


def _pct(value) -> str:
    return "—" if value is None else f"{value:.0%}"


def _num(value, unit="") -> str:
    return "—" if value is None else f"{value:,}{unit}"


def render_text(batch: dict) -> str:
    lines = [f"Benchmark batch {batch.get('id')} — {batch.get('at', '')[:10]}"
             f" on {batch.get('machine', 'this machine')}"
             f" (profile {batch.get('profile') or 'unknown'}, seeds "
             f"{', '.join(str(s) for s in batch.get('seeds') or [])})", ""]
    for r in rows(batch):
        make = r["tasks"].get("make") or {}
        head = (f"  {r['id']:<22} accuracy {_pct(make.get('accuracy'))}"
                f"  median {_num(make.get('median_seconds'), ' s')}"
                f"  peak {_num(make.get('peak_vram_mib'), ' MiB')}")
        cons = (make.get("consistency") or {}).get("off_palette_worst")
        if cons is not None:
            head += f"  consistency (worst off-palette) {cons:.0%}"
        lines.append(head)
        style = r["tasks"].get("style") or {}
        if style:
            lines.append(f"  {'':<22} style: accuracy {_pct(style.get('accuracy'))}"
                         f"  adherence {_pct(style.get('adherence'))}")
        tune = r["tasks"].get("tune") or {}
        if tune:
            got = (f"{tune['turns']} turn(s) to approval" if tune.get("turns") is not None
                   else f"no approval ({tune.get('status')})")
            lines.append(f"  {'':<22} tune: {got}")
        cat = (f"catalog {_num(r['catalog_mib'], ' MiB')}" if r["catalog_mib"] is not None
               else f"catalog estimate {_num(r['catalog_est_mib'], ' MiB')}" if r["catalog_est_mib"] is not None
               else "catalog: no number yet")
        fit = r["fit"]
        fit_words = (f"fits the {fit['label']} profile" if fit and fit.get("id")
                     else "no shipped profile fits its measured peak" if fit
                     else "no measured peak to fit")
        cand = f"  Mark candidate: {r['candidate']}." if r["candidate"] else ""
        lines.append(f"  {'':<22} {cat}; {fit_words}.{cand}")
    lines += ["",
              "Fits and candidates are read-only: promoting a measured peak into the catalog",
              "stays a deliberate edit in workflows/catalog.yaml, and a mark candidate is",
              "applied by a person where marks live (the Build page) — a benchmark runs in a",
              "scratch game and never writes a game's marks."]
    return "\n".join(lines)
