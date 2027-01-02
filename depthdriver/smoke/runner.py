"""The smoke runner: build a scratch game, run the selected cases one at a
time against the configured ComfyUI, judge the outputs, and write each result
to the ledger before moving on — a sweep stopped halfway keeps every finished
case, and a later sweep picks up only what is missing or stale. Each case's
judged outputs are copied to the kept store (smoke/artifacts.py) before the
next sweep rebuilds the scratch game, and the ledger entry references them.

Politeness is part of the design: before every case the runner checks the
ComfyUI queue and waits while someone else's work is in it. It never
interrupts, never frees the card, and never queues over a studio session.
The one exception is the watch (watch.py): it passes a `cancelled` hook,
and a case it interrupts is recorded as `interrupted`, never as a failure.
A job that reaches its own timeout is likewise cancelled at the deadline
— the runner never walks away from a job it started — and its case is
recorded as `timeout`, never as a failure either.
"""
from __future__ import annotations

import re
import shutil
import threading
import time
from pathlib import Path

from depthdriver import PKG_DIR, shared
from depthdriver.config.load import load_game

from . import artifacts as artifacts_mod
from . import cases as cases_mod
from . import coverage as coverage_mod
from . import fixtures, hoststack as hoststack_mod, ledger as ledger_mod
from . import schedule as schedule_mod, verdicts

JOB_TIMEOUT = 1800

# How long run_job waits, after asking for a timed-out job to be
# cancelled, for the job's status to leave queued/running before it
# reports the timeout: the cancel interrupts the job's prompt at the
# server, which takes a moment to land, and the status leaving is what
# frees the job's model family and the one-GPU-job slot.
CANCEL_TIMEOUT = 30


class SmokeError(ValueError):
    """A smoke setup problem, in plain words (a case run failing is a verdict,
    not this — this is for the sweep itself being unable to proceed)."""


class CaseInterrupted(Exception):
    """A case was stopped on purpose before it finished — the watch yielded
    to other work, or the watch itself was stopped. Nothing about the case
    was proven either way: the sweep records it as `interrupted`, a verdict
    distinct from fail, and the case goes back to owed."""


class JobFailed(SmokeError):
    """A studio job that ended failed or in error. The words are the
    job's own, exactly as the plain SmokeError said them, and the
    finished job rides along: its result still names what the job
    produced (a body build's judged mesh, say), which a caller may
    need even though the job failed (issue #781)."""

    def __init__(self, message: str, job: dict) -> None:
        super().__init__(message)
        self.job = job


class JobTimedOut(SmokeError):
    """A studio job that did not finish inside its timeout. The runner
    cancelled the job at the deadline before raising this (issue
    #1872), so the job no longer holds its model family or the card,
    and its late output can no longer land in a later case's record.
    Nothing about the case was proven either way: run_cases records
    the case `timeout`, a verdict distinct from fail, and the case
    goes back to owed. When the cancel itself did not land, the
    message says so — the timeout is the finding either way, and a
    failed cancel is named on it rather than hidden behind it."""


# ---- scratch game -------------------------------------------------------------------

# Clearing the old scratch game can lose a brief race with a process that
# still holds its files — on Windows an open SQLite store cannot be deleted
# at all — so the delete is retried for a few seconds before the setup
# gives up: a holder finishing its own shutdown is the common case.
_DELETE_ATTEMPTS = 6
_DELETE_WAIT_S = 0.5


def _watch_holder(dest: Path) -> str | None:
    """Plain words naming the resident watcher, when it is the scratch
    game's likely holder — read from the watch's own lock record
    (watch.status). Only the default scratch home has a watcher to name:
    a custom scratch base belongs to a test or a tool, and its holder is
    worded generically by the caller."""
    if dest.parent != ledger_mod.ledger_path().parent / "smoke-run":
        return None
    from . import watch as watch_mod

    live = watch_mod.status()
    if not live:
        return None
    words = (f"the smoke watcher is running (pid {live['pid']}, "
             f"started {live.get('started', 'at an unknown time')})")
    activity = live.get("activity") or {}
    if activity.get("kind") in ("running", "reviewing") and activity.get("case"):
        words += f" and is {activity['kind']} {activity['case']} now"
    return words


def _clear_scratch(dest: Path) -> None:
    """Delete the old scratch game, tolerating a holder that is on its way
    out. A holder that stays — the resident watcher mid-pass, a second run
    or review — is a setup problem in plain words (SmokeError), never a
    raw PermissionError traceback: the scratch game is DepthDriver's own,
    so whatever holds it is another DepthDriver process."""
    last: OSError | None = None
    for attempt in range(_DELETE_ATTEMPTS):
        try:
            shutil.rmtree(dest)
            return
        except OSError as exc:
            if not dest.exists():
                return  # the race cleared it for us; nothing left to do
            last = exc
            if attempt + 1 < _DELETE_ATTEMPTS:
                time.sleep(_DELETE_WAIT_S)
    if not isinstance(last, PermissionError):
        raise SmokeError(f"the old smoke scratch game at {dest} could not be cleared: {last}")
    held = f" — the file it could not clear is {last.filename}" if last.filename else ""
    holder = _watch_holder(dest)
    if holder:
        raise SmokeError(f"the smoke scratch game at {dest} is in use{held}: "
                         f"{holder}, and it holds the scratch game's files. "
                         "Wait for it to finish, or stop it, and run this again.")
    raise SmokeError(f"the smoke scratch game at {dest} is in use{held}: another "
                     "DepthDriver process (the smoke watcher, or a smoke run or "
                     "review already going) is holding its files. Wait for it to "
                     "finish, or stop it, and run this again.")


# The minimal Godot project the scratch game lives in. The starter
# template is DepthDriver's side of a game — `dd init` copies it into a
# Godot project that already has its own project file — so the template
# ships none, and a scratch game built from it alone is a folder Godot
# cannot run. Cases whose driver runs the game (preview-run films inside
# a copy of it) refused at that first gate on every run (issue #1987).
# The harness supplies the project file for its own scratch copy, the
# golden capture game's shape (golden/suite.py PROJECT_GODOT): a fixed
# window, so a film's frame size is the same on every machine. A
# template that ever ships a project file of its own wins — the write
# below only fills an absence.
PROJECT_GODOT = """; Engine configuration file.
; It's best edited using the editor UI and not directly.

config_version=5

[application]

config/name="Smoke test"
config/features=PackedStringArray("4.4", "GL Compatibility")

[display]

window/size/viewport_width=1152
window/size/viewport_height=648

[rendering]

renderer/rendering_method="gl_compatibility"
"""


def scratch_game(base: Path):
    """A fresh game built from the shipped starter template, so a smoke run
    never touches a real game's subjects. Rebuilt every sweep. The scratch
    copy also carries the minimal Godot project above, so a case whose
    driver runs the game can run it; the shipped template is unchanged.
    A scratch game another DepthDriver process still holds is a SmokeError
    in plain words (see _clear_scratch), not a traceback."""
    dest = base / "game"
    if dest.exists():
        _clear_scratch(dest)
    shutil.copytree(PKG_DIR / "templates" / "project", dest)
    cfg = dest / "depthdriver.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Smoke test"), encoding="utf-8")
    project = dest / "project.godot"
    if not project.is_file():
        project.write_text(PROJECT_GODOT, encoding="utf-8")
    game = load_game(dest)
    if game.problems:
        raise SmokeError("the starter template does not load: " + "; ".join(game.problems))
    return game


# ---- politeness and measurement ------------------------------------------------------

class _VramPoll:
    """Peak VRAM used while one case runs, polled from /system_stats. A poll
    that never answers leaves the peak unknown (None), never a guessed number."""

    def __init__(self, client) -> None:
        self._client = client
        self._peak: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        fn = getattr(self._client, "device_vram", None)
        if fn is None:
            return

        def loop() -> None:
            while True:
                got = fn()
                if got:
                    used = got[0] - got[1]
                    self._peak = used if self._peak is None else max(self._peak, used)
                if self._stop.wait(2.0):
                    return

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def peak_mib(self) -> int | None:
        return None if self._peak is None else round(self._peak / (1024 * 1024))


# Bench calls this name. The smoke sweep keeps constructing
# ``_VramPoll``. The two names are the same poll (issue #971).
VramPoll = _VramPoll


def wait_for_idle(client, wait_s: float, progress) -> bool:
    """True when the ComfyUI queue is empty (or cannot be read — the case run
    itself will surface a dead server). False when it stayed busy past wait_s."""
    fn = getattr(client, "queue_depth", None)
    if fn is None:
        return True
    deadline = time.time() + wait_s
    announced = False
    while True:
        depth = fn()
        if depth is None or depth == 0:
            return True
        if time.time() >= deadline:
            return False
        if not announced:
            progress(f"  ComfyUI is busy ({depth} in the queue) — waiting for it to clear…")
            announced = True
        time.sleep(15)


# ---- what was asked: the request record ------------------------------------------------
# A kept output can only be judged against the request that produced it, so
# every run records what was actually sent — from the run driver's Plan (the
# prompt the filled workflow actually held, read back from the graph at plan
# time, and the settings that reached the workflow) or, for an action, from
# the job result's `used` entries (the handler's own record of the same
# facts). Nothing here reads a recipe or a workflow file after the fact: if
# it was not captured at send time, it is not recorded.

def _request_from_plan(case, plan) -> dict:
    used = plan.used or {}
    sent = plan.sent or {}
    size = None
    if used.get("width") is not None and used.get("height") is not None:
        size = [used["width"], used["height"]]
    # What `sent` does not carry was not sent: a workflow whose kind takes
    # no text prompt (denoise, mesh, refine) fills no prompt values, so
    # its record says None — never the composed text, which the run
    # composed but no model ever saw (issue #629). A prompt a run did
    # send stands exactly as sent, an empty one as the empty string it
    # was: None and "" are different facts and the record keeps them so.
    req = {"prompt": sent.get("prompt"),
           "negative": sent.get("negative"),
           "seed": used.get("seed"), "size": size,
           "workflow": plan.workflow.get("id"),
           "models": list((plan.workflow.get("models") or {}).get("files") or []),
           "settings": {k: v for k, v in used.items() if k not in ("seed", "width", "height")}}
    if getattr(plan, "streams_excluded", None):
        req["streams_excluded"] = list(plan.streams_excluded)
    if getattr(plan, "refs_used", None):
        # What the run was fed, and who chose each ref (issue #766): a
        # judged output can be read against the references it was shown.
        req["refs"] = [dict(r) for r in plan.refs_used]
    if getattr(plan, "refs_dropped", None):
        req["refs_dropped"] = [dict(r) for r in plan.refs_dropped]
    return req


def _request_from_result(spec: dict, result: dict, setups: list | None = None) -> dict:
    """An action case's request, from the job result: the first `used`
    entry is the judged output's own record (later pictures in one job
    share its composition). Actions that send no text prompt (a mesh
    build) record their action and args, plus any setup jobs' requests —
    that is what was asked, honestly, for those."""
    used = result.get("used") or []
    first = used[0] if used and isinstance(used[0], dict) else {}
    settings = dict(first.get("settings") or {})
    size = None
    if settings.get("width") is not None and settings.get("height") is not None:
        size = [settings.pop("width"), settings.pop("height")]
    seed = first.get("seed")
    if seed is None:
        seed = result.get("seed")
    req = {"action": spec["action"], "args": dict(spec.get("args") or {}),
           "prompt": first.get("prompt"), "negative": first.get("negative"),
           "seed": seed, "size": size, "workflow": first.get("workflow"),
           "models": [], "settings": settings}
    if first.get("note"):
        # How the output was made, in the run's own words — the variant's
        # exact colour change records here that no model ran.
        req["note"] = first["note"]
    if first.get("streams_excluded"):
        # The run left streams out of its subject (issue #744): the ledger
        # request names them beside the prompt, so an ablated case result
        # is attributable and never reads as a whole-subject one.
        req["streams_excluded"] = list(first["streams_excluded"])
    if first.get("refs"):
        # What the action's run was fed, and who chose each ref (issue
        # #766), carried from the made picture's own record.
        req["refs"] = list(first["refs"])
    if first.get("refs_dropped"):
        req["refs_dropped"] = list(first["refs_dropped"])
    if setups:
        req["setups"] = setups
    return req


# ---- what it was given: the input record ----------------------------------------------
# A kept output can only be judged against what produced it, and for most
# cases that includes media: the card an edit rewrote, the guide a redraw
# had to follow, the views a mesh was built from. Every run records the
# media it consumed — for a workflow case, the fixture files it is fed
# (known from its definition, and the very files the driver sends); for an
# action, the media its setup jobs made and fed forward. The runner keeps copies
# of the files (smoke/artifacts.py) because the fixtures live in the
# sweep's scratch area and an action's pictures in its scratch game: what
# the page later shows must be what THIS run ate, not a fixture a later
# sweep rebuilt.

def _fixture_role(kind: str, name: str) -> str:
    """What one fixture was to a workflow run, in plain words."""
    if name.startswith("card"):
        # The card at any drawn size (card, card512, card1024) is the
        # test card — the same words review.py's fallback uses.
        return "The test card"
    if name == "guide" or name == "guide_strip":
        return "The guide it had to follow"
    if name == "mask":
        return "The mask"
    if name == "grass":
        return "The first material"
    if name == "stone":
        return "The second material"
    if name == "figure_mesh":
        return "The mesh it worked on"
    if name in ("blocks", "fake", "speckled", "tones", "review"):
        # The seeded givens of the picture-operation cases.
        return "The picture it worked on"
    if name.startswith("view_"):
        return f"The {name[5:]} view"
    if name == "silhouette":
        return {"mesh": "The picture it built from",
                "refine": "The picture it refined from",
                "video": "The first frame"}.get(kind, "The picture it started from")
    return name.replace("_", " ")


def _workflow_inputs(case, fixture_paths: dict) -> list:
    """The (role, file) pairs a workflow case feeds, in feeding order:
    its pictures, then its mask, then its mesh."""
    spec = case.run
    kind = spec["driver_kind"]
    fed = [(_fixture_role(kind, n), fixture_paths[n]) for n in spec["pictures"]]
    if spec["mask"]:
        fed.append((_fixture_role(kind, "mask"), fixture_paths[spec["mask"]]))
    if spec["mesh"]:
        fed.append((_fixture_role(kind, spec["mesh"]), fixture_paths[spec["mesh"]]))
    return fed


def _front_picture_input(spec: dict, result: dict, game_root: Path):
    """The input a smooth run's own front picture makes (issue #2049):
    the (role, file) pair the run records for it, or None. The smooth
    action builds its body from the front picture it made, and the
    review judges the body against the picture the build read — the
    comparator the smooth prompt's scenario, clay note and inventory
    charge all name — so the run records that picture as a reference.
    A result that names no front picture records none, and its review
    keeps the shape it had."""
    if spec.get("action") == "smooth" and result.get("front"):
        return ("The picture it built from", game_root / str(result["front"]))
    return None


def _setup_role(spec: dict, setup: dict) -> str:
    """The role a setup job's output carries in the run's input record
    (issue #2051): what the thing IS to the action that consumed it,
    in the review's own terms — the subject's approved picture a body
    is built from and an edit draws on, the built body an edit
    refined a copy of — not the queue mechanics that produced it
    ("made by a setup job"), which told the reviewer nothing about
    what they were looking at. A setup whose product has no such
    plain name in the judged action's terms keeps the standing
    words."""
    action, run = spec.get("action"), setup.get("run")
    if run == "generate" and action in ("body", "edit"):
        return "The subject's approved picture"
    if run == "body" and action == "edit":
        return "The subject's built body, the mesh the edit refined a copy of"
    return "Made by a setup job, then fed to this action"


def _action_inputs(studio: _Studio, fed: list) -> list:
    """The (role, file) pairs an action case's judged run works from:
    what its setup jobs made and fed forward — the tile pictures a Wang
    run blends, the still a body is built from, the key picture a flat
    animation animates — collected in `fed` while the setups ran, in
    feeding order, each path once. (The step walk also approves pictures
    on earlier steps to get the subject to the action's step; those are
    the walk's scaffolding, not the action's inputs, and are not
    recorded.) Paths are the game's own, relative like the outputs';
    the runner keeps copies."""
    root = studio.game.root
    seen: set[str] = set()
    out: list = []
    for role, rel in fed:
        if not rel or str(rel) in seen:
            continue
        seen.add(str(rel))
        out.append((role, root / str(rel)))
    return out


# ---- workflow cases -------------------------------------------------------------------

def _run_workflow_case(case, game, client, fixture_paths: dict, out_root: Path,
                       cancelled=None, seed: int | None = None) -> tuple[dict, list[Path]]:
    """Run one workflow case; returns the verdict and the output files it was
    based on (the runner keeps those — see smoke/artifacts.py).

    `seed` defaults to the smoke seed (cases.SEED): a smoke run is one fixed
    repetition. The benchmark runner passes its own fixed seed list, one seed
    per repetition of the same case — the case definition (and so its
    fingerprint) does not cover the seed, exactly as it does not here."""
    from depthdriver.drivers import run as runner

    spec = case.run
    folder = out_root / case.workflows[0]
    images = [fixture_paths[n] for n in spec["pictures"]]
    if spec["driver_kind"] == "review":
        from depthdriver.drivers.review import comfy_asker

        ask = comfy_asker(game, client=client, workflow=spec["workflow"], key="",
                          cancelled=cancelled)
        reply = ask(images[0], spec["prompt"])
        outs: list[Path] = []
        if (reply or "").strip():
            # The answer is the output: keep it as text so a person can read
            # what the model actually said, not just its length.
            folder.mkdir(parents=True, exist_ok=True)
            note = folder / "reply.txt"
            note.write_text(reply.strip() + "\n", encoding="utf-8")
            outs = [note]
        # The ask is the request, verbatim — the review driver sends the
        # given prompt unchanged (drivers/run.py forces it), with the test
        # card as its picture.
        from depthdriver import shipcatalog as catalog

        row = catalog.workflow(spec["workflow"]) or {}
        verdict = verdicts.judge_review(reply, expect=spec.get("expect"))
        verdict["request"] = {"prompt": spec["prompt"], "negative": None, "seed": None,
                              "size": None, "workflow": spec["workflow"],
                              "models": list((row.get("models") or {}).get("files") or []),
                              "settings": {}}
        return verdict, outs
    plan = runner.run(game, spec["driver_kind"], client=client, dest=folder,
                      workflow=spec["workflow"], type_id="item", step="art",
                      seed=cases_mod.SEED if seed is None else seed, images=images or None,
                      mask=fixture_paths[spec["mask"]] if spec["mask"] else None,
                      mesh=fixture_paths[spec["mesh"]] if spec["mesh"] else None,
                      seconds=spec["seconds"], size=spec["size"], prompt=spec["prompt"],
                      negative=spec.get("negative"), solo=bool(spec.get("solo")),
                      cancelled=cancelled)
    out = plan.dest
    request = _request_from_plan(case, plan)

    def done(verdict: dict, outs: list) -> tuple[dict, list]:
        verdict["request"] = request
        return verdict, outs

    if case.judge == "tile":
        return done(verdicts.judge_tile(out, expect_size=spec["size"]), [out])
    if case.judge == "card":
        judged = verdicts.judge_card(out, expect=spec.get("expect"))
        # The contents read (issue #2340) folds its measurements into
        # the entry beside the card judge's own: the recorded verdicts
        # for count, pairing and fill stand on them at review time.
        judged["measurements"].update(
            verdicts.judge_contents(out, expect=spec.get("expect")))
        return done(judged, [out])
    if case.judge == "contents":
        # The declared-contents read (issue #2958): the SD reference
        # stills declare the card's four shapes in their colours, and
        # the contents read decides the verdict — count, pairing and
        # fill — where it used to be folded in as measurements only.
        return done(verdicts.judge_declared_contents(
            out, expect=spec.get("expect"), expect_size=spec["size"],
            color=case.color), [out])
    if case.judge == "figure":
        return done(verdicts.judge_figure(out, expect_size=spec["size"]), [out])
    if case.judge == "guide":
        return done(verdicts.judge_guide(fixture_paths["guide"], out, color=case.color), [out])
    if case.judge == "denoise":
        return done(verdicts.judge_denoise(images[0], out), [out])
    if case.judge == "inpaint":
        # The input card and the mask fixture are the verdict's material
        # alongside the output: adherence is a comparison, not a look.
        return done(verdicts.judge_inpaint(images[0], fixture_paths[spec["mask"]], out,
                                           expect_size=spec["size"]), [out])
    if case.judge == "wangmask":
        return done(verdicts.judge_wangmask(images[0], images[1], fixture_paths[spec["mask"]],
                                            out, expect_size=spec["size"]), [out])
    if case.judge == "anim":
        return done(verdicts.judge_anim(out, frames=int(spec.get("frames") or 4),
                                        expect_size=spec["size"]), [out])
    if case.judge == "frames":
        return done(verdicts.judge_frames(fixture_paths["guide"], out,
                                          frames=int(spec.get("frames") or 4),
                                          expect_size=spec["size"]), [out])
    if case.judge == "mesh":
        # A workflow mesh/refine case is judged on the one-body result
        # too — nothing else judges these routes' output. (The action
        # cases below keep the measurements-only reading; their drivers
        # gate the shape they build.) A refine case is judged against
        # the body it was fed as well (spec["mesh"]): the change is
        # its claim, and an unchanged return must not pass (issue
        # #1071). Mesh cases feed no mesh, so their reading is
        # unchanged.
        return done(verdicts.judge_mesh(
            out, one_body=True,
            before=fixture_paths[spec["mesh"]] if spec["mesh"] else None), [out])
    if case.judge == "matte":
        from depthdriver.smoke.matte import judge_matte

        return done(judge_matte(out), [out])
    if case.judge == "mask":
        return done(verdicts.judge_mask(out, expect_size=spec["size"]), [out])
    if case.judge == "pose":
        return done(verdicts.judge_pose(out, expect_size=spec["size"]), [out])
    if case.judge == "depth":
        # The fed picture is the verdict's material alongside the map:
        # the depth reading is a comparison, not a look.
        return done(verdicts.judge_depth(images[0], out, expect_size=spec["size"]), [out])
    if case.judge == "audio":
        return done(verdicts.judge_audio(out, expect_seconds=spec.get("seconds")), [out])
    if case.judge == "video":
        made = sorted(p for p in folder.iterdir() if p.is_file()) if folder.is_dir() else []
        if made:
            return done(_video_verdict(made[0].stat().st_size), made)
        return done(_fail("the run saved no video file"), [])
    judged = verdicts.judge_picture(out, expect_size=spec["size"], color=case.color)
    return done(judged, [out])


def run_workflow_case(*args, **kwargs):
    """The judged workflow-case run bench is allowed to call (issue #971).

    The smoke sweep keeps using ``_run_workflow_case``. This looks
    that function up when it is called, so a test that replaces the
    private function still reaches a bench run.
    """
    return _run_workflow_case(*args, **kwargs)


# ---- action cases (through the studio API, the way a person drives it) ---------------

def _sample(fd: dict):
    """A value that satisfies one step field (the test suites' walk, in shipped form).

    Prose fields get real words, never a "{label} sample" placeholder:
    the studio speaks a step's prose fields into the asks of the
    generations that step feeds — a body step's shape into its still's
    ask, an overview's light and music into its picture's — so a
    placeholder here is not scaffolding the machinery reads, it is
    words a model is asked to draw (issue #1766: "Body shape sample"
    rode in the body cases' asks, "Light sample" and "Music sample"
    in the biome overview's). The words are deliberately plain: they
    describe nothing a case could be judged on. A case that proves a
    field's words pins real data for it (the generate case's Look, the
    body cases' shape); this fill is the floor under the steps a walk
    merely passes through."""
    kind, opts = fd.get("kind"), fd.get("options") or []
    if kind == "long":
        return "Plain and ordinary, with nothing unusual about it."
    if kind == "text":
        return "plain and ordinary"
    if kind == "number":
        for k in ("default", "min"):
            if fd.get(k) is not None:
                return fd[k]
        return 1
    if kind == "choice":
        return fd.get("default") or (opts[0] if opts else "x")
    if kind == "multi":
        return sorted(set(fd.get("default") or opts[:1]) | set(fd.get("must") or []))
    if kind == "bool":
        return True
    if kind == "color":
        return "#a0b0c0"
    if kind == "list":
        return ["one"]
    if kind == "table":
        return [{c["key"]: _sample(c) for c in fd.get("columns") or []}]
    if kind == "group":
        return _sample_group(fd)
    return "x"


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _sample_group(fd: dict) -> dict:
    """Fill a group's fields. A bound pair (`front_head_min` / `front_head_max`)
    that samples to a single number is not a range — no measurement can land
    inside one point — so a collapsed pair is widened around its value. The
    walk fills forms for a build to satisfy; a pinned band (the bands group's
    fields carry no defaults, so both ends sampled to 1) fails every build
    for a reason that says nothing about the build."""
    data = {c["key"]: _sample(c) for c in fd.get("fields") or []}
    for key, value in list(data.items()):
        if not key.endswith("_min") or not _is_number(value):
            continue
        hi_key = key[:-len("_min")] + "_max"
        hi = data.get(hi_key)
        if _is_number(hi) and value >= hi:
            mid = (value + hi) / 2
            half = max(0.5, abs(mid) / 2)
            data[key] = round(mid - half, 4)
            data[hi_key] = round(mid + half, 4)
    return data


class _Studio:
    """The studio API in process (no socket): the same routes the phone uses."""

    def __init__(self, game, client) -> None:
        from depthdriver.studio.server import make_api

        self.api = make_api(game, False)
        self.api.b.comfy_client = client
        self.game = game
        # The watch's yield hook: when it fires, run_job cancels the job in
        # flight. A plain sweep leaves it None and nothing can cancel.
        self.cancelled = None

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        code, out = self.api.handle(method, "/api/studio" + path, body or {})
        if code != 200:
            raise SmokeError(f"{method} {path} gave {code}: {out.get('error') or out}")
        return out

    def subject(self, sid: str) -> dict:
        return self.call("GET", f"/subjects/{sid}")

    def fill(self, sid: str, row: dict) -> None:
        data = {fd["key"]: _sample(fd) for fd in row.get("fields") or [] if fd.get("key")}
        if data:
            self.call("POST", f"/subjects/{sid}/sections/{row['id']}", {"data": data})

    def finish(self, sid: str, step: str) -> None:
        self.call("POST", f"/subjects/{sid}/steps/{step}", {"action": "finish"})

    def open_through(self, sid: str, target: str) -> None:
        """Fill and finish every step before `target`, then fill `target` itself.
        A step that will not finish without a picture (an overview that wants an
        approved still) gets one the way a person would make it: run its first
        picture action and approve what comes back."""
        rows = self.subject(sid)["steps"]
        ids = [r["id"] for r in rows]
        if target not in ids:
            raise SmokeError(f"the subject has no step called {target}")
        for row in rows[:ids.index(target)]:
            if row.get("status") == "done":
                continue
            self.fill(sid, row)
            try:
                self.finish(sid, row["id"])
            except SmokeError:
                self._make_picture(sid, row)
                self.finish(sid, row["id"])
        self.fill(sid, rows[ids.index(target)])

    def _make_picture(self, sid: str, row: dict) -> None:
        for action in ("generate", "icon", "tile"):
            if action not in (row.get("actions") or []):
                continue
            self.run_job(sid, action, row["id"], {})
            pending = [s for s in self.subject(sid).get("stills") or []
                       if s.get("step") == row["id"] and s.get("state") == "pending"]
            if pending:
                for still in pending:
                    self.approve(sid, still["path"])
                if "mesh" in (row.get("needs") or []) and "body" in (row.get("actions") or []):
                    self._make_mesh(sid, row, pending[0]["path"])
                return
        raise SmokeError(f"step {row['id']} would not finish and none of its actions made a picture")

    def _make_mesh(self, sid: str, row: dict, front_path: str) -> None:
        """A step that needs a mesh (a character's body step) finishes only
        with one approved: build it from the picture just approved, the way
        a person walks the step — approve the picture as the front view,
        run the body action, approve the mesh it keeps."""
        self.approve(sid, front_path, view="front")
        self.run_job(sid, "body", row["id"], {"mesh": "hunyuan"})
        pending = [s for s in self.subject(sid).get("stills") or []
                   if s.get("step") == row["id"] and s.get("state") == "pending"
                   and s.get("kind") == "mesh"]
        for still in pending:
            self.approve(sid, still["path"])

    def run_job(self, sid: str, cmd: str, step: str, args: dict, timeout: float = JOB_TIMEOUT) -> dict:
        job = self.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                          "args": args, "ack_soft": True})
        deadline = time.time() + timeout
        cancel_sent = False
        while job.get("status") in ("queued", "running"):
            if time.time() >= deadline:
                # The deadline is the runner's own stop, and a stop it
                # owns: cancel the job before raising, the way the
                # watch's yield path below cancels — a job left running
                # holds its model family and the one-job slot against
                # every case behind it, and its late output can land
                # in a scratch game being rebuilt (issue #1872).
                note = self._cancel_on_timeout(job)
                raise JobTimedOut(f"the {cmd} job did not finish in {int(timeout)} s"
                                  + (f"; {note}" if note else ""))
            if self.cancelled is not None and not cancel_sent and self.cancelled():
                # The watch is yielding (or stopping): cancel our own job.
                # The job's cancel flag rides into the driver's wait, which
                # interrupts the job's own prompt at the server.
                self.call("POST", f"/jobs/{job['id']}/cancel", {})
                cancel_sent = True
            time.sleep(0.5)
            job = self.call("GET", f"/jobs/{job['id']}")
        if job.get("status") == "cancelled":
            raise CaseInterrupted(f"the {cmd} job was cancelled before it finished")
        if job.get("status") != "done":
            raise JobFailed(f"the {cmd} job ended {job.get('status')}: {job.get('error') or 'no reason given'}", job)
        return job

    def _cancel_on_timeout(self, job: dict) -> str | None:
        """Cancel a job that reached its timeout, and wait briefly for
        the cancel to land: the job's status leaving queued/running is
        what frees its model family and the one-GPU-job slot, so the
        next case is not refused for this one's overrun (issue #1872).
        The cancel is the studio's own (the same POST the watch's
        yield path sends), which interrupts the job's prompt at the
        server. Returns None when the cancel landed; otherwise plain
        words saying it did not, which ride the timeout's message — a
        cancel that failed is named, never hidden."""
        try:
            self.call("POST", f"/jobs/{job['id']}/cancel", {})
        except SmokeError as exc:
            return f"its cancel was refused: {exc}"
        deadline = time.time() + CANCEL_TIMEOUT
        while True:
            try:
                job = self.call("GET", f"/jobs/{job['id']}")
            except SmokeError as exc:
                return f"its state could not be read after the cancel: {exc}"
            if job.get("status") not in ("queued", "running"):
                return None
            if time.time() >= deadline:
                return "it was still running when the wait for its cancel ended"
            time.sleep(0.5)

    def approve(self, sid: str, path: str, view: str | None = None) -> None:
        body = {"path": path, "state": "approved"}
        if view:
            body["view"] = view
        self.call("POST", f"/subjects/{sid}/stills", body)


def _judge_picture_spread(case, kept: list[Path], outs: list) -> dict:
    """Judge every picture a pick case's run made and keep the best
    (issue #487): the case declares `pick: best`, so its verdict is the
    best variant's, not the first one's. Best is ranked on the picture
    judge's own readings — a pass before a fail, then the most actually
    drawn (elsewhere_share, the share of the picture that differs from
    its most common colour: the flat-field measure of issue #485, where
    an empty field reads under a percent or two and a real drawing far
    above it), then the widest brightness spread, then the earliest —
    so the pick is a fact about the pictures, not about the order they
    happened to be made in beyond the last tiebreak. The whole spread
    is recorded in the verdict's measurements — how many variants, each
    one's verdict and drawn share, and which was picked — and the
    picked picture's own path rides on the verdict as `picked`, for
    the runner to approve on the subject the way a person's pick does."""
    judged = [verdicts.judge_picture(p, color=case.color) for p in kept]

    def rank(i: int) -> tuple:
        m = judged[i].get("measurements") or {}
        return (0 if judged[i]["verdict"] == "pass" else 1,
                -float(m.get("elsewhere_share") or 0.0),
                -float(m.get("brightness_std") or 0.0),
                i)

    best = min(range(len(judged)), key=rank)
    verdict = judged[best]
    verdict["measurements"] = {**verdict["measurements"],
                               "spread_candidates": len(judged),
                               "spread_verdicts": [j["verdict"] for j in judged],
                               "spread_elsewhere_share": [
                                   (j.get("measurements") or {}).get("elsewhere_share")
                                   for j in judged],
                               "spread_picked": best}
    verdict["picked"] = outs[best] if best < len(outs) else None
    return verdict


def _fail(problem: str) -> dict:
    """A bare fail verdict — the run produced nothing to judge."""
    return {"verdict": "fail", "measurements": {}, "problems": [problem],
            "notProven": []}


def _video_verdict(size: int) -> dict:
    """The video judge's verdict, one shape for both benches that
    reach it (a workflow case's saved clip, an action's kept film):
    existence is all the machine side certifies — the verdict is
    unjudged, the clip's size is the measurement, and the motion
    between the review's sampled frames is named unproven."""
    return {"verdict": "unjudged", "measurements": {"bytes": size},
            "problems": [], "notProven": ["Whether the clip's motion is smooth, well timed or holds together between sampled moments — no machine check judges video; the VL review that follows sees still frames sampled to span the movement, never the motion itself, and hears no sound."]}


def _action_verdict(case, studio: _Studio, result: dict,
                    seeded: dict | None = None) -> tuple[dict, list[Path]]:
    """Judge an action case's result; returns the verdict and the output
    files it was based on (the pictures the action saved, the mesh it kept,
    a Wang run's tileset alongside its sheet). `seeded` maps the case's
    declared input arguments to the fixture files the runner fed in —
    the picture-operation judges compare the output against its input."""
    root = studio.game.root
    action = case.run["action"]
    seeded = seeded or {}
    if not result.get("ok"):
        return _fail(f"the action reported not-ok: {result.get('reason') or 'no reason given'}"), []
    if case.judge == "check":
        # A check action (proportion): the handler's ok above is the
        # first gate; the judge measures the seeded picture itself and
        # holds the report to its own reading (issue #1073).
        source = seeded.get("image")
        if source is None:
            return _fail("the case fed no picture to measure the check against"), []
        return verdicts.judge_check(result, image=source,
                                    data=case.run.get("data") or {}), []
    if case.judge == "correct":
        out = result.get("out")
        if not out:
            return _fail("the action saved no patched workflow"), []
        expect = case.run.get("expect") or {}
        return verdicts.judge_correct(root / out, gain=str(expect.get("gain") or ""),
                                      negative_gain=str(expect.get("negative_gain") or "")), [root / out]
    if case.judge == "preview":
        out = result.get("out")
        if not out:
            return _fail("the action saved no preview sheet"), []
        before = root / result["before"] if result.get("before") else None
        after = root / result["after"] if result.get("after") else None
        return verdicts.judge_preview(before, after, root / out), [root / out]
    # The report actions: the result itself is the verdict's material —
    # a checker's reading, a probe's report, a loop's own outcome, a
    # stored description, the exported file. The handler's ok above is
    # each one's gate, the way it is for the proportion check.
    if case.judge == "mesh-check":
        return verdicts.judge_mesh_check(result), []
    if case.judge == "report":
        return verdicts.judge_report(result), []
    if case.judge == "tune":
        # A tune that passes on the first review registers nothing —
        # no edit was needed — so an empty kept list is a pass shape
        # here, not the missing-output failure below.
        kept = [root / a["path"] for a in result.get("added") or [] if a.get("path")]
        return verdicts.judge_tune(result), kept
    if case.judge == "reviewed":
        return verdicts.judge_reviewed(result), []
    if case.judge == "describe":
        return verdicts.judge_describe(result), []
    if case.judge == "export":
        out = result.get("export")
        if not out:
            return _fail("the action wrote no export"), []
        return verdicts.judge_export(root / out), [root / out]
    if case.judge == "video":
        # Preview-run's kept product is the film the handler made,
        # named on the result as its video: the video judge's
        # division, the workflow video cases' own shape — existence
        # certified, content to the review's sampled frames (issue
        # #1988; without this branch the case fell through to the
        # picture judge, which cannot decode a film).
        video = result.get("video")
        if not video:
            return _fail("the action saved no video file"), []
        film = root / video
        if not film.is_file():
            return _fail("the action saved no video file"), []
        return _video_verdict(film.stat().st_size), [film]
    if case.judge == "mesh":
        glb = result.get("glb")
        if not glb:
            return _fail("the action kept no mesh"), []
        # The edit action's result names the body it refined (source);
        # its verdict reads the kept copy against that body, the way
        # the workflow refine cases are read against their fixture
        # (issue #1071). A result without a source on record — the
        # body/smooth actions, older results — keeps the plain
        # mesh reading.
        before = root / result["source"] if result.get("source") else None
        return verdicts.judge_mesh(
            root / glb,
            before=before if before is not None and before.is_file() else None), [root / glb]
    outs = result.get("outs") or [a["path"] for a in result.get("added") or [] if a.get("path")]
    if not outs:
        what = "sound" if case.judge == "audio" else "picture"
        return _fail(f"the action saved no {what}"), []
    kept = [root / o for o in outs]
    first = kept[0]
    if case.judge == "audio":
        # The asked length rides in the run's own record (the first
        # used entry's settings — the same read _request_from_result
        # makes), so the judge can hold the return against the ask.
        used = result.get("used") or []
        first_used = used[0] if used and isinstance(used[0], dict) else {}
        asked = (first_used.get("settings") or {}).get("seconds")
        return verdicts.judge_audio(first, expect_seconds=asked), kept
    if case.judge == "tile":
        judged = verdicts.judge_tile(first)
        seam = result.get("seam") or {}
        judged["measurements"].update({f"action_seam_{k}": v for k, v in seam.items()})
        if seam.get("verdict") == "seam" and judged["verdict"] != "fail":
            judged["verdict"] = "fail"
            judged["problems"].append("the action's own seam check reports a visible seam")
        return judged, kept
    if case.judge == "wang":
        # The join read (issue #2357, slice 2) folds in when the run
        # recorded the set it made — its kind and tile size; a result
        # carrying neither keeps the picture verdict alone.
        kind = str(result.get("kind") or "")
        size = result.get("size")
        if kind and isinstance(size, int) and size > 0:
            judged = verdicts.judge_wang(first, kind=kind, size=size,
                                         columns=result.get("columns"))
        else:
            judged = verdicts.judge_picture(first)
        judged["measurements"].update({"tiles": result.get("tiles"), "columns": result.get("columns")})
        layout = str(case.run["args"].get("layout") or "sheet")
        if layout in ("terrain", "both"):
            tres = result.get("tileset")
            if not tres or not (root / tres).is_file():
                judged["verdict"] = "fail"
                judged["problems"].append("the Wang run wrote no Godot tileset file")
            elif (root / tres) not in kept:
                kept.append(root / tres)
        return judged, kept
    if case.judge == "downsheet":
        # The flatanim sheet: judged as the strip the handler packed,
        # against the strip spec the handler recorded in its result.
        return verdicts.judge_sheet(first, spec=result.get("sheet_spec"),
                                    frames=int(case.run["args"].get("frames") or 0)), kept
    if case.judge == "sheet":
        # The sheet action: one packed sheet per approved clip, each
        # judged as the sheet it is against the per-clip spec the
        # handler recorded in its result ("frames"), the clip resolved
        # by matching the kept file against the recorded sheet paths
        # ("sheets") exactly — no filename is parsed. The case
        # declares no frame ask (its args are empty): the ask the
        # packing answers is the clip's own frame count, so the
        # spec's count stands as the ask. That makes the sheet
        # judge's count check the handler's word against itself; what
        # bites is the file — the sheet's own pixels against the
        # spec's geometry, and every cell read for a whole figure.
        # (A handler that packed a subset of a clip and recorded the
        # subset's count is trusted exactly as far as flatanim's
        # recorded strip spec already is.) A kept file no recorded
        # sheet names is judged with no spec, and the sheet judge
        # fails it honestly for exactly that. Each clip's verdict
        # folds into the one: a failure anywhere fails the case, and
        # every problem and measurement carries its clip's name.
        sheets = result.get("sheets") or {}
        frames_meta = result.get("frames") or {}
        clip_of = {rel: clip for clip, rel in sheets.items()}
        folded = None
        for rel, path in zip(outs, kept):
            clip = clip_of.get(rel)
            spec = frames_meta.get(clip) if clip else None
            judged = verdicts.judge_sheet(
                path, spec=spec, frames=int((spec or {}).get("count") or 0))
            name = clip or path.name
            judged["problems"] = [f"{name}: {p}" for p in judged["problems"]]
            judged["measurements"] = {f"{name}_{k}": v
                                       for k, v in judged["measurements"].items()}
            if folded is None:
                folded = judged
                continue
            folded["problems"].extend(judged["problems"])
            folded["measurements"].update(judged["measurements"])
            folded["notProven"] = list(dict.fromkeys(
                folded["notProven"] + judged["notProven"]))
            if judged["verdict"] == "fail":
                folded["verdict"] = "fail"
            elif folded["verdict"] != "fail" and judged["verdict"] != "pass":
                folded["verdict"] = judged["verdict"]
        if folded is None:
            return _fail("the action saved no sheet"), kept
        return folded, kept
    # The programmatic picture operations: each is judged on its own
    # effect, against the known input the runner seeded (see cases.py).
    expect = case.run.get("expect") or {}
    canvas = int(studio.game.export.get("canvas_px") or 0)
    source = seeded.get("image")
    if case.judge == "pixel":
        return verdicts.judge_pixel(first, expect_size=(canvas, canvas)), kept
    if case.judge == "frame":
        return verdicts.judge_frame(first, canvas=(canvas, canvas)), kept
    if case.judge == "majority":
        return verdicts.judge_majority(source, first, cells=int(case.run["args"].get("to") or 0),
                                       speckle=tuple(expect.get("speckle") or ())), kept
    if case.judge == "palette":
        return verdicts.judge_palette(source, first, case.run.get("palette") or []), kept
    if case.judge == "unfake":
        return verdicts.judge_unfake(first, grid=result.get("grid") or {},
                                     expect=tuple(expect.get("grid") or ())), kept
    if case.judge == "lone":
        judged = verdicts.judge_lone(source, first,
                                     planted=[tuple(p) for p in expect.get("planted") or []],
                                     spared=tuple(expect.get("spared") or ()))
        judged["measurements"]["cleaned"] = result.get("cleaned")
        if result.get("cleaned") != expect.get("cleaned"):
            judged["verdict"] = "fail"
            judged["problems"].append(f"the cleanup reports {result.get('cleaned')} pixels cleaned — "
                                      f"the input plants exactly {expect.get('cleaned')} strays")
        return judged, kept
    if case.judge == "outline":
        # The expectation is the case's, declared in its expect —
        # never the run's own reported facts (issue #1073).
        return verdicts.judge_outline(source, first,
                                      outline_hex=str(expect.get("outline") or ""),
                                      pixels=int(expect.get("pixels") or 0)), kept
    if case.judge == "shades":
        # The judge repaints by the case's table, the run's report held to it (issue #1073).
        return verdicts.judge_shades(source, first, steps=expect.get("steps") or {},
                                     reported=result.get("shades") or {}), kept
    if case.judge == "normal":
        return verdicts.judge_normal(source, first), kept
    if case.judge == "material":
        roles = [a.get("map") for a in result.get("added") or []]
        return verdicts.judge_material(source, kept, roles), kept
    if case.judge == "guide":
        # A guide redraw is judged against the guide it was fed — the
        # seeded input — the way its workflow case is.
        if source is None:
            return _fail("the case fed no guide to judge the drawing against"), kept
        return verdicts.judge_guide(source, first, color=case.color), kept
    if case.run.get("pick") == "best":
        # A pick case runs a spread of variants in one pass and is
        # judged on the best of them (issue #487) — every variant is
        # judged, and the first one's luck decides nothing.
        return _judge_picture_spread(case, kept, outs), kept
    if case.judge == "cutout":
        # The cutout read (issue #2954): the stack judged as a picture,
        # and the rig the handler recorded held to the parts the case
        # declared — the parser is the driver's own, so the words the
        # case declares are the words the rig was asked for. A result
        # carrying no parts record (the practice backend) keeps the
        # picture verdict alone.
        from depthdriver.drivers import cutout as cutout_driver

        declared = cutout_driver.parse_parts(case.run["args"].get("parts"))
        return verdicts.judge_cutout(result, kept, root=root,
                                     declared=declared, color=case.color), kept
    if case.judge == "overlay":
        # The overlay read (issues #2357 slice 3, #2955): the first
        # facing judged as a picture with the seat read folded — the
        # placement the action recorded applying, against the judged
        # picture's silhouette — and every facing held to the seat
        # the case declared and to the other facings. A run that
        # recorded no placement (the restacked sheets, the practice
        # backend) folds nothing, and the entry carries no seat read.
        return verdicts.judge_overlay(
            first, kept, placements=result.get("placements") or [],
            expect=case.run.get("expect") or {}, color=case.color), kept
    if case.judge == "contents":
        # The variant action's card (issue #2958): judged by the card
        # judge, the deciding form its workflow siblings carry — each
        # region's centre held to the expected colours, the circle to
        # the named change — with the contents read deciding beside
        # it. The old verdict was judge_picture with the contents read
        # folded in as measurements only.
        return verdicts.judge_declared_contents(
            first, expect=case.run.get("expect"), color=case.color,
            card=True), kept
    return verdicts.judge_picture(first, color=case.color), kept


def _run_picture_op_case(case, game, out_root: Path) -> tuple[dict, list[Path]]:
    """One picture op case (issue #1078): the op run in-process over the
    case's planted picture (fixtures.PICTURES), through the registry —
    the grid op cases' footing with planted pictures in place of the
    grid. A path setting that names planted material (@planted, or an
    auxiliary picture like @other) is written into the scratch game
    first and the setting rewritten to the written file's game-relative
    path, so the op reads the very picture the case plants. The kept
    output is the op's first returned picture."""
    from depthdriver.ops import chains as ops_chains
    from depthdriver.ops.core import Context, builtin_ops

    spec = case.run
    op = builtin_ops()[spec["op"]]
    material = spec["planted"]
    scale = int(material.get("scale") or 1)
    if "frames" in material:
        images = [fixtures.picture_from_rows(rows, scale)
                  for rows in material["frames"]]
    else:
        images = [fixtures.picture_from_rows(material["planted"], scale)]
    settings = dict(spec["settings"])
    for key, value in list(settings.items()):
        if isinstance(value, str) and value.startswith("@"):
            name = value[1:]
            rows = material["planted"] if name == "planted" else material[name]
            rel = f"smoke-op/{spec['fixture']}-{name}.png"
            dest = Path(game.root) / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            fixtures.picture_from_rows(rows, scale).save(dest)
            settings[key] = rel
    result = ops_chains.run_op(op, images, Context.for_game(game), settings)
    folder = out_root / artifacts_mod.case_key(case.id)
    folder.mkdir(parents=True, exist_ok=True)
    kept: list[Path] = []
    if result.items and hasattr(result.items[0], "save"):
        out_path = folder / "result.png"
        result.items[0].save(out_path)
        kept.append(out_path)
    verdict = verdicts.judge_op(result, spec["expect"], scale=scale)
    verdict["request"] = {"op": spec["op"], "fixture": spec["fixture"],
                          "settings": dict(spec["settings"])}
    return verdict, kept


def _run_op_case(case, game, out_root: Path) -> tuple[dict, list[Path]]:
    """One op case: the op run in-process over the case's planted grid.
    An op is programmatic — no ComfyUI job, no model — so its run is the
    registry call itself, fed the planted grid as a one-pixel-per-cell
    picture (white cells filled, the ops' own reading of a region map)
    and judged by exact grid equality. The kept outputs are the op's own
    output picture and, for marching-squares, the wang TileSet file the
    dressed grid feeds."""
    from depthdriver.imaging import marching, rewrite, wang
    from depthdriver.ops import chains as ops_chains
    from depthdriver.ops.core import Context, builtin_ops

    spec = case.run
    if "fixture" in spec:
        return _run_picture_op_case(case, game, out_root)
    op = builtin_ops()[spec["op"]]
    planted = spec["planted"]
    picture = rewrite.grid_to_picture(planted, first=(24, 24, 28),
                                      second=(255, 255, 255), cell=1)
    result = ops_chains.run_op(op, [picture], Context.for_game(game), dict(spec["settings"]))
    data = result.data or {}
    got = data.get("grid")
    folder = out_root / artifacts_mod.case_key(case.id)
    folder.mkdir(parents=True, exist_ok=True)
    kept: list[Path] = []
    if result.items:
        out_path = folder / "result.png"
        result.items[0].save(out_path)
        kept.append(out_path)
    # The marching-squares case's scenario claims the wang TileSet file
    # the dressed grid feeds: the text is made before the verdict so the
    # judge reads the very file the case then keeps (issue #1077 — the
    # file was written and counted for years, but no verdict read it).
    ts_text = None
    tileset = None
    if spec["op"] == "marching-squares" and got is not None:
        ts_text = marching.tileset_for(got, "res://smoke/marching-tileset.png", 32,
                                       "first", "second")
        tileset = {"text": ts_text, "size": 32,
                   "tiles": len(wang.masks("wang-corner-16")),
                   "terrains": ("first", "second")}
    verdict = verdicts.judge_grid(got, spec["expect"], planted=planted, tileset=tileset)
    if spec["op"] == "layout-rules":
        # The brick's own report rides in the measurements: how much the
        # run changed, and for the composed cleanup brick each stage's
        # share of it by brick name — a stage that stopped working is
        # visible in the record, not hidden inside a changed total.
        verdict["measurements"]["report_changed"] = data.get("changed")
        stages = {p["brick"]: p["changed"] for p in data.get("passes") or [] if "brick" in p}
        if stages:
            verdict["measurements"]["stages"] = stages
    if ts_text is not None:
        ts_path = folder / "tileset.tres"
        ts_path.write_text(ts_text, encoding="utf-8")
        kept.append(ts_path)
    verdict["request"] = {"op": spec["op"], "brick": spec["brick"], "grid": spec["grid"],
                          "seed": spec["seed"], "settings": dict(spec["settings"])}
    return verdict, kept


def _run_command_case(case, base: Path, out_root: Path) -> tuple[dict, list[Path]]:
    """One command case: export-dataset, in-process, on its OWN scratch
    game (under base/command). The case plants one approved picture and
    one rejected picture, writes the dataset, and the manifest is judged
    for its accounting — an accounting that counts every subject in the
    store it exports, so the shared sweep store would charge it for
    whatever earlier cases planted there (issue #1755: run after any
    picture-planting case, the case failed on subjects it never made).
    Its own store starts empty whatever ran before it. No model and no
    ComfyUI job — the same footing as an op case. The store is closed
    before returning: it is SQLite, and the next scratch game cannot
    delete the file on Windows while this process holds it."""
    from PIL import Image

    from depthdriver.core.store import Layout, Store
    from depthdriver.data.dataset import write_dataset

    game = scratch_game(base / "command")
    spec = case.run
    store = Store(game, Layout.real(game))
    try:
        store.create(spec["type"], spec["name"], spec["subject"])
        root = Path(game.root)
        for rel, colour in ((spec["approved"], (220, 60, 60, 255)),
                            (spec["rejected"], (40, 80, 200, 255))):
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            image.paste(colour, (16, 16, 48, 48))
            image.save(path)
        doc = store.load(spec["subject"])
        from depthdriver.core import pictures as picreg
        picreg.add_picture(doc, {"file": spec["approved"], "cmd": "generate",
                                 "state": "approved", "view": "front"})
        picreg.add_picture(doc, {"file": spec["rejected"], "cmd": "generate",
                                 "state": "rejected"})
        store.save(doc, propagate=False)
        folder = out_root / artifacts_mod.case_key(case.id) / "dataset"
        _written, manifest = write_dataset(
            store, folder, name=spec["dataset"], resolution=int(spec["resolution"]),
            no_trigger=bool(spec["no_trigger"]))
        verdict = verdicts.judge_dataset(manifest, spec["expect"], folder)
        verdict["request"] = {"command": spec["command"], "subject": spec["subject"],
                              "approved": spec["approved"], "rejected": spec["rejected"],
                              "resolution": spec["resolution"], "no_trigger": spec["no_trigger"]}
        manifest_path = folder / "manifest.json"
        return verdict, [manifest_path] if manifest_path.is_file() else []
    finally:
        store.close()


def _run_action_case(case, studio: _Studio, fixture_paths: dict) -> tuple[dict, list[Path], list]:
    spec = case.run
    game = studio.game
    restores: list = []
    if spec.get("offer"):
        # The starter template offers most finish actions on no step. A
        # case that declares `offer` lends its action to its step for
        # this run only — the scratch game's type is put back afterwards,
        # so the template itself never changes.
        tdef = (game.types or {}).get(spec["type"]) or {}
        step = next((s for s in tdef.get("steps") or [] if s.get("id") == spec["step"]), None)
        if step is not None and spec["action"] not in (step.get("actions") or []):
            step.setdefault("actions", []).append(spec["action"])
            restores.append(lambda step=step, action=spec["action"]:
                            step["actions"].remove(action))
    if spec.get("palette"):
        # A case may declare the palette its type's style lock carries
        # (the template's carries none); it is set for this run only.
        style = game.config.setdefault("style", {})
        types_map = style.setdefault("types", {})
        old = types_map.get(spec["type"])
        merged = dict(old or {})
        merged["palette"] = [list(c) for c in spec["palette"]]
        types_map[spec["type"]] = merged

        def _restore_palette(types_map=types_map, old=old, type_id=spec["type"]):
            if old is None:
                types_map.pop(type_id, None)
            else:
                types_map[type_id] = old
        restores.append(_restore_palette)
    if spec.get("model"):
        # A case may declare the workflow its action runs with: the
        # models pick for the action's workflow kind is steered to it
        # for this run only (the scratch game is thrown away afterwards,
        # but the pick is restored all the same). The variant case
        # declares its SD repaint workflow this way — the mechanism
        # under test is that workflow's, not whichever the template
        # happens to pick.
        from depthdriver import shipcatalog as core_catalog

        kind = (core_catalog.actions().get(spec["action"]) or {}).get("workflow_kind")
        models = game.config.setdefault("models", {})
        had, old = kind in models, models.get(kind)
        models[kind] = spec["model"]

        def _restore_model(models=models, kind=kind, had=had, old=old):
            if had:
                models[kind] = old
            else:
                models.pop(kind, None)
        restores.append(_restore_model)
    try:
        # The subject's name carries the case's identity, not just its
        # action: one run_cases call shares one scratch game, so two
        # cases for the same action — the action's own case and a
        # territory case, or two territory cases — would both be
        # "Smoke <action>" and the second subject creation would be
        # refused as a duplicate (issue #469). A territory case's id
        # names its type/step, and case ids are unique by construction
        # (derive_cases refuses a shared id), so a name built with the
        # same parts is unique per case too.
        name = f"Smoke {spec['action']}"
        if "@" in case.id:
            name += f" ({spec['type']}/{spec['step']})"
        doc = studio.call("POST", "/subjects", {"type": spec["type"], "name": name})["subject"]
        sid = doc["id"]
        if spec.get("reference"):
            # The case declares the subject's reference picture: a fixture,
            # uploaded through the same route a person's upload takes, so
            # the subject carries a reference the way a real one would —
            # from the start, before its steps are walked.
            import base64

            src = fixture_paths[spec["reference"]]
            studio.call("POST", f"/subjects/{sid}/reference",
                        {"kind": "upload", "filename": src.name,
                         "data": base64.b64encode(src.read_bytes()).decode("ascii")})
        studio.open_through(sid, spec["step"])
        if spec["data"]:
            # The case's declared data plants directly (DD #2874's
            # ruled exception): a case spec is authored in the driver
            # shapes — authored measure rows among them — which the
            # section's field law does not admit (its measures field
            # is the form's picked names), and the reading op's own
            # law validates the plant in plain words at the read. The
            # subject is the case's own, in the run's scratch game.
            stored = studio.api.b.store.load(sid)
            section = stored.setdefault("sections", {}).setdefault(spec["step"], {}).setdefault("data", {})
            section.update(spec["data"])
            studio.api.b.store.save(stored, propagate=False)
        # Seed the case's declared inputs: a fixture (or a saved workflow
        # file) copied into the scratch game's work area, passed to the
        # action as the argument the declaration names.
        args = dict(spec["args"])
        seeded: dict[str, Path] = {}
        backend = studio.api.b
        for arg, source in (spec.get("inputs") or {}).items():
            if str(source).startswith("workflow-file:"):
                src = shared("workflows") / str(source).split(":", 1)[1]
            else:
                src = fixture_paths[source]
            dest = backend.wip() / "gen" / f"smoke-{spec['action']}-{arg}{src.suffix}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            seeded[arg] = dest
            args[arg] = backend.rel(dest)
        setup_requests: list[dict] = []
        fed: list = []
        for setup in spec["setup"]:
            # A setup runs on the step its action belongs to, when the
            # declaration names one — a case whose own step carries no
            # picture action (i2v prepares a seed from an earlier step's
            # approved still) sets up there instead.
            job = studio.run_job(sid, setup["run"], setup.get("step") or spec["step"],
                                 dict(setup.get("args") or {}))
            result = job.get("result") or {}
            if not result.get("ok"):
                raise SmokeError(f"setup {setup['run']} reported not-ok: {result.get('reason') or 'no reason given'}")
            setup_requests.append(_request_from_result(
                {"action": setup["run"], "args": dict(setup.get("args") or {})}, result))
            # What the setup made is what the judged action is fed next;
            # the paths ride along for the input record (see _action_inputs).
            for a in result.get("added") or []:
                if a.get("path"):
                    fed.append((_setup_role(spec, setup), a["path"]))
            if setup.get("approve"):
                added = result.get("added") or []
                if not added:
                    raise SmokeError(f"setup {setup['run']} registered nothing to approve")
                view = setup["approve"] if isinstance(setup["approve"], str) else None
                studio.approve(sid, added[0]["path"], view=view)
        try:
            job = studio.run_job(sid, spec["action"], spec["step"], args)
            result = job.get("result") or {}
            verdict, outs = _action_verdict(case, studio, result, seeded)
        except JobFailed as exc:
            # A mesh-judged case whose build the machine gates failed
            # inside the job: the job is over, but its result names the
            # mesh that was judged (failed_glb), and that mesh is this
            # run's output — the verdict stays the machine fail, in the
            # same words the plain exception path recorded, and the
            # runner keeps the mesh like any judged run's output, so
            # the review can look at exactly what the gates condemned
            # (issue #781). Any other failed job — and a mesh job that
            # produced nothing judgeable — keeps the plain path: the
            # exception is the verdict and nothing was produced.
            result = (exc.job or {}).get("result") or {}
            failed_glb = result.get("failed_glb")
            if case.judge != "mesh" or not failed_glb or not (game.root / failed_glb).is_file():
                raise
            verdict = _fail(str(exc))
            outs = [game.root / failed_glb]
        if spec.get("pick") and verdict.get("picked"):
            # The pick is a real pick, not only a judging choice: the
            # winning variant is approved on the subject, the way a
            # person picking from the same spread approves theirs
            # (issue #487).
            studio.approve(sid, verdict["picked"])
        verdict["request"] = _request_from_result(spec, result, setup_requests)
        given = [(("The saved workflow it was fed" if str(source).startswith("workflow-file:")
                   else _fixture_role(case.kind, source)), seeded[arg])
                 for arg, source in (spec.get("inputs") or {}).items()]
        if spec.get("reference"):
            given.append(("The reference picture it read", fixture_paths[spec["reference"]]))
        inputs = given + _action_inputs(studio, fed)
        front_input = _front_picture_input(spec, result, game.root)
        if front_input is not None:
            inputs.append(front_input)
        return verdict, outs, inputs
    finally:
        for undo in reversed(restores):
            undo()


# ---- setup failures: the environment's, not the case's --------------------------------
#
# A case that never ran because the machine is not set up for it — a
# model ComfyUI cannot see, a node pack that is not installed, the
# server gone, an optional extra missing, a kind the hardware profile
# leaves out — is not a failed case: no
# graph was judged. Those record `blocked` with a plain reason and
# no ledger entry, the busy queue's own treatment, so the ledger and
# the coverage page keep `fail` for the one thing it means: a graph
# that ran and was judged wrong (issue #1753).

_MODEL_FOLDERS = {
    "ckpt_name": "checkpoints",
    "unet_name": "diffusion_models",
    "vae_name": "vae",
    "clip_name": "text_encoders",
    "lora_name": "loras",
    "control_net_name": "controlnet",
    "upscale_model_name": "upscale_models",
    "clip_vision_name": "clip_vision",
    "style_model_name": "style_models",
}

_WENT_AWAY = "setup: ComfyUI went away — it is not answering, so the case was not run"


def _is_connection_loss(exc: BaseException) -> bool:
    """The server stopped answering: the client's own words for it,
    which the studio jobs carry up inside their failure text too."""
    return "not answering" in str(exc)


def _value_reason(name: str, value) -> str:
    """Plain words for a value this ComfyUI does not have: a loader's
    model file is named with the folder it belongs in; any other
    choice the server does not offer is named as itself."""
    folder = _MODEL_FOLDERS.get(re.sub(r"\d+$", "", name))
    if folder:
        return (f"setup: model {value} is not visible to ComfyUI in the {folder} folder; "
                f"the case was not run")
    return (f"setup: {name} names {value!r}, which this ComfyUI does not offer; "
            f"the case was not run")


def _class_reason(classes) -> str:
    """Plain words for node classes this ComfyUI does not have."""
    names = ", ".join(sorted(set(classes)))
    return (f"setup: ComfyUI does not have the {names} node(s) — a custom node pack "
            f"is not installed; the case was not run")


def _node_value_reason(node: dict, info: dict) -> str | None:
    """A saved widget value this server does not offer, in plain
    words — or None. Only values the saved file decides are read: a
    widget a DD:<name> fill targets takes the run's value, not the
    file's, so it is left to the run (and to _setup_block)."""
    from depthdriver.comfy import workflows as W

    kind = str(node.get("type"))
    try:
        names = W.widget_names(node, info)
    except Exception:  # the names cannot be read: the run's own outcome speaks
        return None
    widgets = node.get("widgets_values")
    if not isinstance(widgets, list):
        return None
    values = {n: v for n, v in zip(names, widgets) if not n.startswith("_")}
    managed: set[str] = set()
    for dd_name, targets in W._targets(node).items():
        if targets:
            managed.update(targets)
            continue
        try:
            managed.update(W._resolve(node, dd_name, targets, names))
        except Exception:  # an unresolvable target is the fill's problem, not setup's
            continue
    sections = (info.get(kind) or {}).get("input") or {}
    specs: dict = {}
    for section in ("required", "optional"):
        specs.update(sections.get(section) or {})
    for name, value in values.items():
        if name in managed:
            continue
        spec = specs.get(name)
        if not (isinstance(spec, list) and spec and isinstance(spec[0], list)):
            continue
        if value not in spec[0]:
            return _value_reason(name, value)
    return None


def _preflight(case, client, cache: dict) -> tuple[str | None, bool]:
    """(reason, server_lost): can this workflow case run on this server?

    The case's saved graph is read against the server's own node
    definitions (Client.object_info): every node class must exist,
    and every widget value the saved file decides — a loader's model
    file above all — must be among the choices the server offers
    for it, the very check ComfyUI's own validation would make when
    the graph is queued. The definitions are fetched once per sweep
    and held in `cache`. A server that does not answer is the
    connection case: (reason, True), and the sweep stops. Anything
    that keeps the preflight itself from reading — no object_info on
    the client, a workflow file that will not load — stands down
    with (None, False): the run proceeds and its own outcome
    speaks."""
    fn = getattr(client, "object_info", None)
    if fn is None:
        return None, False
    if "info" not in cache:
        try:
            cache["info"] = fn() or {}
        except Exception as exc:  # the preflight must never sink a case
            cache["info"] = {}
            if _is_connection_loss(exc):
                cache["dead"] = True
    if cache.get("dead"):
        return _WENT_AWAY, True
    info = cache.get("info") or {}
    if not info:
        return None, False
    from depthdriver.comfy import workflows as W
    from depthdriver import shipcatalog as catalog

    row = catalog.workflow(case.run["workflow"]) or {}
    if not row.get("file"):
        return None, False
    try:
        ui = W.load(shared("workflows") / row["file"])
    except Exception:  # a file that will not load is the run's own finding
        return None, False
    nodes = [n for n in ui.get("nodes") or []
             if n.get("type") not in W.SKIP_TYPES and n.get("mode") not in (2, 4)]
    missing = [str(n.get("type")) for n in nodes if n.get("type") not in info]
    if missing:
        return _class_reason(missing), False
    for node in nodes:
        reason = _node_value_reason(node, info)
        if reason:
            return reason, False
    return None, False


_VALUE_NOT_IN = re.compile(r"(\w+): '([^']+)' not in \[")


def _setup_block(exc: Exception) -> tuple[str, bool] | None:
    """(reason, server_lost) when a case's exception is a setup
    failure — the environment's, not the case's — else None.

    The shapes: the server stopped answering (the sweep stops); an
    optional local extra is missing (its own exception names the
    install); the active hardware profile leaves the case's kind out
    (its own exception carries the profile's reason); and the queue's
    validation refusal naming a value the server does not offer or a
    node class it does not have — the cases the preflight cannot read
    ahead (a value the run's fill chose, an action's graph built
    inside its job). The refusal's text is ComfyUI's JSON, cut where
    the client cuts it (the cut itself is #1748's concern, not this
    one's); the plain reason is read from what stands."""
    from depthdriver.drivers.run import LeftOutError
    from depthdriver.imaging import NeedsOpenCV, NeedsTesseract

    if isinstance(exc, (NeedsOpenCV, NeedsTesseract)):
        return f"setup: {exc}", False
    if isinstance(exc, LeftOutError):
        return f"setup: {exc}", False
    if _is_connection_loss(exc):
        return _WENT_AWAY, True
    text = str(exc)
    if "value_not_in_list" in text:
        m = _VALUE_NOT_IN.search(text)
        if m:
            return _value_reason(m.group(1), m.group(2)), False
        return ("setup: ComfyUI refused the workflow — a value it names is not "
                "among the server's choices; the case was not run"), False
    if "missing_node_type" in text:
        m = re.search(r"class_type['\"]?\s*[:=]\s*['\"]([\w.]+)['\"]", text)
        if m:
            return _class_reason([m.group(1)]), False
        return ("setup: ComfyUI refused the workflow — a node class it names is "
                "not installed; the case was not run"), False
    return None


# ---- the sweep -------------------------------------------------------------------------

def _setup_fit(case, uses, profile, game_models) -> str | None:
    """Why this case does not fit the active setup, or None when it
    fits (issue #1781). The setup is the active hardware profile and
    the run game's [uses] — the scratch game is the shipped template,
    whose [uses] stand at their defaults, so in the standard sweep
    the profile leg is the live one; a game that declares its uses
    otherwise is judged by the same read. A workflow case fits when
    every workflow it exercises is a kind the setup uses
    (Uses.kind_used folds the [uses] gate, the media routing and the
    profile's deliberate left-outs); an action case fits when its
    action stands open under the same verdicts the Studio hides by
    (issue #1780) and its workflow kind is not left out. The reason
    is plain words: the profile's own why for a left-out kind, the
    [uses] line's why for a closed gate. Op and command cases
    exercise no kind and no gated action: they always fit."""
    from depthdriver import shipcatalog as catalog
    from depthdriver import hwprofiles as profiles

    if case.kind == "workflow":
        for wid in case.workflows:
            if profile is not None and profile.get("comfy") and wid not in profiles.installs(profile) \
                    and wid not in (game_models or {}).values():
                return f"the {profile['id']} profile installs only its own setups, and {wid} is not one of them"
            kind = (catalog.workflow(wid) or {}).get("kind")
            if not kind or uses.kind_used(kind, profile, game_models):
                continue
            if profile is not None:
                left = profiles.left_out(kind, game_models, profile)
                if left is not None:
                    return left
            why = uses.gate_why(kind)
            if why is not None:
                return why
            return (f"the project's media routes {kind} generation to an agent, "
                    "so this local case does not fit this setup")
        return None
    if case.kind == "action":
        name = case.id.split(":", 1)[1].split("@", 1)[0] if ":" in case.id else ""
        if name and not uses.action_open(name):
            return uses.action_why(name)
        kind = (catalog.actions().get(name) or {}).get("workflow_kind")
        if kind and profile is not None:
            return profiles.left_out(kind, game_models, profile)
    return None


def run_cases(selected: list, *, client=None, ledger_file: Path | None = None,
              wait_s: float = 900, progress=print, scratch_base: Path | None = None,
              cancelled=None) -> dict:
    """Run the selected cases; each result is written to the ledger before the
    next case starts. The runnable cases are scheduled by model footprint
    first (schedule.py), so a sweep loads each base model as few times as
    possible; skipped cases are reported, never scheduled or recorded.
    Returns {"results": [...], "changes": {...}, "changes_unscheduled": {...}} —
    the change counts say what the ordering cost versus selection order.

    `cancelled` is the watch's yield hook (watch.py): a no-arg callable the
    case waits poll, in the drivers' own `cancelled` shape. When it fires,
    the case in flight is interrupted at the server and recorded as
    `interrupted` — not a failure; the case goes back to owed. A plain sweep
    passes nothing and no case can be interrupted.

    A case whose job passes its timeout is recorded `timeout`: the
    runner cancelled the job at the deadline, nothing was judged, and
    the case goes back to owed — never a failure (issue #1872).

    A case the environment cannot run — its setup missing, the server
    gone — is reported `blocked` with the plain reason and never
    recorded (issue #1753): the ledger's `fail` is a judged graph's
    word. A server that stops answering stops the sweep: every later
    case is reported blocked, not run and not failed.

    A case that does not fit the active setup — its kind left out by
    the hardware profile, or gated off by the game's [uses] — is
    reported `not for this setup` with the reason, never scheduled
    and never recorded either (issue #1781): it did not run, so there
    is no run to record, and the run's own listing is its record."""
    from depthdriver.comfy.client import Client, ComfyCancelled, ComfyTimeout
    from depthdriver.config.host import load_host
    from depthdriver.config.uses import effective_uses
    from depthdriver import hwprofiles as profiles

    host = load_host()
    base = scratch_base or (ledger_mod.ledger_path().parent / "smoke-run")
    game = scratch_game(base)
    profile = profiles.active(host)
    uses = effective_uses(game, profile)
    game_models = game.models
    fixture_paths = fixtures.build(base / "fixtures")
    if client is None:
        client = Client.from_host(host, game.wip)
    machine = ledger_mod.machine_label(host)
    # The host stack the sweep runs against, read once (issues
    # #1754, #2828): every entry records it beside the machine, so
    # a pass stands as a fact about a named ComfyUI, its torch
    # build, the machine's GPU driver and its node packs — the
    # IPAdapter, Hi3D and Direct3D cases are proved against packs,
    # not against the tool alone — with each declared pack's
    # standing revision beside the registry's pin and every
    # divergence named on the record itself. A source that does
    # not answer states nothing: the fields record None, never a
    # build the sweep was not told about.
    server = hoststack_mod.host_stack(client, host)
    studio: _Studio | None = None
    results: list[dict] = []
    runnable = []
    for case in selected:
        if case.skip:
            results.append({"case": case.id, "verdict": "skipped", "problems": [case.skip]})
            progress(f"skip {case.id} — {case.skip}")
            continue
        fit = _setup_fit(case, uses, profile, game_models)
        if fit is not None:
            results.append({"case": case.id, "verdict": "not for this setup",
                            "problems": [fit]})
            progress(f"not for this setup {case.id} — {fit}")
        else:
            runnable.append(case)
    unscheduled = schedule_mod.count_changes(runnable)
    # Order by owed-ness first (never-run ahead of prompt-redos), then by
    # model footprint — the states come from the ledger as it stands now.
    states = {c.id: coverage_mod.case_state(c, ledger_mod.load(ledger_file)) for c in runnable}
    ordered = schedule_mod.schedule(runnable, states=states)
    changes = schedule_mod.count_changes(ordered)
    preflight_cache: dict = {}
    server_lost = False
    for case in ordered:
        if server_lost:
            results.append({"case": case.id, "verdict": "blocked",
                            "problems": ["ComfyUI went away; the sweep had stopped, "
                                         "so the case was not run"]})
            progress(f"blocked {case.id} — ComfyUI went away; the sweep stopped")
            continue
        if not wait_for_idle(client, wait_s, progress):
            results.append({"case": case.id, "verdict": "blocked",
                            "problems": ["ComfyUI stayed busy; the case was not run"]})
            progress(f"wait {case.id} — ComfyUI stayed busy; not run")
            continue
        if case.kind == "workflow":
            reason, lost = _preflight(case, client, preflight_cache)
            if reason is not None:
                results.append({"case": case.id, "verdict": "blocked",
                                "problems": [reason]})
                progress(f"blocked {case.id} — {reason}")
                server_lost = server_lost or lost
                continue
        progress(f"run  {case.id} — {case.label}")
        poll = _VramPoll(client)
        if case.kind not in ("op", "command"):
            # An op case and a command case load no model: the card's
            # ambient usage while they run would be recorded as the
            # case's own peak, which it is not — the entry honestly
            # records the peak as unknown.
            poll.start()
        started = time.time()
        outputs: list[Path] = []
        inputs = None
        try:
            if case.kind == "action":
                if studio is None:
                    studio = _Studio(game, client)
                studio.cancelled = cancelled
                verdict, outputs, inputs = _run_action_case(case, studio, fixture_paths)
            elif case.kind == "op":
                verdict, outputs = _run_op_case(case, game, game.wip / "gen")
            elif case.kind == "command":
                verdict, outputs = _run_command_case(case, base, game.wip / "gen")
            else:
                # A workflow case's inputs are known before it runs — the
                # fixture files its definition feeds, and the very files
                # the driver sends — so a run that dies on the way (a
                # validation refusal, a dead server) still records what
                # it was given. An interrupted run records nothing new:
                # its inputs stay the previous entry's, like its outputs.
                inputs = _workflow_inputs(case, fixture_paths)
                verdict, outputs = _run_workflow_case(case, game, client, fixture_paths,
                                                      game.wip / "gen", cancelled=cancelled)
        except (CaseInterrupted, ComfyCancelled):
            # Stopped on purpose (the watch yielded, or was stopped): nothing
            # was proven, and the case is owed again — never a failure.
            inputs = None
            verdict = {"verdict": "interrupted", "measurements": {}, "notProven": [],
                       "problems": ["the run was interrupted before it finished; "
                                    "nothing was judged and the case stays owed"]}
        except JobTimedOut as exc:
            # The job passed its timeout and the runner cancelled it at
            # the deadline (run_job): nothing was judged, and the case
            # is owed again — recorded `timeout`, never a failure, and
            # never one of the misleading fails the abandoned job used
            # to cascade into the cases behind it (issue #1872).
            inputs = None
            verdict = {"verdict": "timeout", "measurements": {}, "notProven": [],
                       "problems": [f"{exc}; nothing was judged and the case stays owed"]}
        except ComfyTimeout as exc:
            # The workflow run stood in the server's queue past the
            # wait's ceiling and the wait cancelled it there (issue
            # #2928): the same discipline on the workflow path —
            # nothing was judged, the case is owed again, recorded
            # `timeout`, never the failure the old cap's plain error
            # used to record against a run the server was still
            # completing behind the client's back.
            inputs = None
            verdict = {"verdict": "timeout", "measurements": {}, "notProven": [],
                       "problems": [f"{exc}; nothing was judged and the case stays owed"]}
        except Exception as exc:  # a broken case is a finding; it must not sink the sweep
            setup = _setup_block(exc)
            if setup is None:
                verdict = _fail(f"{type(exc).__name__}: {exc}")
            else:
                # A setup failure is the environment's, not the case's:
                # blocked with the plain reason, no ledger entry — and
                # a lost server stops the sweep (issue #1753).
                reason, lost = setup
                poll.stop()
                results.append({"case": case.id, "verdict": "blocked",
                                "problems": [reason]})
                progress(f"blocked {case.id} — {reason}")
                server_lost = server_lost or lost
                continue
        poll.stop()
        at = ledger_mod.now_iso()
        entry = {"at": at, **machine, "server": server, "verdict": verdict["verdict"],
                 "seconds": round(time.time() - started, 1), "vram_mib": poll.peak_mib(),
                 "fingerprint": case.fingerprint, "parts": cases_mod.fingerprint_parts(case),
                 "measurements": verdict.get("measurements") or {},
                 "problems": verdict.get("problems") or [], "notProven": verdict.get("notProven") or [],
                 "request": verdict.get("request")}
        # Keep the outputs the verdict was based on before the next sweep's
        # scratch game wipes them; the entry references the kept files.
        prev = (ledger_mod.load(ledger_file).get("cases") or {}).get(case.id)
        # The failing run's request is kept under the same rule as its
        # outputs: a fail sets it, a pass clears it, and a run that judged
        # nothing (unjudged, interrupted) leaves the kept one in place.
        if verdict["verdict"] == "fail":
            entry["fail_request"] = verdict.get("request")
        elif verdict["verdict"] == "pass":
            entry["fail_request"] = None
        else:
            entry["fail_request"] = (prev or {}).get("fail_request")
        entry.update(artifacts_mod.keep(case.id, outputs, verdict["verdict"], prev,
                                        at=at, ledger_file=ledger_file))
        # And what the run was given, under the same retention rule, so
        # the kept outputs can be judged against their inputs.
        entry.update(artifacts_mod.keep_inputs(case.id, inputs, verdict["verdict"], prev,
                                               ledger_file=ledger_file))
        ledger_mod.record(case.id, entry, ledger_file)
        results.append({"case": case.id, **entry})
        words = {"pass": "PASS", "fail": "FAIL", "unjudged": "RAN (unjudged)",
                 "interrupted": "STOPPED", "timeout": "TIMED OUT"}.get(entry["verdict"], entry["verdict"])
        detail = f" — {entry['problems'][0]}" if entry["problems"] else ""
        progress(f"{words} {case.id} ({entry['seconds']} s){detail}")
    if studio is not None:
        # Let the scratch game's store go before returning: the watch calls
        # run_cases per case and the next call rebuilds the scratch game —
        # on Windows that rebuild cannot delete a SQLite file this studio
        # still holds open.
        try:
            studio.api.b.store.close()
        except Exception:
            pass
    return {"results": results, "changes": changes, "changes_unscheduled": unscheduled}
