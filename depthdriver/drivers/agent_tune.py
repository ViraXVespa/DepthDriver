"""The tune loop on the agent route (issue #2065): the one `run_tune`, with the agent as its execution layer.

On the local route, `run_tune`'s review and edit callables are built from ComfyUI (drivers/review.py's
asker, `tune.comfy_editor`). On the agent route the agent has its own generator/editor and its own
eyes, so the callables become questions the loop asks the agent: review this still against the role's
checklist; make this edit with your own tools. A session is a folder — `session.json` (the run's
inputs and every answer given), the turn pictures, and the `dd.tune/1` report `run_tune` writes when
the loop ends.

`advance` runs the one `run_tune` with callables that replay the recorded answers in order and raise
`Awaiting` at the first question with no answer yet, so the loop is never re-implemented here: a
resumed run re-derives the same correction plans from the same answers and continues from the same
place. Answers land only through `answer`, which checks an answer fits the standing question — a
verdict with no `failed` list is refused in plain words and never recorded. An unjudged check inside
a recorded verdict holds the loop inside `run_tune` itself, named, never a pass.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from depthdriver.drivers import tune as tune_mod
from depthdriver.drivers import review as vision

SCHEMA = "dd.agent-tune/1"
SESSION_FILE = "session.json"


class Awaiting(Exception):
    """The loop stopped at a question the agent has not answered yet."""

    def __init__(self, ask: dict) -> None:
        super().__init__(ask["kind"])
        self.ask = ask


def start(dest, checks_doc: dict, image, role: str, *, turns: int = tune_mod.DEFAULT_TURNS,
          locked=None, restate=None, seed: int | None = None) -> dict:
    """Open a session in `dest` over the starting picture, and advance it to its first question."""
    dest = Path(dest)
    if (dest / SESSION_FILE).exists():
        raise ValueError(f"a tune session already stands in {dest}")
    image = Path(image)
    if not image.is_file():
        raise ValueError(f"no image {image}")
    vision.role_spec(checks_doc, role)  # an unknown role is refused before anything is written
    dest.mkdir(parents=True, exist_ok=True)
    start_pic = dest / f"start{image.suffix.lower() or '.png'}"
    shutil.copy2(image, start_pic)
    session = {"schema": SCHEMA, "image": start_pic.name, "role": role, "turns": int(turns),
               "locked": [str(line) for line in locked or []],
               "restate": [str(line) for line in restate or []],
               "answers": [], "awaiting": None, "report": None, "error": None}
    if seed is not None:
        session["seed"] = int(seed)
    _save(dest, session)
    return advance(dest, checks_doc)


def advance(dest, checks_doc: dict) -> dict:
    """Run the loop until it needs an answer, ends, or fails; the session's standing view."""
    dest = Path(dest)
    session = _load(dest)
    if session.get("report") is not None:
        return _view(session)
    if session.get("error"):
        raise ValueError(session["error"])
    answers = session["answers"]
    cursor = {"at": 0, "reviews": 0}

    def take(kind: str) -> dict | None:
        at = cursor["at"]
        if at >= len(answers):
            return None
        row = answers[at]
        if row["kind"] != kind:
            raise ValueError(f"the session's answers are out of order at {at}: the loop asks for a "
                             f"{kind}, the record holds a {row['kind']}")
        cursor["at"] += 1
        return row

    def review(path: Path) -> dict:
        turn = cursor["reviews"]
        cursor["reviews"] += 1
        row = take("review")
        if row is not None:
            return row["verdict"]
        spec = vision.role_spec(checks_doc, session["role"])
        raise Awaiting({"kind": "review", "turn": turn, "image": str(path), "role": session["role"],
                        "checks": [{"id": c["id"], "fail_if": c.get("fail_if", "")}
                                   for c in spec["checks"]]})

    def edit(prompt: str, negatives: list[str], turn: int, current: Path, target: Path) -> Path:
        row = take("edit")
        if row is not None:
            return Path(row["image"])
        raise Awaiting({"kind": "edit", "turn": turn, "image": str(current), "target": str(target),
                        "prompt": prompt, "negatives": list(negatives)})

    try:
        report = tune_mod.run_tune(checks_doc, dest / session["image"], session["role"], dest,
                                   review, edit, turns=session["turns"],
                                   locked=session["locked"], restate=session["restate"],
                                   seed=session.get("seed"))
    except Awaiting as stop:
        session["awaiting"] = stop.ask
        _save(dest, session)
        return _view(session)
    except ValueError as exc:
        session["error"] = str(exc)
        _save(dest, session)
        raise
    session["awaiting"] = None
    session["report"] = report
    _save(dest, session)
    return _view(session)


def answer(dest, checks_doc: dict, *, verdict: dict | None = None, image=None) -> dict:
    """Record the agent's answer to the standing question, then advance.

    A review question takes the verdict object ({failed, checks, unjudged});
    an edit question takes the path of the picture the agent made. An answer
    that does not fit the question is refused in plain words and the
    question stands.
    """
    dest = Path(dest)
    session = _load(dest)
    if session.get("report") is not None:
        raise ValueError("this tune session has already finished; its report stands")
    ask = session.get("awaiting")
    if ask is None:
        raise ValueError("this tune session has no standing question; read it with status first")
    if ask["kind"] == "review":
        session["answers"].append({"kind": "review", "verdict": _checked_verdict(verdict)})
    else:
        if image is None or not Path(image).is_file():
            raise ValueError(f"the edit answer names no picture on disk: {image!r}")
        session["answers"].append({"kind": "edit", "image": str(image)})
    session["awaiting"] = None
    _save(dest, session)
    return advance(dest, checks_doc)


def status(dest) -> dict:
    """The session as it stands, without advancing it."""
    return _view(_load(Path(dest)))


def _checked_verdict(verdict) -> dict:
    if not isinstance(verdict, dict):
        raise ValueError("a review answer is the verdict object: {failed, checks, unjudged}")
    failed = verdict.get("failed")
    if not isinstance(failed, list) or not all(isinstance(x, str) for x in failed):
        raise ValueError("the verdict's failed must be a list of check ids")
    for key in ("checks", "unjudged"):
        if verdict.get(key) is not None and not isinstance(verdict[key], list):
            raise ValueError(f"the verdict's {key} must be a list")
    return verdict


def _view(session: dict) -> dict:
    out = {"schema": SCHEMA, "role": session["role"],
           "state": "done" if session.get("report") is not None else "awaiting"}
    if session.get("report") is not None:
        out["report"] = session["report"]
    elif session.get("awaiting") is not None:
        out["ask"] = session["awaiting"]
    return out


def _load(dest: Path) -> dict:
    file = dest / SESSION_FILE
    if not file.is_file():
        raise ValueError(f"no tune session stands in {dest}")
    return json.loads(file.read_text(encoding="utf-8"))


def _save(dest: Path, session: dict) -> None:
    (dest / SESSION_FILE).write_text(json.dumps(session, indent=2) + "\n", encoding="utf-8")
