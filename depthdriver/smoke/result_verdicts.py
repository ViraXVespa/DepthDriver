"""Verdicts on a handler's result — the smoke judges that read a
report rather than a picture or a file.

Split out of verdicts.py along the family's own seam (the file-cap
ratchet, issue #913): these six judges take the result dict an action
handler returned and say whether it answers. Every judge returns the
same shape as the picture judges': {verdict, measurements, problems,
notProven}. verdicts.py re-exports them, so the runner and the judge
registry keep the one address they already use.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver.core.notproven import not_proven


def _out(verdict: str, measurements: dict, problems: list[str], declared) -> dict:
    return {"verdict": verdict, "measurements": measurements, "problems": problems,
            "notProven": not_proven(declared)}


CHECK_NOT_PROVEN = [
    "Whether the subject actually looks right — the check measures the silhouette's ratios against the gates the case declared, and nothing else.",
]
MESH_CHECK_NOT_PROVEN = [
    "Whether the model looks like the subject it belongs to — the check proves the file is one clean piece of the right height and, when the subject lists measures, inside them, and nothing else.",
]
REPORT_NOT_PROVEN = [
    "Whether a rigger is actually installed and ready on this machine, and whether a rig the build produced is any good — the report says what it measured itself, and a blocked report is the action working as designed; the case proves the action runs and reports, not what it reports.",
]
TUNE_NOT_PROVEN = [
    "Whether the loop can fix a picture that fails — the case tunes a picture drawn to pass, so a healthy loop passes it on the first review; the fixing is the benchmarks' tune task's measure, not this case's.",
]
REVIEWED_NOT_PROVEN = [
    "Whether the model's answers are right — the case proves the check job runs through the studio and the model answers the checklist for a real picture; the answers' correctness is the review workflow case's and a person's business, not this case's.",
]
DESCRIBE_NOT_PROVEN = [
    "Whether the description is accurate — the case proves the describe job runs and stores what the model said about the picture; no machine check grades the words against the picture.",
]


def judge_check(result: dict, *, image: Path, data: dict) -> dict:
    """A check action's verdict (proportion): the judge measures the
    picture the case fed itself — with the proportion measure code,
    against the gates the case declares in its data — and holds the
    handler's report to its own reading. The reported ratios must be
    the picture's ratios, and the picture must pass the case's gates
    on the judge's reading, not only on the handler's say-so: the old
    judge recorded whatever the handler reported and passed
    unconditionally, so a check that measured a different picture, or
    none, certified itself (issue #1073). The handler's own ok stays a
    gate in _action_verdict; this is the second, independent one."""
    from depthdriver.drivers import proportion

    try:
        mine = proportion.measure_image(image, proportion.gates_for(data))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the picture the case fed cannot be measured "
                                 f"by the judge ({exc})"], CHECK_NOT_PROVEN)
    measurements = {k: mine[k] for k in ("head_ratio", "thigh_ratio", "calf_ratio", "aspect_ratio")
                    if isinstance(mine.get(k), (int, float))}
    problems = []
    for key, value in measurements.items():
        reported = result.get(key)
        if not isinstance(reported, (int, float)):
            problems.append(f"the check reports no {key} — the picture measures {value}")
        elif abs(float(reported) - float(value)) > 0.002:
            problems.append(f"the check reports {key} {reported} but the picture "
                            f"measures {value}")
    if not mine.get("ok"):
        problems.append(f"the picture fails the case's own gates on the judge's "
                        f"reading: {mine.get('reason') or 'no reason recorded'}")
    return _out("fail" if problems else "pass", measurements, problems, CHECK_NOT_PROVEN)


def judge_mesh_check(result: dict) -> dict:
    """The mesh check action's verdict: the handler's own ok is the
    first gate (a model that is not one clean piece, or is out of its
    measures, reports not-ok and _action_verdict fails it before this
    is called) — but a pass here must still read the numbers the check
    recorded (issue #1072: the old judge passed every completed
    report, so a checker that approved everything — an ok carrying no
    numbers at all, or numbers that contradict the check they rode in
    on — passed its own case). The numbers must be there, and they
    must agree with the ok:

    - verts, share and pieces are all recorded as numbers — a report
      carrying none of them has not answered the check's question.
    - The piece count is at least one and the largest piece's share
      sits in (0, 1]: a count of zero is a file with no triangles,
      which the analysis itself refuses as no body at all, and a
      share outside that range is not a share.
    - One piece holds every vertex the triangles use, so a report of
      one piece whose share falls short of the whole contradicts
      itself.

    How far above the floor a multi-piece model's largest share must
    sit is the checker's own bar (its minimum share), not this
    judge's; the verdict records the numbers, the way it always has."""
    measurements = {k: result[k] for k in ("verts", "share", "pieces")
                    if isinstance(result.get(k), (int, float))}
    problems = []
    for key in ("verts", "share", "pieces"):
        if key not in measurements:
            problems.append(f"the check reports no {key} — a passed check "
                            "records the numbers it read")
    if not problems:
        verts, share, pieces = (measurements[k] for k in ("verts", "share", "pieces"))
        if verts < 1:
            problems.append(f"the check reports {verts} vertices — no body "
                            "stands on none")
        if pieces < 1:
            problems.append(f"the check reports {pieces} pieces — a file with "
                            "no triangles is no body at all")
        if not 0 < share <= 1:
            problems.append(f"the check reports a largest-piece share of "
                            f"{share} — a share sits above none and at most "
                            "the whole")
        elif pieces == 1 and share != 1:
            problems.append(f"the check reports one piece holding a {share} "
                            "share of the vertices — one piece holds them all")
    return _out("fail" if problems else "pass", measurements, problems,
                MESH_CHECK_NOT_PROVEN)


def judge_report(result: dict) -> dict:
    """The rig action's verdict: the action reports — the external-rigger
    probe, and the built-in build when a body was there to rig — and a
    completed report passes, a blocked rigger included: both legs are
    findings delivered the same way, never errors. But a report must
    ANSWER, and answer consistently (issue #1073 — the old judge passed
    every completed report unconditionally, a bare stub included):

    - The probe's status must agree with its own rigger facts, by the
      probe's own rule — ready exactly when a rigger can run (Make-It-
      Animatable with its bones file, or SkinTokens) — and the facts
      must be there to agree with: a report with no status has not
      answered the probe's question at all.
    - The build leg must name a state the action can be in. A claimed
      build (status "pass") must carry the measurements a build cannot
      lack — the weights method, a vertex coverage with nothing left
      unweighted (the rig bridge refuses a build whose weights do not
      cover, so a pass with uncovered vertices contradicts it), and
      the motion proof — and the blend it registered. "No body" and
      "no subject" are honest states and pass as what they are.

    The verdict records what each leg said, the way it always has."""
    measurements = {"status": str(result.get("status") or "")}
    for k in ("mia", "skin", "bones"):
        if isinstance(result.get(k), bool):
            measurements[k] = result[k]
    problems = []
    status = measurements["status"]
    if status not in ("ready", "blocked"):
        problems.append(f"the report does not answer whether an external rigger can "
                        f"run — its status reads {status!r}, not the probe's 'ready' "
                        "or 'blocked'")
    else:
        facts = {k: result.get(k) for k in ("mia", "skin", "bones")}
        if not all(isinstance(v, bool) for v in facts.values()):
            problems.append("the report names a probe status but not the rigger facts "
                            "it rests on (mia, skin, bones)")
        else:
            can_run = (facts["mia"] and facts["bones"]) or facts["skin"]
            if (status == "ready") != can_run:
                problems.append(f"the probe calls this machine {status!r} but its own "
                                f"facts say otherwise (mia {facts['mia']}, skin "
                                f"{facts['skin']}, bones {facts['bones']})")
    build = result.get("build")
    if not isinstance(build, dict) or not build.get("status"):
        problems.append("the report does not answer the build question — it carries "
                        "no build state (a built rig, or the honest 'no body' / "
                        "'no subject')")
    else:
        measurements["build"] = str(build["status"])
        if build.get("weights"):
            measurements["weights"] = str(build["weights"])
        coverage = build.get("coverage") or {}
        if isinstance(coverage.get("unweighted"), int):
            measurements["unweighted"] = coverage["unweighted"]
        motion = build.get("motion") or {}
        if isinstance(motion.get("max"), (int, float)):
            measurements["motion_max"] = motion["max"]
        if build["status"] == "pass":
            if not build.get("weights"):
                problems.append("the report claims a build but names no weights method")
            verts = coverage.get("verts")
            unweighted = coverage.get("unweighted")
            if not isinstance(verts, int) or verts <= 0:
                problems.append("the report claims a build but its coverage counts "
                                "no vertices")
            elif not isinstance(unweighted, int):
                problems.append("the report claims a build but its coverage does not "
                                "say how many vertices were left unweighted")
            elif unweighted != 0:
                problems.append(f"the report claims a build but {unweighted} of {verts} "
                                "vertices were left unweighted — the rig bridge refuses "
                                "a build whose weights do not cover")
            if not isinstance(motion.get("max"), (int, float)):
                problems.append("the report claims a build but carries no motion proof")
            if not build.get("blend"):
                problems.append("the report claims a build but registered no blend")
        elif build["status"] not in ("no body", "no subject"):
            problems.append(f"the build leg names a state the rig action never "
                            f"reports: {build['status']!r}")
    return _out("fail" if problems else "pass", measurements, problems, REPORT_NOT_PROVEN)


def judge_tune(result: dict) -> dict:
    """The tune action's verdict: the handler's ok is the first gate —
    it is true only when the loop's own reading ended in a pass — and
    this judge holds the report to that ending (issue #1072: the old
    judge passed every completed report, so a loop whose own status
    read limit or hold passed its case on the strength of the ok
    alone). The status the loop ended in must be the pass the ok
    claims, and the turns it took must be on record; a report naming
    any other ending, or none, contradicts the gate it rode in on.
    The verdict records how the loop ended and how many edits it
    took, the way it always has."""
    measurements = {"status": str(result.get("status") or ""),
                    "turns": int(result.get("turns") or 0)}
    problems = []
    if not measurements["status"]:
        problems.append("the report does not say how the loop ended — "
                        "no status stands against its ok")
    elif measurements["status"] != "pass":
        problems.append(f"the loop ended {measurements['status']!r}, not in "
                        "the pass its ok claims — a tune that did not pass "
                        "does not pass its case")
    if not isinstance(result.get("turns"), int):
        problems.append("the report does not record how many turns the "
                        "loop took")
    return _out("fail" if problems else "pass", measurements, problems,
                TUNE_NOT_PROVEN)


def judge_reviewed(result: dict) -> dict:
    """The picture check action's verdict: the handler's ok is the
    first gate — it is true only when the checklist review itself
    passed — and this judge holds the report to that verdict (issue
    #1072: the old judge passed every completed report, so a review
    whose own verdict read fail, or whose failed list still named
    checks, passed its case on the strength of the ok alone). The
    review's own verdict must be the pass the ok claims, with no
    failed check standing against it — the review driver itself
    reads pass only when nothing failed. The verdict records that
    the review ran and was answered, the way it always has."""
    measurements = {"verdict": str(result.get("verdict") or ""),
                    "failed": len(result.get("failed") or [])}
    problems = []
    if not measurements["verdict"]:
        problems.append("the report carries no verdict — the review did "
                        "not answer")
    elif measurements["verdict"] != "pass":
        problems.append(f"the review's own verdict reads "
                        f"{measurements['verdict']!r}, not the pass its "
                        "ok claims")
    elif measurements["failed"]:
        n = measurements["failed"]
        problems.append(f"the review claims a pass with {n} failed "
                        f"{'check' if n == 1 else 'checks'} standing against "
                        "it — a pass the review's own record contradicts")
    return _out("fail" if problems else "pass", measurements, problems,
                REVIEWED_NOT_PROVEN)


def judge_describe(result: dict) -> dict:
    """The reference action's verdict: a description came back from the
    model and was stored on the subject's record. The handler raises
    when no description can be read, so an ok result always carries
    one; an empty one here would mean the record was written wrong."""
    description = str(result.get("description") or "").strip()
    if not description:
        return _out("fail", {}, ["the run stored no description"], DESCRIBE_NOT_PROVEN)
    measurements = {"description_chars": len(description),
                    "body_notes": len(result.get("base") or []),
                    "traits": len(result.get("traits") or [])}
    return _out("pass", measurements, [], DESCRIBE_NOT_PROVEN)


