"""Smoke cases: derived from the catalogs, with hand declarations on top.

Derivation is the point — a workflow someone saves tomorrow gets a case
without anyone registering it, and the coverage report can name everything
that has no case. What derivation cannot know lives in
depthdriver/catalog/smoke.yaml (see that file's header): per-workflow size
overrides and skips, and the action cases.

A case's fingerprint covers the workflow file's bytes, its catalog row,
the fixture material it feeds and the case's own definition, so a case
goes stale exactly when what it tests changed — never merely because
time passed. It also covers the judge that reads the result (see
smoke/judgeid.py): a verdict is a fact about the run and the judge
alike, so a judge change stales the cases that judge reads and their
verdicts are re-proved under the judge as it now stands (issue #717). An action case's fingerprint covers more of what its run
runs through: its action's catalog row (the run-relevant subset), the
recipe and type template the scratch subject is built from, and the
bytes of any workflow file it feeds.

Case identity: a workflow case is `workflow:<id>`; an action's own case is
`action:<name>`. An action may carry further cases on other types and steps
— territory cases, declared after the action's own in smoke.yaml — and a
territory case's id names its territory: `action:<name>@<type>/<step>`.
The action's own case keeps the plain id however many territory cases
follow, so a ledger entry recorded under any existing id keeps meaning
what it meant; territory cases get entries of their own.

A third kind names a programmatic op the workflows and actions never
reach — the layout bricks behind the `layout-rules` op and their
marching-squares companion, which no saved workflow or studio action
exercises, so derivation from those catalogs could never case them. An
op case is declared in smoke.yaml's `ops:` list and its id names the op:
`op:<op-id>`. A declaration that runs the op on one named thing carries
that name as the same `@` qualifier territory cases use —
`op:layout-rules@<brick>` — since the cases under one op must not share
an id (the ledger keys entries by id, and derivation refuses a
duplicate). An op case's fingerprint covers its declaration, the op's
registry row (its settings' names, kinds, defaults and choices), the
brick's own files when it runs one, and its run record — the planted
grid, the expected grid and the recorded seed — so the case goes stale
exactly when what it tests changed, the same rule as the other kinds.

A fourth kind names a data command no workflow, action or op reaches.
`dd data export-dataset` is declared in smoke.yaml's `commands:` list
and its id is `command:export-dataset` (issue #1080). The case plants
one approved picture and one rejected picture on the scratch game; its
fingerprint covers the declaration, the resolved run (the planted
paths and the accounting the judge expects), the dataset module's
bytes and the judge that reads the manifest.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from depthdriver import PKG_DIR, shared, yamlio
from depthdriver import shipcatalog as catalog
from depthdriver.smoke import expects, fixtures, judgeid
from depthdriver.smoke.actioncase import _action_case
from depthdriver.smoke.caseasks import (FRAMES_COUNT, SEGMENT_PROMPT, _KIND_ASK,
                                        _KIND_JUDGE, _WORKFLOW_ASK,
                                        _WORKFLOW_JUDGE, _WORKFLOW_SECONDS,
                                        _card_fixture)
from depthdriver.smoke.casecore import (DECL_FILE, SEED, Case, _FixtureMaterial,
                                        _file_hash, _fixture_hashes, _hash,
                                        declarations)
from depthdriver.smoke.caseprompts import (CARD_SIZED_EDITS, EDIT_PROMPT,
                                           INPAINT_PROMPT, KREA_REF_PROMPT,
                                           REPAINT_EDITS, REPAINT_NEGATIVE,
                                           REPAINT_PROMPT, REVIEW_ASK,
                                           STILL_NEGATIVE, STILL_PROMPT,
                                           TILE_PROMPT, WANG_PROMPT)
from depthdriver.smoke.caseprompts_media import (AUDIO_PROMPT, FRAMES_STRIP_PROMPT,
                                                 GUIDE_REDRAW_PROMPT,
                                                 MUSIC_PROMPT, MULTI_REF_PROMPT,
                                                 SD_REFERENCE_NEGATIVE,
                                                 SD_REFERENCE_PROMPT,
                                                 SD_REFERENCE_STILLS,
                                                 VIDEO_PROMPT,
                                                 ZIMAGE_CONTROL_PROMPT)
from depthdriver.smoke.casepurposes_action import _ACTION_PURPOSE
from depthdriver.smoke.casepurposes_territory import _TERRITORY_PURPOSE
from depthdriver.smoke.casepurposes_workflow import _WORKFLOW_PURPOSE
from depthdriver.smoke.casescenarios import (GENERIC_SCENARIO, _CLAY_VIEWS_NOTE,
                                             _REPAINT_SCENARIO,
                                             _REPAINT_STEERED_SCENARIO,
                                             _scenario_part)
from depthdriver.smoke.casescenarios_kind import _KIND_SCENARIO
from depthdriver.smoke.casescenarios_workflow import _WORKFLOW_SCENARIO
from depthdriver.smoke.casescenarios_action import _ACTION_SCENARIO
from depthdriver.smoke.casescenarios_territory import _TERRITORY_SCENARIO
from depthdriver.smoke.commandcase import _command_case, _game_rel
from depthdriver.smoke.opcase import _OP_PURPOSE, _OP_SCENARIO, _op_case
from depthdriver.smoke.proofdivision import (_CONTENT_AXES, _CONTENT_JUDGES,
                                             _MESH_REVIEW_AXES, _QUALITY_RESIDUE,
                                             _REFERENCE_AXIS, _RESIDUE,
                                             _SOUND_REVIEW_AXES,
                                             _VIDEO_REVIEW_AXES, _feeds_reference,
                                             proof_division)
from depthdriver.smoke.workflowcase import _run_size, _workflow_case


def derive_cases() -> list[Case]:
    """Every smoke case: one per saved workflow, plus the declared action cases.
    A workflow with no saved file gets no case — coverage reports it as missing.

    Action declarations derive in file order: the first declaration for an
    action is the action's own case (`action:<name>`); each later one is a
    territory case (`action:<name>@<type>/<step>`). Op declarations derive
    after them, in file order. Command declarations derive last, in file
    order. Two cases may never
    share an id — the ledger keys its entries by id, so a shared id would
    have two cases reading each other's runs as their own. A collision is
    refused here, in plain words, rather than corrupting the record."""
    decls = declarations()
    out: list[Case] = []
    # One fixture material for the whole derivation: each fixture the
    # cases feed is rendered and hashed at most once, however many
    # cases consume it.
    material = _FixtureMaterial()
    try:
        for w in catalog.workflows():
            if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
                continue
            out.append(_workflow_case(w, dict(decls["workflows"].get(w["id"]) or {}), material))
        seen_actions: set[str] = set()
        for decl in decls["actions"]:
            action = str(decl["action"])
            if action in seen_actions:
                case_id = f"action:{action}@{decl['type']}/{decl['step']}"
            else:
                seen_actions.add(action)
                case_id = f"action:{action}"
            out.append(_action_case(decl, case_id, material))
        for decl in decls.get("ops") or []:
            out.append(_op_case(decl))
        for decl in decls.get("commands") or []:
            out.append(_command_case(decl))
    finally:
        material.close()
    by_id: dict[str, Case] = {}
    for case in out:
        if case.id in by_id:
            raise ValueError(
                f"smoke case {case.id} is declared twice — two cases with one id "
                "would share one ledger entry; give the second declaration a "
                "different type or step, or remove it")
        by_id[case.id] = case
    return out



def fingerprint_parts(case: Case) -> dict:
    """The case's fingerprint, part by part, in plain JSON shapes (tuples
    become lists): the values a run records in the ledger so that a later
    `dd smoke --why` can compare them against the case as it stands then
    and name the part that moved. The parts together hash to the case's
    fingerprint — they are the payload it was computed from."""
    return json.loads(json.dumps(case.parts, default=str))



def case_by_id(cases: list[Case], name: str) -> Case | None:
    """A case by its full id, or by the bare workflow id / action name.

    A full id always resolves. A bare name resolves only when exactly
    one case carries it: when two cases share a bare name (issue #1759:
    guide-redraw is both a workflow and an action), the bare name
    resolves to None rather than silently picking the first — the
    caller reports the ambiguity from `case_name_matches`."""
    for case in cases:
        if case.id == name:
            return case
    bare = [case for case in cases if case.id.split(":", 1)[1] == name]
    return bare[0] if len(bare) == 1 else None


def case_name_matches(cases: list[Case], name: str) -> list[Case]:
    """Every case a name could mean: the full-id match, or every case
    carrying it as a bare name. More than one is an ambiguity the caller
    must name, never a pick (issue #1759)."""
    exact = [case for case in cases if case.id == name]
    if exact:
        return exact
    return [case for case in cases if case.id.split(":", 1)[1] == name]


def _action_needs_server(action: str, actions: dict) -> bool:
    """Whether one studio action needs the server, from its catalog
    spec: it is marked gpu, it declares a gpu need, or its kind picks
    from the catalog's workflows (which run on the server)."""
    spec = actions.get(action) or {}
    return bool(spec.get("gpu") or spec.get("needs") == "gpu"
                or spec.get("workflow_kind"))


def needs_server(case: Case) -> bool:
    """Whether running this case needs ComfyUI to answer (issue
    #1756). A workflow case runs on the server by definition; an op or
    command case runs in-process. An action case needs it when the
    case exercises workflows or loads models, when its action's
    catalog spec says so, or when any setup step it declares runs an
    action that does (a case whose setup generates needs the server
    however CPU-bound its own step is). The CLI probes the server only
    for cases this says need it, and `--cpu` selects the rest; the
    split is measured in the tests against the case census."""
    if case.workflows or case.models:
        return True
    if case.kind != "action":
        return False
    from depthdriver import shipcatalog as catalog

    actions = catalog.actions()
    if _action_needs_server(str(case.run.get("action") or ""), actions):
        return True
    if any(_action_needs_server(str(step.get("run") or ""), actions)
           for step in case.run.get("setup") or []):
        return True
    # The walk: the runner opens the subject through every step before
    # the case's own, filling each the way a person would — a step that
    # will not finish without a picture gets one from its first picture
    # action. So a case whose type walks through a server step needs
    # the server however CPU-bound its own step is (export's walk
    # passes the art step, whose actions begin with generate).
    from depthdriver import yamlio

    type_file = (PKG_DIR / "templates" / "project" / "depthdriver"
                 / "types" / f"{case.run.get('type')}.yaml")
    if not type_file.is_file():
        return False
    steps = (yamlio.load(type_file) or {}).get("steps") or []
    ids = [str(s.get("id")) for s in steps]
    # A step the type does not name (the export step the studio adds
    # after the type's own) is walked to from the type's first step:
    # the whole type stands before it.
    walked = (steps[:ids.index(str(case.run.get("step")))]
              if case.run.get("step") in ids else steps)
    for step in walked:
        if any(_action_needs_server(str(a), actions)
               for a in step.get("actions") or []):
            return True
    return False
