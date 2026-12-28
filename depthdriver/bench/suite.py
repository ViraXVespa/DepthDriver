"""The benchmark suite: which setups get which tasks, with what fixed words.

The tasks are not a second set of test definitions — each task IS a smoke
workflow case (the same fixed prompt, fixtures, size and judge), so the
benchmark and the smoke run can never drift apart. What the suite adds is
the repetition contract (a fixed seed list), the two bench-only fixtures
(the benchmark style lock and the tune task's start picture and checklist),
and the fingerprint that says what a batch actually tested.

A setup is benchmarkable when its smoke case is a workflow case whose judge
measures a single picture (picture, tile, card, guide, strip, anim,
denoise). Mesh, refine, review, audio and video cases are excluded: their
outputs are not single comparable pictures, and repetition would measure
nothing the smoke verdict does not already say. Smoke-skipped cases are
excluded with the skip reason kept, so `--list` can say why.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from depthdriver.smoke import cases as cases_mod

# The fixed seed set: three repetitions — enough to see variance, cheap
# enough to run the whole catalog. A batch records the set it used; scores
# from different seed sets are never mixed (a batch is one seed set).
SEEDS: tuple[int, ...] = (101, 202, 303)

# The tune task's fixed base seed and turn limit (the production default).
TUNE_SEED = 101
TUNE_TURNS = 4
TUNE_ROLE = "bench-tune"

# The benchmark style lock: fixed words and a fixed palette, written into
# the style task's scratch game as its game-wide [style] lock, so every
# still setup faces the same lock. The palette is deliberately small and
# warm — adherence is the share of a result's pixels near one of these
# colours (see measure.py), so a lock nobody could follow would measure
# nothing.
STYLE_PROMPT = ("Hand-painted storybook look, warm muted earthy colours, "
                "soft light, visible brushwork.")
STYLE_NEGATIVE = "photograph, 3d render, neon, saturated, glossy"
STYLE_PALETTE: tuple[str, ...] = ("#a33b2e", "#c97b2d", "#d9a441", "#7a8450",
                                  "#4f6152", "#5b7a99", "#e8dcc3", "#3a3230")

# The judges whose output is a single comparable picture — the benchmark's
# unit of comparison. The picture family of judgeid's judge keyspace,
# pinned as a subset of judgeid.known_judges() by the bench suite's
# tests (#1725) — a rename in the registry of record fails there, not
# silently here.
PICTURE_JUDGES = ("picture", "tile", "card", "guide", "anim", "denoise", "figure")

TASKS = ("make", "style", "tune")

_TASK_WORDS = {
    "make": "its smoke case, once per seed",
    "style": "its still case under the benchmark style lock, once per seed",
    "tune": "the auto-tune loop from a fixed start picture, counting turns to approval",
}


@dataclass
class Setup:
    """One benchmarkable (or pointedly not) model setup: a catalog workflow
    whose smoke case the bench tasks run."""

    id: str                 # catalog workflow id
    label: str
    kind: str               # the workflow's driver kind (still, edit, ...)
    case: object | None     # the smoke Case, when benchmarkable
    tasks: tuple[str, ...] = ()
    excluded: str | None = None   # why not, in plain words, when not benchmarkable

    def describe(self) -> str:
        if self.excluded:
            return f"{self.label} — not benchmarked: {self.excluded}"
        words = "; ".join(f"{t} ({_TASK_WORDS[t]})" for t in self.tasks)
        return f"{self.label} — {words}"


def derive_setups() -> list[Setup]:
    """Every catalog workflow with a saved file, read through its smoke case."""
    cases = {c.workflows[0]: c for c in cases_mod.derive_cases() if c.kind == "workflow"}
    from depthdriver import shared
    from depthdriver import shipcatalog as catalog

    out: list[Setup] = []
    for w in catalog.workflows():
        if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
            continue
        case = cases.get(w["id"])
        if case is None:
            out.append(Setup(w["id"], w["label"], w["kind"], None,
                             excluded="it has no smoke case"))
            continue
        if case.skip:
            out.append(Setup(w["id"], w["label"], w["kind"], case,
                             excluded=f"its smoke case is skipped ({case.skip})"))
            continue
        if case.judge not in PICTURE_JUDGES:
            out.append(Setup(w["id"], w["label"], w["kind"], case,
                             excluded=f"its output is judged as '{case.judge}', not a single picture"))
            continue
        tasks = ["make"]
        if w["kind"] in ("still", "multi-ref-still"):
            tasks.append("style")
        if w["kind"] == "edit":
            tasks.append("tune")
        out.append(Setup(w["id"], w["label"], w["kind"], case, tuple(tasks)))
    return out


def setup_by_id(setups: list[Setup], name: str) -> Setup | None:
    for s in setups:
        if s.id == name:
            return s
    return None


def tune_reviewer() -> str | None:
    """The review workflow the tune task asks: the first saved review
    workflow in the catalog. None when none is saved.

    The batch fingerprint records this id. Adding or reordering a review
    workflow so a different one is first changes who judges the tune
    task, and the fingerprint moves with it."""
    from depthdriver import shipcatalog as catalog

    row = next((w for w in catalog.workflows()
                if w["kind"] == "review" and w.get("file")), None)
    return None if row is None else str(row["id"])


def tune_reviewer_content() -> str | None:
    """The tune reviewer's content, as a hash of its workflow file. The
    fingerprint folds this beside the reviewer's catalog id: an in-place
    edit of the review workflow changes who judges the tune task, so a
    fingerprint that named only the id would certify a sameness it did
    not measure (#1726). None when no review workflow is saved, or its
    file cannot be read."""
    from depthdriver import shared
    from depthdriver import shipcatalog as catalog

    row = next((w for w in catalog.workflows()
                if w["kind"] == "review" and w.get("file")), None)
    if row is None:
        return None
    try:
        data = (shared("workflows") / row["file"]).read_bytes()
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()


def fingerprint(setups: list[Setup], tasks: tuple[str, ...], seeds: tuple[int, ...]) -> str:
    """What a batch tested: the setups' case fingerprints, the task list,
    the seed set, and the bench-only fixtures (lock words and palette, the
    tune role, the review workflow by id and by content, and the checklist
    it is given). Two
    batches with different fingerprints are never compared as if they
    were one suite."""
    payload = {
        "cases": {s.id: s.case.fingerprint for s in setups if s.case is not None},
        "tasks": list(tasks), "seeds": list(seeds),
        "style": {"prompt": STYLE_PROMPT, "negative": STYLE_NEGATIVE,
                  "palette": list(STYLE_PALETTE)},
        "tune": {"role": TUNE_ROLE, "seed": TUNE_SEED, "turns": TUNE_TURNS,
                 "reviewer": tune_reviewer(),
                 "reviewer_content": tune_reviewer_content(),
                 "checks": tune_checks()},
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ---- the tune task's fixtures ---------------------------------------------------

def tune_checks() -> dict:
    """The tune task's checklist document: the template's fix library (for
    the one_thing fix) plus the bench role — exactly one subject, nothing
    else judged, so the turn count measures figure-removal and nothing
    incidental. Built in code, not written into any game: the bench scratch
    game's own checks.yaml is never edited."""
    from depthdriver import PKG_DIR
    from depthdriver import yamlio

    doc = yamlio.load(PKG_DIR / "templates" / "project" / "depthdriver" / "style" / "checks.yaml") or {}
    doc = dict(doc)
    roles = dict(doc.get("roles") or {})
    roles[TUNE_ROLE] = {
        "flow": "prompt",
        "about": "One subject on a plain background (the benchmark tune task).",
        "checks": [{"id": "one_thing",
                    "fail_if": "There is not exactly one subject in the picture."}],
    }
    doc["roles"] = roles
    return doc


def tune_start_picture(path: Path) -> Path:
    """The tune task's fixed start picture: two standing figures on a flat
    ground — a picture that fails the bench role's one-subject check in a
    way an edit can fix (remove one figure). Drawn, like the smoke
    fixtures, so it is identical on every machine and every batch."""
    im = Image.new("RGB", (512, 512), (232, 226, 210))
    d = ImageDraw.Draw(im)

    def figure(cx: int, colour: tuple[int, int, int]) -> None:
        d.ellipse([cx - 26, 120, cx + 26, 172], fill=colour)          # head
        d.rectangle([cx - 30, 172, cx + 30, 300], fill=colour)        # torso
        d.rectangle([cx + 28, 182, cx + 78, 198], fill=colour)        # raised arm
        d.rectangle([cx - 52, 182, cx - 28, 248], fill=colour)        # lowered arm
        d.rectangle([cx - 26, 300, cx - 4, 420], fill=colour)         # leg
        d.rectangle([cx + 6, 300, cx + 28, 420], fill=colour)          # leg

    figure(150, (178, 52, 40))
    figure(360, (44, 84, 150))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path
