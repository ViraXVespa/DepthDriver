"""Split out of smoke/cases.py (issue #961): the command cases — the builder that derives a case from a command declaration (export-dataset)."""
from __future__ import annotations

from pathlib import Path

from depthdriver.smoke import judgeid
from depthdriver.smoke.casecore import Case, _file_hash, _hash

def _game_rel(raw: object, key: str) -> str:
    """A path the command case plants inside the scratch game. Absolute
    paths and `..` are refused: the runner writes the file under the
    game root, and a path that climbs out would not be the plant the
    declaration names."""
    text = str(raw or "")
    path = Path(text)
    if not text or path.is_absolute() or ".." in path.parts:
        raise ValueError(
            f"smoke command case: {key} must name a file inside the scratch game, not {text!r}")
    return path.as_posix()


def _command_case(decl: dict) -> Case:
    """One declared command case. The footing covers export-dataset: a
    scratch game with one approved picture and one rejected picture, the
    dataset written in-process, the manifest judged for its accounting
    (issue #1080). Another command needs its plant and judge settled
    before a declaration of it is accepted — the op-case rule."""
    from depthdriver.data import dataset as dataset_mod

    command = str(decl.get("command") or "")
    if command != "export-dataset":
        raise ValueError(
            "smoke command case: the command-case footing covers export-dataset, "
            f"not {command!r} — a case for another command needs its planted "
            "material and judge settled first")
    for key in ("type", "subject", "name"):
        if not str(decl.get(key) or "").strip():
            raise ValueError(f"smoke command case: export-dataset names {key} (in smoke.yaml)")
    approved = _game_rel(decl.get("approved"), "approved")
    rejected = _game_rel(decl.get("rejected"), "rejected")
    if approved == rejected:
        raise ValueError("smoke command case: the approved and rejected pictures must be different files")
    resolution = int(decl.get("resolution") or 512)
    no_trigger = bool(decl.get("no_trigger", True))
    dataset_name = str(decl.get("dataset") or "smoke")
    expect = {"schema": dataset_mod.DATASET_SCHEMA, "entries": 1, "excluded": 1,
              "approved": approved, "rejected": rejected,
              "rejected_reason": "rejected in review", "quiet": []}
    run = {"command": command, "type": str(decl["type"]), "subject": str(decl["subject"]),
           "name": str(decl["name"]), "approved": approved, "rejected": rejected,
           "resolution": resolution, "no_trigger": no_trigger, "dataset": dataset_name,
           "expect": expect}
    # The exporter's own file, the brick-file analog: editing dataset.py
    # re-proves the case. The hash is of the file's bytes, a fact about
    # the checkout, never a machine path.
    dataset_part = {"schema": dataset_mod.DATASET_SCHEMA,
                    "file": _file_hash(Path(dataset_mod.__file__))}
    payload = {"decl": {k: v for k, v in decl.items() if k != "skip"},
               "run": run, "dataset": dataset_part, "judge": judgeid.part("dataset")}
    return Case(id=f"command:{command}", kind="command",
                label="export-dataset (data command)", workflows=(), models=(),
                judge="dataset", color=False, run=run,
                skip=(str(decl["skip"]) if decl.get("skip") else None),
                fingerprint=_hash(payload), parts=payload,
                scenario=("A scratch game with one approved picture and one rejected "
                          "picture: the dataset holds the approved picture, names the "
                          "rejected one with its reason, and every left-out row has a "
                          "reason. The manifest is schema dd.dataset/1."),
                purpose=("Proves export-dataset accounts for a scratch game's pictures: "
                         "approved ones go in, and the rest are named with a reason."))
