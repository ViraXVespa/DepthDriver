"""Catalog peaks next to this machine's smoke-measured peaks.

The catalog (workflows/catalog.yaml) is the one place a setup's peak lives,
but nothing writes a measurement into it — a person copies the number, and
before this report the number sat in prose run notes until someone did.
`dd smoke --vram` is the landing step: for every workflow it prints what
the catalog says and what this machine's smoke runs measured (the ledger's
entry for that workflow's case), and flags where they differ, so promoting
a measurement is a deliberate one-line catalog edit. Read-only: it never
writes the catalog or the ledger.
"""
from __future__ import annotations


def rows(catalog_rows: list[dict], ledger_doc: dict) -> list[dict]:
    """One row per catalog workflow: the catalog's number (and whether it is
    measured or still an estimate) next to the latest smoke measurement."""
    cases = (ledger_doc or {}).get("cases") or {}
    out: list[dict] = []
    for w in catalog_rows:
        entry = cases.get(f"workflow:{w['id']}") or {}
        measured = entry.get("vram_mib")
        if w.get("vram_mib") is not None:
            catalog, kind = w["vram_mib"], "measured"
        elif w.get("vram_est_mib") is not None:
            catalog, kind = w["vram_est_mib"], "estimate"
        else:
            catalog, kind = None, None
        out.append({
            "id": w["id"],
            "catalog_mib": catalog,
            "catalog_kind": kind,
            "measured_mib": measured,
            "measured_at": (entry.get("at") or "")[:10] if measured is not None else None,
            "machine": entry.get("machine") if measured is not None else None,
            "differs": measured is not None and measured != catalog,
        })
    return out


def render_text(report_rows: list[dict]) -> str:
    lines = ["VRAM peaks: the catalog next to what this machine's smoke runs measured", ""]
    width = max((len(r["id"]) for r in report_rows), default=0)
    for r in report_rows:
        if r["catalog_mib"] is None:
            cat = "catalog: no number yet"
        else:
            cat = f"catalog: {r['catalog_mib']:,} MiB ({r['catalog_kind']})"
        if r["measured_mib"] is None:
            got = "smoke: not measured on this machine"
        else:
            got = f"smoke: {r['measured_mib']:,} MiB"
            if r["measured_at"]:
                got += f" on {r['measured_at']}"
        flag = "  <- differs" if r["differs"] else ""
        lines.append(f"  {r['id']:<{width}}  {cat:<34}  {got}{flag}")
    lines += ["",
              "A difference is a candidate catalog edit, made by hand in workflows/catalog.yaml —",
              "this report never writes it. Action cases are left out: they exercise several",
              "workflows, so their peak cannot be credited to one setup."]
    return "\n".join(lines)
