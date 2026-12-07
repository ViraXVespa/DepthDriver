"""Smoke cases: derived from the catalogs, with hand declarations on top.

Derivation is the point — a workflow someone saves tomorrow gets a case
without anyone registering it, and the coverage report can name everything
that has no case. What derivation cannot know lives in
depthdriver/catalog/smoke.yaml (see that file's header): per-workflow size
overrides and skips, and the action cases.

A case's fingerprint covers the workflow file's bytes, its catalog row and
the case's own definition, so a case goes stale exactly when what it tests
changed — never merely because time passed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from depthdriver import PKG_DIR, shared, yamlio
from depthdriver.core import catalog

DECL_FILE = PKG_DIR / "catalog" / "smoke.yaml"
SEED = 4242

# The judge each workflow kind gets, and the run driver kind that fills it.
_KIND_JUDGE = {"still": "picture", "multi-ref-still": "picture", "edit": "picture",
               "inpaint": "picture", "denoise": "picture", "tile": "tile",
               "wang-tile": "picture", "frames": "guide", "mesh": "mesh",
               "refine": "mesh", "review": "review", "audio": "audio", "video": "video"}

# The prompt a review case asks with: a question the test card answers plainly.
REVIEW_ASK = ("Look at this picture and answer in one short sentence: "
              "which shapes and colours does it show?")


@dataclass
class Case:
    id: str                      # workflow:<id> or action:<name>
    kind: str                    # "workflow" | "action"
    label: str
    workflows: tuple[str, ...]   # catalog workflow ids the case exercises
    models: tuple[str, ...]      # weight files the case loads
    judge: str                   # a key of verdicts.JUDGES ("video" = existence only, unjudged)
    color: bool = True           # colour expected in the output (the saturation floor applies)
    skip: str | None = None      # declared untested, with the reason coverage shows
    run: dict = field(default_factory=dict)
    base: str | None = None      # the base model/checkpoint among `models`, when one is known
                                 # (the catalog lists it first); the scheduler groups on it
    fingerprint: str = ""

    def describe(self) -> str:
        return self.label


def declarations() -> dict:
    if not DECL_FILE.is_file():
        return {"workflows": {}, "actions": []}
    doc = yamlio.load(DECL_FILE) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"{DECL_FILE.name}: the smoke declarations must be a mapping")
    return {"workflows": dict(doc.get("workflows") or {}), "actions": list(doc.get("actions") or [])}


def _hash(payload: object) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _file_hash(path: Path | None) -> str:
    if path is None or not path.is_file():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _run_size(w: dict, decl: dict) -> tuple[int, int] | None:
    """The smallest sane run size that does not change what is being tested:
    a declared size wins; a model with a native pool runs at its pool (running
    SDXL at 512 would test a size it was never made for); anything else that
    takes a size runs at 512. Workflows without size inputs get None."""
    inputs = {i[3:] for i in w.get("inputs") or []}
    if not {"width", "height"} <= inputs:
        return None
    if decl.get("size"):
        return (int(decl["size"][0]), int(decl["size"][1]))
    native = w.get("native_px")
    if native:
        side = min(int(native), 1024)
        return (side, side)
    return (512, 512)


def _workflow_case(w: dict, decl: dict) -> Case:
    kind = w["kind"]
    inputs = {i[3:] for i in w.get("inputs") or []}
    # Which fixture pictures the run feeds, by kind: a still is text-only (its
    # base rigging); an edit works on the card; a multi-view mesh gets a view
    # per slot it declares; a refine also gets the fixture mesh to refine.
    pictures: list[str] = []
    if kind in ("edit", "denoise", "review"):
        pictures = ["card"]
    elif kind == "inpaint":
        pictures = ["card"]
    elif kind == "frames":
        pictures = ["guide"]
    elif kind == "wang-tile":
        pictures = ["card", "card"]
    elif kind == "mesh":
        pictures = ["silhouette"] * (4 if "image4" in inputs else 1)
    elif kind == "refine":
        pictures = ["silhouette"]
    run = {"driver_kind": kind, "workflow": w["id"], "size": _run_size(w, decl),
           "pictures": pictures, "mask": "mask" if "mask" in inputs and kind in ("inpaint", "wang-tile") else None,
           "mesh": "mesh" if kind == "refine" else None,
           "prompt": REVIEW_ASK if kind == "review" else None,
           "seconds": 2.0 if kind == "audio" else None}
    payload = {"file": _file_hash(shared("workflows") / w["file"]) if w.get("file") else "missing",
               "row": {k: w.get(k) for k in ("id", "kind", "file", "inputs", "models", "native_px")},
               "run": run, "decl": decl}
    files = tuple((w.get("models") or {}).get("files") or [])
    return Case(id=f"workflow:{w['id']}", kind="workflow", label=w["label"],
                workflows=(w["id"],), models=files, base=files[0] if files else None,
                judge=_KIND_JUDGE.get(kind, "picture"), skip=(decl.get("skip") or None),
                run=run, fingerprint=_hash(payload))


def _action_case(decl: dict) -> Case:
    action = str(decl["action"])
    spec = catalog.actions().get(action) or {}
    # The workflows the action's kind can pick: coverage by family, so the case
    # names the models its runs may load (the pick depends on the profile).
    kind = spec.get("workflow_kind")
    workflows = tuple(w["id"] for w in catalog.workflows() if kind and w["kind"] == kind and w.get("file"))
    models = tuple(sorted({f for w in catalog.workflows() if w["id"] in workflows
                           for f in (w.get("models") or {}).get("files") or []}))
    judge = {"tile": "tile", "wang": "wang", "body": "mesh", "smooth": "mesh"}.get(action, "picture")
    run = {"action": action, "type": str(decl["type"]), "step": str(decl["step"]),
           "args": dict(decl.get("args") or {}), "data": dict(decl.get("data") or {}),
           "setup": list(decl.get("setup") or [])}
    # The base model is known only when the action's whole family shares one
    # (tile, wang); a family spanning several bases (generate, body) leaves it
    # unknown rather than guessed — the scheduler groups on what is known.
    bases = {(catalog.workflow(wid).get("models") or {}).get("files", [None])[0]
             for wid in workflows if catalog.workflow(wid)}
    return Case(id=f"action:{action}", kind="action",
                label=f"{spec.get('label', action)} (studio action)", workflows=workflows,
                models=models, base=bases.pop() if len(bases) == 1 else None,
                judge=judge, run=run,
                fingerprint=_hash({"decl": decl, "workflows": workflows, "models": models}))


def derive_cases() -> list[Case]:
    """Every smoke case: one per saved workflow, plus the declared action cases.
    A workflow with no saved file gets no case — coverage reports it as missing."""
    decls = declarations()
    out: list[Case] = []
    for w in catalog.workflows():
        if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
            continue
        out.append(_workflow_case(w, dict(decls["workflows"].get(w["id"]) or {})))
    for decl in decls["actions"]:
        out.append(_action_case(decl))
    return out


def case_by_id(cases: list[Case], name: str) -> Case | None:
    """A case by its full id, or by the bare workflow id / action name."""
    for case in cases:
        if case.id == name or case.id.split(":", 1)[1] == name:
            return case
    return None
