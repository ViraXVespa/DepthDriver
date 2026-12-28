"""Split out of smoke/cases.py (issue #961): the action-case builder — one case derived per declared action (and one per territory declaration), its inputs and declaration checks in actioncase_parts."""
from __future__ import annotations

from depthdriver import shipcatalog as catalog
from depthdriver.smoke import driverid, expects, judgeid
from depthdriver.smoke.actioncase_parts import (_check_declaration,
                                                _declared_inputs)
from depthdriver.smoke.caseasks import _ACTION_JUDGE
from depthdriver.smoke.casecore import (Case, _FixtureMaterial, _file_hash,
                                        _fixture_hashes, _hash)
from depthdriver.smoke.casepurposes_action import _ACTION_PURPOSE
from depthdriver.smoke.casepurposes_territory import _TERRITORY_PURPOSE
from depthdriver.smoke.casescenarios import _scenario_part
from depthdriver.smoke.casescenarios_action import _ACTION_SCENARIO
from depthdriver.smoke.casescenarios_territory import _TERRITORY_SCENARIO

def _action_case(decl: dict, case_id: str | None = None,
                 material: _FixtureMaterial | None = None) -> Case:
    # The starter template is resolved through the cases module's
    # `PKG_DIR` — the seam the fingerprint-principle tests patch, read
    # there at call time (see workflowcase._workflow_case).
    from depthdriver.smoke import cases as cases_mod

    action = str(decl["action"])
    if case_id is None:
        # A declaration built on its own is the action's own case;
        # derive_cases passes a territory id for later declarations.
        case_id = f"action:{action}"
    spec = catalog.actions().get(action) or {}
    # The workflows the action's kind can pick: coverage by family, so the case
    # names the models its runs may load (the pick depends on the profile).
    kind = spec.get("workflow_kind")
    workflows = tuple(w["id"] for w in catalog.workflows() if kind and w["kind"] == kind and w.get("file"))
    models = tuple(sorted({f for w in catalog.workflows() if w["id"] in workflows
                           for f in (w.get("models") or {}).get("files") or []}))
    judge = _ACTION_JUDGE.get(action, "picture")
    inputs, fed_fixtures, fed_files = _declared_inputs(decl, action)
    run = {"action": action, "type": str(decl["type"]), "step": str(decl["step"]),
           "args": dict(decl.get("args") or {}), "data": dict(decl.get("data") or {}),
           "setup": list(decl.get("setup") or []), "inputs": inputs,
           "offer": bool(decl.get("offer")), "palette": [list(c) for c in decl.get("palette") or []],
           "model": str(decl["model"]) if decl.get("model") else None,
           "reference": str(decl["reference"]) if decl.get("reference") else None,
           "pick": str(decl["pick"]) if decl.get("pick") else None,
           "expect": expects.action_expect(action)}
    _check_declaration(case_id, action, judge, run)
    # The base model is known only when the action's whole family shares one
    # (tile, wang); a family spanning several bases (generate, body) leaves it
    # unknown rather than guessed — the scheduler groups on what is known.
    bases = {(catalog.workflow(wid).get("models") or {}).get("files", [None])[0]
             for wid in workflows if catalog.workflow(wid)}
    if case_id == f"action:{action}":
        label = f"{spec.get('label', action)} (studio action)"
    else:
        # A territory case: the label names the territory it exercises, so
        # a coverage line never reads as the action's own case.
        label = (f"{spec.get('label', action)} (studio action, "
                 f"{decl['type']} / {decl['step']})")
    # The action's own catalog row, fingerprinted by the parts that change
    # what a run does — the workflow rows' idiom (issue #347): what the
    # action makes and takes, whether it runs through a recipe and a
    # composed prompt, the op chain an ops action executes, its prepare
    # flag and prefill source, and the functional shape of its job fields
    # (a field's name, kind, default, options and limits — not its label
    # or question prose). The row's label, about prose, milestone port,
    # family grouping, inputs prose, wired flag and GPU need are display,
    # bookkeeping or scheduling: a run is not different for them, so they
    # stay out, the way a workflow row's label and needs stay out.
    row_part = {k: spec.get(k) for k in ("makes", "takes", "subject", "recipe", "prompt",
                                         "workflow_kind", "ops", "prepare", "prefill_from")}
    row_part["fields"] = [{k: f.get(k) for k in ("name", "kind", "default", "options",
                                                 "required", "min", "max", "fill")}
                          for f in spec.get("fields") or []]
    # The scratch game is the starter template copied fresh (smoke/runner.py),
    # so the recipe and type files a case runs through are the template's:
    # hash both, the _file_hash way — a step with no recipe hashes as
    # "missing", so a recipe being written for it stales the case too
    # (coverage audit gap 6, issue #386).
    template = cases_mod.PKG_DIR / "templates" / "project" / "depthdriver"
    recipe_hash = _file_hash(template / "recipes" / str(decl["type"]) / f"{decl['step']}.yaml")
    type_hash = _file_hash(template / "types" / f"{decl['type']}.yaml")
    # The family is a set — the models beside it are already a
    # sorted set — so the fingerprint names it sorted: the order
    # workflows sit in the catalog file is layout, not part of
    # what the case tests, and reordering the catalog must not
    # stale every action case in the family (issue #344).
    # The skip is scheduling state, not part of what the case tests —
    # the workflow cases' rule (issue #339) applies to action
    # declarations the same way, so it stays out of the payload the
    # fingerprint is made of.
    # The driver the run travels (issue #1754), keyed on the
    # action's workflow kind: the studio walk that brings the
    # subject to the action's step, and the setups the declaration
    # carries, run generation through drivers.run and the comfy
    # client, so a run-path change stales the action's cases the
    # way it stales the workflow cases'. An action declaring no
    # workflow kind keys the part on None — the walk and the setups
    # travel the path even when the action itself makes no run.
    payload = {"decl": {k: v for k, v in decl.items() if k != "skip"},
               "workflows": sorted(workflows), "models": models,
               "inputs": run["inputs"], "expect": run["expect"],
               "fixtures": _fixture_hashes(material, fed_fixtures),
               "input_files": fed_files, "action": row_part, "judge": judgeid.part(judge),
               "recipe_file": recipe_hash, "type_file": type_hash,
               "driver": driverid.part(kind, case_kind="action",
                                       type_id=str(decl["type"]),
                                       step=str(decl["step"]))}
    # A territory case carries its territory's own scenario (issue
    # #1076); the action's own case reads the action tables.
    scenario = (_TERRITORY_SCENARIO.get(case_id, "")
                if case_id != f"action:{action}"
                else _ACTION_SCENARIO.get(action, ""))
    # The scenario the review judges against is part of the
    # fingerprint for the cases the review reads (issue #935), on
    # the workflow cases' rule above.
    scenario_part = _scenario_part(judge, scenario)
    if scenario_part is not None:
        payload["scenario"] = scenario_part
    return Case(id=case_id, kind="action",
                label=label, workflows=workflows,
                models=models, base=bases.pop() if len(bases) == 1 else None,
                judge=judge, run=run,
                # A declared colour waiver: the case's output is legitimately
                # near-grayscale (the animation family's clay mannequin), so
                # the picture judge's colour floor does not apply to it.
                color=bool(decl.get("color", True)),
                skip=(str(decl["skip"]) if decl.get("skip") else None),
                fingerprint=_hash(payload), parts=payload,
                # The purpose is the territory's own or the action's
                # (issue #1076); the catalog `about` survives only as
                # the fallback for an action the tables have not
                # reached — the derived cases are pinned to the tables
                # by the tests, so the fallback never fires on them.
                scenario=scenario,
                purpose=(_TERRITORY_PURPOSE.get(case_id)
                         or _ACTION_PURPOSE.get(action)
                         or str(spec.get("about") or "")))
