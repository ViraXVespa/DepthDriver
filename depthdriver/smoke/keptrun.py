"""``dd smoke kept-run <case>``: one read of a case's kept runs (issue #2037).

Diagnosis used to assemble this by hand — the studio-payload packet from
one place, the kept outputs from the store, the card the run was fed from
its inputs, the filled workflow graph from the request record — with the
artefacts' locations carried in a person's memory or an issue comment
(the Dec 8 runs' artefacts "live only in the laptop store", recorded
nowhere but a comment). This read assembles all of it in one place:

- **packet** — the run's ledger record as the studio payload carries it
  (when, verdict, measurements, the review and the packet it was sent);
- **outputs** — the kept outputs of the latest run and, while one is
  kept, of the failing run;
- **card** — the kept inputs the run was fed, the card first among them;
- **graph** — what was actually asked: the request record captured at
  send time (the filled workflow's prompt, seed, size and settings) and
  the saved workflow file that graph was filled from.

Every artefact location is resolved from the store — the ledger's
references, checked against the files beside the ledger through
smoke/artifacts.py — never from memory. An artefact the record names
but the store no longer holds, and a section a run never recorded, are
named as gaps in the read, never silently skipped: a diagnosis built on
a missing card that nobody mentioned is worse than no diagnosis.

Kept files can also sit in the store under a slot the freshest entry no
longer references (a failing run's outputs outlive the run that replaced
the latest), so the read scans every slot of the case's store folder and
reports files it finds there that no reference names — a case's kept
runs may live in more than one location, and the read covers them all.

Read-only, no GPU, no generation — the same posture as --why.
"""
from __future__ import annotations

import json
from pathlib import Path

from depthdriver import REPO_DIR

from . import artifacts as artifacts_mod
from . import cases as cases_mod
from . import ledger as ledger_mod

# The entry fields that carry kept-file references, in report order:
# (field, plain-words name for the run they belong to).
_REF_FIELDS = (("artifacts", "latest run"), ("fail_artifacts", "kept failing run"))
_INPUT_FIELDS = (("inputs", "latest run"), ("fail_inputs", "kept failing run"))


from . import keptrun_parts as _parts
from .keptrun_render import render

def assemble(name: str, doc: dict | None = None, all_cases: list | None = None,
             *, ledger_file: Path | None = None) -> tuple[dict, bool]:
    """Assemble one case's kept runs into a single report dict (see
    render). Returns (report, whether the name resolved to a case or a
    ledger entry). `ledger_file` names the ledger the kept store sits
    beside; it defaults to this machine's ledger, the way the other
    smoke reads find theirs."""
    doc = doc if doc is not None else ledger_mod.load(ledger_file)
    all_cases = all_cases if all_cases is not None else cases_mod.derive_cases()
    entries = doc.get("cases") or {}
    case = cases_mod.case_by_id(all_cases, name)
    if case is None:
        entry = entries.get(name)
        if entry is None:
            entry = next((e for cid, e in entries.items()
                          if cid.split(":", 1)[-1] == name), None)
            case_id = next((cid for cid in entries if cid.split(":", 1)[-1] == name), name)
        else:
            case_id = name
        if entry is None:
            known = ", ".join(c.id for c in all_cases)
            return ({"name": name, "found": False,
                     "text_hint": f"No smoke case matches '{name}'. Cases are: {known}"}, False)
        # A case that no longer exists: its kept runs are still in the
        # store, and they are exactly what a diagnosis of it needs.
        case_id = case_id
        label = None
    else:
        case_id, label = case.id, case.label
        entry = entries.get(case_id)
    report: dict = {"name": name, "found": True, "case": case_id, "label": label,
                    "gaps": [], "packet": None, "outputs": [], "card": [],
                    "inputs": [], "graph": [], "unreferenced": []}
    gaps: list[str] = report["gaps"]
    if entry is None:
        gaps.append("packet: this case has never run — there is no kept run to read")
        report["unreferenced"] = _parts._scan_store(case_id, set(), ledger_file)
        if report["unreferenced"]:
            gaps.append("the store holds kept files for this case but the ledger "
                        "holds no run that references them")
        return report, True

    referenced: set[str] = set()

    # -- packet: the run's record, as the studio payload carries it ----
    packet: dict = {"at": entry.get("at"), "verdict": entry.get("verdict"),
                    "fingerprint": entry.get("fingerprint")}
    for key in ("by", "machine", "profile", "seconds", "vram_mib", "measurements",
                "notes", "server"):
        if entry.get(key) is not None:
            packet[key] = entry[key]
    review = entry.get("review")
    if isinstance(review, dict):
        packet["review"] = {k: review[k] for k in
                            ("at", "outcome", "explanation", "answers", "packet_prompt")
                            if review.get(k) is not None}
        sheet = review.get("packet_sheet")
        if isinstance(sheet, dict):
            if sheet.get("path"):
                referenced.add(str(sheet["path"]))
            resolved = _parts._resolve_ref(sheet, ledger_file)
            packet["review"]["packet_sheet"] = resolved
            if not resolved["exists"]:
                gaps.append(f"packet: the review's packet picture {sheet.get('path')} "
                            "is named in the record but is not in the store")
    elif entry.get("review_error"):
        packet["review_error"] = entry["review_error"]
    report["packet"] = packet

    def collect(field: str) -> list[dict]:
        out = []
        for ref in entry.get(field) or []:
            if isinstance(ref, dict) and ref.get("path"):
                referenced.add(str(ref["path"]))
                out.append(_parts._resolve_ref(ref, ledger_file))
        return out

    # -- outputs: the kept outputs of both kept runs --------------------
    for field, run_label in _REF_FIELDS:
        for item in collect(field):
            item["run"] = run_label
            report["outputs"].append(item)
            if not item["exists"]:
                gaps.append(f"outputs ({run_label}): {item['ref']} is named in the "
                            "record but is not in the store")
    if not report["outputs"]:
        gaps.append("outputs: no kept outputs are recorded for this case — the run "
                    "produced none, or it predates output keeping")

    # -- card: what the run was fed, the card among it ------------------
    for field, run_label in _INPUT_FIELDS:
        if field not in entry:
            continue
        for item in collect(field):
            item["run"] = run_label
            report["inputs"].append(item)
            if not item["exists"]:
                gaps.append(f"card ({run_label}): {item['ref']} is named in the "
                            "record but is not in the store")
    report["card"] = [i for i in report["inputs"] if _parts._is_card(i)]
    if "inputs" not in entry and "fail_inputs" not in entry:
        gaps.append("card: no inputs were recorded for this run — it predates "
                    "input recording, so the card it was fed cannot be shown")
    elif not report["card"]:
        gaps.append("card: none of this run's kept inputs is the card — the run "
                    "was fed no card, or its card was not kept")

    # -- graph: the filled workflow, from the request records -----------
    graph = _parts._graph(entry.get("request"), "latest run", gaps)
    if graph:
        report["graph"].append(graph)
    if entry.get("fail_request"):
        graph = _parts._graph(entry["fail_request"], "kept failing run", gaps)
        if graph:
            report["graph"].append(graph)

    # -- kept files in other locations, named by no reference -----------
    report["unreferenced"] = _parts._scan_store(case_id, referenced, ledger_file)
    return report, True




def explain(name: str, doc: dict | None = None, all_cases: list | None = None,
            *, ledger_file: Path | None = None) -> tuple[str, bool]:
    """The kept-run read for one case name: (the plain-words assembly,
    whether the name resolved to anything)."""
    report, ok = assemble(name, doc, all_cases, ledger_file=ledger_file)
    return render(report), ok
