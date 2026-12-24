"""Auto-tune: review a still and edit that still until it passes, a fix is unknown, or the turn limit hits.

Each edit is one turn; the starting picture is turn 0 and costs no generation. The edit prompt is only the
correction (the checklist's fix library, or a proportion measure's small-step sentence), the seed changes every
turn, and a repeated miss edits the newest still rather than redrawing. A role whose flow is ``rebuild`` stops
instead of editing. The report (report.json + report.md next to the turns) keeps every in-between picture.

``run_tune`` takes the seed the starting picture was made with and records the seed each turn used
(turn N was made with seed + N), so a tune can be repeated from the record; ``comfy_editor`` takes
the same seed and moves it on by one each turn.

With ``source`` (the picture the tune started from), each turn's still is also compared with the
source's silhouette — lean, leg gap, body centre — and a turn that drifted earns one small match
sentence in the report. A sentence is said once per run, and never for a reading the checklist
already failed on that turn: it names the drift, it does not drive an edit.

The report carries the loop's `notProven` list (core/notproven.py's
TUNE_NOT_PROVEN): what a tune's pass did not establish — the loop has
no redraw-against-the-guide turn, and it reads no frame-in-sequence
context — stated on the record the way a check result states its own.

``review(path) -> {verdict, failed, checks, [clauses], [proportion]}`` and
``edit(prompt, negatives, turn, current_path, target_path) -> path`` are callables, so the loop runs without a
model; ``comfy_editor`` builds the real edit from the catalog's edit workflow (drivers/run.py).

A review may name checks it never judged (drivers/review.py's ``unjudged``): when there is no judged
failure to act on, the tune holds — an unanswered check is not a pass, and no edit is computed from a
verdict nobody gave. The picture is kept and the gap is on the record, the way an unfixed failure holds.

A caller may name standing lines for the run (issue #2065): ``locked`` — the starting prompt's
structural lines (the flat-magenta-plate wording a keying chain depends on) — and ``restate`` — lines
the caller wants said again on every turn (extremities, which drift between states). Both ride every
turn's edit text exactly as written, after the turn's corrections, and stand on the report.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Callable

from depthdriver.comfy.client import ComfyCancelled
from depthdriver.core.notproven import TUNE_NOT_PROVEN, not_proven
from depthdriver.drivers import proportion
from depthdriver.drivers import review as vision

DEFAULT_TURNS = 4


def edit_prompt(adds: list[str], locked: list[str] | None = None, restate: list[str] | None = None) -> str:
    """The edit text for one turn: keep everything, change only what the fixes say.

    The standing lines (``locked``, then ``restate``) ride after the turn's
    corrections exactly as written — a correction turn never rewrites,
    shortens or drops them, so what the caller locked survives every turn
    byte-identical.
    """
    lines = [str(line).strip() for line in adds if str(line).strip()]
    if not lines:
        raise ValueError("tune edit needs a correction")
    text = ("Edit Picture 1. It is the still to change. Change only what this says. "
            "Keep the pose, the camera, the framing, and the background. " + " ".join(lines))
    standing = [str(line) for line in locked or [] if str(line).strip()]
    standing += [str(line) for line in restate or [] if str(line).strip()]
    if standing:
        text += " " + " ".join(standing)
    return text


def run_tune(checks_doc: dict, image: Path, role: str, dest: Path, review: Callable[[Path], dict], edit: Callable,
             *, turns: int = DEFAULT_TURNS, first_review: dict | None = None, gates: dict | None = None,
             seed: int | None = None, source: Path | None = None,
             locked: list[str] | None = None, restate: list[str] | None = None,
             cancelled: Callable[[], bool] | None = None) -> dict:
    """Drive review and an edit of the current still until pass, hold, rebuild, error, or the turn limit.

    `seed` is the seed the starting picture was made with. Each step records the seed the picture it
    reviewed was made with (turn N used seed + N), and the report records the base seed, so the tune
    can be repeated from the record.

    `locked` and `restate` are the caller's standing lines: they ride every
    turn's edit text exactly as written (see `edit_prompt`) and stand on the
    report, so the record of a tune says what was held through its turns.

    `cancelled` is a no-arg callable checked before each turn: when it turns true the tune stops
    by raising `ComfyCancelled` (the same signal a cancelled ComfyUI wait raises, e.g. through
    `comfy_editor`), so no report is written and no turn's picture is presented as a result.
    """
    image, dest = Path(image), Path(dest)
    if turns < 1:
        raise ValueError("turns must be at least 1")
    if not image.is_file():
        raise ValueError(f"no image {image}")
    spec = vision.role_spec(checks_doc, role)
    dest.mkdir(parents=True, exist_ok=True)
    current = dest / "turn-0.png"
    shutil.copy2(image, current)
    report: dict = {"schema": "dd.tune/1", "role": role, "status": "error", "turns": 0, "limit": turns,
                    "image": "turn-0.png", "steps": [], "notProven": not_proven(TUNE_NOT_PROVEN),
                    **({"seed": seed} if seed is not None else {}),
                    **({"locked": [str(line) for line in locked]} if locked else {}),
                    **({"restate": [str(line) for line in restate]} if restate else {})}
    made = 0
    noted: set[str] = set()  # source-match readings already sentenced on an earlier turn
    while True:
        if cancelled and cancelled():
            raise ComfyCancelled("Cancelled")
        reviewed = first_review if first_review is not None and not report["steps"] else review(current)
        first_review = None
        failed = reviewed.get("failed")
        if not isinstance(failed, list):
            raise ValueError("review has no failed list")
        step = _step(len(report["steps"]), current.name, reviewed)
        if seed is not None:
            step["seed"] = seed + step["turn"]
        if source is not None:
            drifted = [m for m in proportion.source_match(source, current)
                       if m["id"] not in noted and m["id"] not in failed]
            if drifted:
                step["match"] = [m["sentence"] for m in drifted]
                noted.update(m["id"] for m in drifted)
        report["steps"].append(step)
        report["image"] = current.name
        replace = None
        if gates is not None and isinstance(reviewed.get("proportion"), dict):
            replace = proportion.bound_map(reviewed["proportion"], gates)
        plan = vision.correction_plan(checks_doc, spec, failed, clauses=reviewed.get("clauses"), replace=replace)
        if not failed and step["unjudged"]:
            # No judged failure to act on, and a check went unanswered: there
            # is no verdict to fix from, so the tune holds — the picture is
            # kept, and the step names what was never judged.
            step["action"] = "hold"
            step["note"] = (f"The reviewer did not answer: {', '.join(step['unjudged'])}. "
                            "No verdict was recorded for it, so this picture is not checklist-passed.")
            report["status"], report["turns"] = "hold", made
            break
        step["action"] = plan["action"]
        if plan["action"] == "pass":
            report["status"], report["turns"] = "pass", made
            break
        if plan["action"] != "prompt":
            step["note"] = _stop_note(plan)
            report["status"], report["turns"] = plan["action"], made
            break
        if made >= turns:
            step["action"], step["note"] = "limit", "Turn limit. No further edit."
            report["status"], report["turns"] = "limit", made
            break
        made += 1
        target = dest / f"turn-{made}.png"
        try:
            got = edit(edit_prompt(plan["adds"], locked=locked, restate=restate),
                       list(plan["negatives"]), made, current, target)
            step["note"] = f"Edited {current.name}."
        except ComfyCancelled:
            raise  # a cancel is not a failed edit: the wait already interrupted the run
        except ValueError as exc:
            step["action"], step["note"] = "error", str(exc)
            report["status"], report["turns"] = "error", made - 1
            break
        got = Path(got)
        if got.resolve() != target.resolve():
            shutil.copy2(got, target)
        current = target
    _write_report(dest, report)
    from depthdriver import telemetry

    # The tune's own numbers for opt-in telemetry: how many turns it took
    # and whether it passed. A no-op when telemetry is off.
    telemetry.report("tune_run", {"turns": report["turns"], "ok": report["status"] == "pass",
                                  "result": report["status"]})
    return report


def comfy_editor(game, *, type_id: str, step: str, subject: str | None = None, seed: int = 1, workflow: str | None = None,
                 client=None, cancelled: Callable[[], bool] | None = None):
    """The real edit: the catalog's edit workflow with the current still as Picture 1; the seed moves each turn.

    `cancelled` rides into each edit run's wait, so a cancel interrupts the in-flight edit."""
    from depthdriver.drivers import run as runner

    def edit(prompt: str, negatives: list[str], turn: int, current: Path, target: Path) -> Path:
        p = runner.run(game, "edit", client=client, dest=target.parent / f"turn-{turn}-out", type_id=type_id, step=step,
                       subject=subject, images=[Path(current)], prompt=prompt, negative=", ".join(negatives),
                       seed=int(seed) + turn, workflow=workflow, cancelled=cancelled)
        return Path(p.dest)

    return edit


def _step(turn: int, image: str, reviewed: dict) -> dict:
    reasons = {}
    for row in reviewed.get("checks") or []:
        if isinstance(row, dict) and row.get("pass") is False:
            reasons[str(row.get("id", ""))] = str(row.get("reason") or "")
    failed = [str(item) for item in reviewed.get("failed") or []]
    unjudged = [str(item) for item in reviewed.get("unjudged") or []]
    verdict = "pass" if not failed and not unjudged else "fail"
    return {"turn": turn, "image": image, "verdict": verdict, "failed": failed, "unjudged": unjudged,
            "reasons": reasons, "action": "", "note": ""}


def _stop_note(plan: dict) -> str:
    if plan["action"] == "rebuild":
        return "Rebuild the mesh from a checklist-passing still. Do not present this render."
    if plan["action"] == "hold":
        missing = ", ".join(plan.get("unfixed") or [])
        return f"No automatic fix for {missing}."
    return ""


def _write_report(dest: Path, report: dict) -> None:
    (dest / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    status = report["status"]
    lines = []
    if status == "limit":
        lines.append("# Tune stopped at the turn limit")
        lines.append("")
        lines.append(f"Role `{report['role']}` used {report['turns']} of {report['limit']} edits and the checklist still fails.")
        lines.append("The images below are the in-between steps. They are not for approval.")
    elif status == "pass":
        lines.append("# Tune passed")
        lines.append("")
        lines.append(f"Role `{report['role']}` passed on turn {report['steps'][-1]['turn']}.")
    else:
        lines.append(f"# Tune stopped: {status}")
        lines.append("")
        lines.append(f"Role `{report['role']}`. The checklist did not pass.")
    lines.append("")
    for step in report["steps"]:
        lines.append(f"## Turn {step['turn']}")
        lines.append("")
        lines.append(f"![]({step['image']})")
        lines.append("")
        failed = ", ".join(step["failed"]) or "none"
        lines.append(f"{step['verdict'].upper()} failed={failed}")
        unjudged = ", ".join(step.get("unjudged") or [])
        if unjudged:
            lines.append(f"Not judged: {unjudged} — the reviewer did not answer.")
        if "seed" in step:
            lines.append(f"Seed {step['seed']}.")
        for cid, reason in (step.get("reasons") or {}).items():
            if reason:
                lines.append(f"- {cid}: {reason}")
        for line in step.get("match") or []:
            lines.append(f"Source match: {line}")
        action = step.get("action") or ""
        note = step.get("note") or ""
        if action or note:
            lines.append(f"Action: {action}. {note}".rstrip())
        lines.append("")
    if report.get("notProven"):
        lines.append("## Not proven")
        lines.append("")
        for entry in report["notProven"]:
            lines.append(f"- {entry}")
        lines.append("")
    (dest / "report.md").write_text("\n".join(lines), encoding="utf-8")
