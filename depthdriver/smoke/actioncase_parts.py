"""Split out of smoke/cases.py (issue #961): the action case's declared inputs and its declaration checks — the setup and pick refusals. Lifted verbatim out of _action_case."""
from __future__ import annotations

from depthdriver import shipcatalog as catalog
from depthdriver.smoke.casecore import _file_hash

def _declared_inputs(decl: dict, action: str) -> tuple[dict, list, dict]:
    # The workflows tree is resolved through the cases module's
    # `shared` — the seam the fingerprint-principle tests patch, read
    # there at call time (see workflowcase._workflow_case).
    from depthdriver.smoke import cases as cases_mod

    # Declared inputs: an argument fed from a fixture, or from a saved
    # workflow file ("workflow:<id>", resolved to its file here so the
    # fingerprint names it). The runner copies the file into the scratch
    # game and passes its path as that argument.
    inputs: dict[str, str] = {}
    fed_fixtures: list[str] = []
    fed_files: dict[str, str] = {}
    for arg, source in (decl.get("inputs") or {}).items():
        source = str(source)
        if source.startswith("workflow:"):
            row = catalog.workflow(source.split(":", 1)[1]) or {}
            if not row.get("file"):
                raise ValueError(f"smoke case {action}: no saved workflow file for {source}")
            inputs[str(arg)] = f"workflow-file:{row['file']}"
            # The resolved name was always fingerprinted; the file's
            # bytes now are too — editing the graph an action case feeds
            # re-proves the case, the way it does on the workflow path
            # (issue #347).
            fed_files[str(arg)] = _file_hash(cases_mod.shared("workflows") / row["file"])
        else:
            inputs[str(arg)] = source
            fed_fixtures.append(source)
    return inputs, fed_fixtures, fed_files

def _check_declaration(case_id: str, action: str, judge: str, run: dict) -> None:
    # A setup runs after the runner's walk to the case's own step, and
    # the walk finishes every earlier step — so a setup naming another
    # step posts its job to a step the walk has approved and locked,
    # and the studio refuses it (409, "… is approved. Reopen it to
    # change it."): the case conflicts with itself, the defect #464
    # fixed in i2v and #472 in cutout. Refuse it here, at derivation,
    # in plain words, rather than 200+ seconds into a live run.
    for setup in run["setup"]:
        setup_step = str(setup.get("step") or run["step"])
        if setup_step != run["step"]:
            raise ValueError(
                f"smoke case {case_id}: its setup runs {setup.get('run')} on the "
                f"{setup_step} step, but setups run after the walk to the case's "
                f"own step ({run['step']}), and the walk finishes every earlier "
                "step — a job posted to a finished step is refused by the "
                "step lock, so the case would conflict with itself; declare "
                "the setup on the case's own step, or drop it if the walk "
                "already leaves what the handler needs")
    # A pick declaration (`pick: best`) tells the runner to judge every
    # picture the run makes, keep the best, and approve it the way a
    # person's pick does (issue #487). The runner honours it on the
    # picture judge's path — the one path that holds a spread of
    # pictures to pick from — so a pick word the runner does not know,
    # or a pick on a case another judge reads, is refused here in
    # plain words rather than declared and silently never happening.
    if run["pick"] is not None and run["pick"] != "best":
        raise ValueError(
            f"smoke case {case_id}: pick {run['pick']!r} is not a pick the runner "
            "knows — the one pick is 'best' (judge every picture the run makes, "
            "keep the best, approve it)")
    if run["pick"] is not None and judge != "picture":
        raise ValueError(
            f"smoke case {case_id}: it declares a pick, but the {action} action is "
            f"read by the {judge} judge, which holds no spread of pictures to "
            "pick from — a pick belongs on a picture-judged case")
