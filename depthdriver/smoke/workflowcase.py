"""Split out of smoke/cases.py (issue #961): the workflow-case builder — one case derived per saved workflow, its run shaped by workflowcase_run and workflowcase_solo."""
from __future__ import annotations

from depthdriver.smoke import driverid, fixtures, judgeid
from depthdriver.smoke.caseasks import (_KIND_ASK, _KIND_JUDGE,
                                        _WORKFLOW_ASK, _WORKFLOW_JUDGE,
                                        _WORKFLOW_SECONDS)
from depthdriver.smoke.casecore import (Case, _FixtureMaterial, _file_hash,
                                        _fixture_hashes, _hash)
from depthdriver.smoke.caseprompts import (REPAINT_EDITS,
                                           REPAINT_NEGATIVE, REVIEW_ASK)
from depthdriver.smoke.caseprompts_media import (SD_REFERENCE_NEGATIVE,
                                                 SD_REFERENCE_STILLS)
from depthdriver.smoke.casepurposes_workflow import _WORKFLOW_PURPOSE
from depthdriver.smoke.casescenarios import _scenario_part
from depthdriver.smoke.casescenarios_kind import _KIND_SCENARIO
from depthdriver.smoke.casescenarios_workflow import _WORKFLOW_SCENARIO
from depthdriver.smoke.workflowcase_run import _adjust_run, _run_pictures
from depthdriver.smoke.workflowcase_solo import _declare_solo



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

def _workflow_case(w: dict, decl: dict, material: _FixtureMaterial | None = None) -> Case:
    # The workflows tree is resolved through the cases module's
    # `shared`: that is the seam the fingerprint-principle tests patch
    # to redirect the tree, and it stayed on cases.py when the builders
    # moved out under #961 — so it is read there, at call time.
    from depthdriver.smoke import cases as cases_mod

    kind = w["kind"]
    inputs = {i[3:] for i in w.get("inputs") or []}
    pictures = _run_pictures(w, kind, inputs)
    prompt, negative = _KIND_ASK.get(kind, (None, None))
    if w["id"] in _WORKFLOW_ASK:
        prompt = _WORKFLOW_ASK[w["id"]]
    if w["id"] in REPAINT_EDITS:
        negative = REPAINT_NEGATIVE
    if w["id"] in SD_REFERENCE_STILLS:
        negative = SD_REFERENCE_NEGATIVE
    if kind == "review":
        prompt = REVIEW_ASK
    run = {"driver_kind": kind, "workflow": w["id"], "size": _run_size(w, decl),
           "pictures": pictures, "mask": "mask" if "mask" in inputs and kind in ("inpaint", "wang-tile") else None,
           "mesh": "figure_mesh" if kind == "refine" else None,
           "prompt": prompt,
           "seconds": _WORKFLOW_SECONDS.get(w["id"], 2.0 if kind == "audio" else None)}
    _adjust_run(w, kind, run, inputs)
    # Only a case that overrides the recipe's negative carries the key: the
    # run dict is fingerprinted, and a case whose ask did not change must
    # keep the fingerprint it already had.
    if negative is not None:
        run["negative"] = negative
    _declare_solo(w, kind, run)
    # The skip is not part of the fingerprint: it is scheduling state (whether
    # the case runs, and why not), not part of what the case tests — the rest
    # of the declaration (size, model steer) changes what a run does and
    # stays. A case whose skip is added, removed or merely reworded must keep
    # the fingerprint it already had, or un-skipping a case would stale the
    # very passes that earned the un-skip (issue #339).
    # The row is fingerprinted by the parts that change what a run does or
    # loads: its identity, kind, file, inputs and native size, and of its
    # models dict only the weight files — the dict's other half, `plain`,
    # is the display name the studio and the build list show, so rewording
    # it is an administrative edit and must not stale the case (the same
    # rule as the skip below; issue #344).
    row_part = {k: w.get(k) for k in ("id", "kind", "file", "inputs", "native_px")}
    row_part["models"] = list((w.get("models") or {}).get("files") or [])
    # The fixture material the run feeds, hashed from the drawings
    # themselves: a case goes stale when a fixture it consumes is
    # redrawn, exactly as it does when its workflow file changes — and
    # a fixture it does not consume costs it nothing (issue #346).
    fed = list(run["pictures"])
    if run["mask"]:
        fed.append(run["mask"])
    if run["mesh"]:
        fed.append(run["mesh"])
    judge = _WORKFLOW_JUDGE.get(w["id"], _KIND_JUDGE.get(kind, "picture"))
    # A guide-judged case is read against the guide fixture whether or
    # not the run feeds it (zimage's control is the silhouette, but its
    # judge compares the output with the guide — the same figure, drawn
    # as a guide): the fixture the verdict consumes is part of what the
    # case tests, so it rides in the fingerprint like a fed one, and a
    # guide redraw stales the case (the #346 rule, extended to the
    # judge's own material by issue #1767). The frames judge reads its
    # strip against the guide the same way, frame by frame, so it
    # stands under the same rule. Cases that feed the guide
    # already carry it; the hashes are keyed by name, so naming it
    # twice changes nothing for them.
    if judge in ("guide", "frames") and "guide" not in fed:
        fed.append("guide")
    # The judge is part of what the case tests — a case judged by a
    # different judge is a different test of the same run — so it rides
    # in the fingerprint like the run and the fixtures do. Adding it
    # stales every case once: the currency cost of a component that was
    # missing, the same trade the fixture hashing made (issue #346).
    # And the part is the judge's identity, not only its name (issue
    # #717): the code behind the verdict and, for reviewed cases, the
    # review's model and contract, so a judge fix stales the cases the
    # judge reads instead of leaving its old verdicts standing.
    # And the driver the run travels (issue #1754): the code that
    # turns the saved workflow into the graph ComfyUI receives —
    # drivers.run, comfy.workflows, comfy.client — is part of what
    # the case tests, so a run-path change stales the case the way a
    # judge change does, instead of leaving its old passes standing
    # as proved under code that no longer runs.
    payload = {"file": _file_hash(cases_mod.shared("workflows") / w["file"]) if w.get("file") else "missing",
               "row": row_part,
               "run": run, "decl": {k: v for k, v in decl.items() if k != "skip"},
               "fixtures": _fixture_hashes(material, fed), "judge": judgeid.part(judge),
               "driver": driverid.part(kind)}
    # The scenario the review judges against rides the same way
    # (issue #935): for a case the review reads, the words are part
    # of what the case tests, so rewording one stales the runs whose
    # reviews were rendered against the old words.
    scenario = _WORKFLOW_SCENARIO.get(w["id"]) or _KIND_SCENARIO.get(kind, "")
    scenario_part = _scenario_part(judge, scenario)
    if scenario_part is not None:
        payload["scenario"] = scenario_part
    files = tuple((w.get("models") or {}).get("files") or [])
    return Case(id=f"workflow:{w['id']}", kind="workflow", label=w["label"],
                workflows=(w["id"],), models=files, base=files[0] if files else None,
                judge=judge,
                # A declared colour waiver, the action cases' rule: the
                # case's output is legitimately near-grayscale (a guide
                # redraw's silhouette drawing), so the picture judge's
                # colour floor does not apply to it.
                color=bool(decl.get("color", True)),
                skip=(decl.get("skip") or None),
                run=run, fingerprint=_hash(payload), parts=payload,
                scenario=scenario,
                purpose=_WORKFLOW_PURPOSE.get(w["id"], ""))
