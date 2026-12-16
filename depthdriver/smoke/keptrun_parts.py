"""The kept-run read's artefact resolution (keptrun.py, issue #2037):
turning a ledger entry's kept-file references into locations in the
store, finding kept files no reference names, and reading the filled
workflow graph out of a request record. Split out of keptrun.py along
its natural seam, the way the smoke case catalogue was split."""
from __future__ import annotations

from pathlib import Path

from depthdriver import REPO_DIR

from . import artifacts as artifacts_mod


def _resolve_ref(ref: dict, ledger_file: Path | None) -> dict:
    """One kept-file reference with its location resolved from the store:
    the absolute path when the file is still there, a gap when it is not."""
    path = artifacts_mod.locate(ref, ledger_file)
    out = {"name": ref.get("name"), "kind": ref.get("kind"),
           "slot": ref.get("slot"), "ref": ref.get("path"),
           "path": str(path) if path else None, "exists": path is not None}
    if ref.get("role"):
        out["role"] = ref["role"]
    return out


def _is_card(ref: dict) -> bool:
    """Whether a kept input was the card: its role says so in plain words
    ("The test card"), or the fixture name is the card at any drawn size
    (card, card512, card1024 — the runner's own naming, see _fixture_role)."""
    role = str(ref.get("role") or "").lower()
    name = str(ref.get("name") or "").lower()
    return "card" in role or Path(name).stem.startswith("card")


def _scan_store(case_id: str, referenced: set[str], ledger_file: Path | None) -> list[dict]:
    """Kept files on disk in any of the case's slots that no reference in
    the entry names — kept runs living in a location the freshest entry
    has moved past. Each is reported with the slot it was found in."""
    base = artifacts_mod.root(ledger_file) / artifacts_mod.case_key(case_id)
    found: list[dict] = []
    if not base.is_dir():
        return found
    for slot in artifacts_mod.SLOTS:
        folder = base / slot
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            ref_path = f"{artifacts_mod.ROOT_NAME}/{base.name}/{slot}/{path.name}"
            if ref_path in referenced:
                continue
            found.append({"name": path.name, "kind": artifacts_mod.kind_of(path.name),
                          "slot": slot, "ref": ref_path, "path": str(path),
                          "exists": True, "referenced": False})
    return found


def _graph(request: dict | None, label: str, gaps: list[str]) -> dict | None:
    """The filled workflow graph as the request record carries it: what
    was sent, verbatim, plus where the saved workflow file it was filled
    from lives. A run recorded before request recording carries no graph
    to show — that absence is a gap, not a reconstruction."""
    if not isinstance(request, dict) or not request:
        gaps.append(f"graph ({label}): no request was recorded for this run — "
                    "it predates request recording, so the filled graph cannot be shown")
        return None
    out: dict = {"run": label, "request": request}
    wid = request.get("workflow")
    if wid:
        from depthdriver.core import catalog as catalog_mod

        row = catalog_mod.workflow(wid) or {}
        rel = row.get("file")
        if rel:
            path = REPO_DIR / "workflows" / str(rel)
            out["workflow_file"] = str(path)
            out["workflow_file_exists"] = path.is_file()
            if not path.is_file():
                gaps.append(f"graph ({label}): the saved workflow file {rel} "
                            "is not in this checkout")
        else:
            gaps.append(f"graph ({label}): workflow {wid} has no saved file "
                        "in the catalog yet")
    return out


