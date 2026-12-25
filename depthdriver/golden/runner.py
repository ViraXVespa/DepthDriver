"""The golden runner: run the suite's flows, live or in practice, and
record each run's shape.

Both modes walk the same dance through the studio's in-process API —
create the subject, open its steps, set the fixed words, run the job —
because a golden run that took a different path from the product's
would prove nothing about the product. The modes differ only in the
backend the API wraps: live is the real backend with the host file's
real ComfyUI client (and the machine's real Godot, for the film);
practice is the SimBackend, which needs neither.

The scratch game is the capture recipe (suite.py): the starter
template's DepthDriver game inside the minimal Godot project, rebuilt
fresh for every run — a golden run never touches a real game's
subjects, the smoke discipline. The two flows share one subject: the
preview films the still the generate flow just made, which is the
loop the feature exists for.
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from PIL import Image

from depthdriver import PKG_DIR
from depthdriver.config.load import load_game
from depthdriver.smoke import runner as smoke_runner

from . import suite

JOB_TIMEOUT = 1800


class GoldenError(ValueError):
    """A golden run that cannot start, said in plain words."""


# ---- the in-process studio -----------------------------------------------------------

class _Api:
    """The studio API in process (no socket): the same routes the phone
    uses — the smoke runner's _Studio pattern, mode-aware."""

    def __init__(self, game, simulate: bool, client=None, host: dict | None = None) -> None:
        from depthdriver.studio.server import make_api

        self.api = make_api(game, simulate)
        if client is not None:
            self.api.b.comfy_client = client
        if host is not None:
            self.api.b.host = host
        self.game = game

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        code, out = self.api.handle(method, "/api/studio" + path, body or {})
        if code != 200:
            raise GoldenError(f"{method} {path} gave {code}: {out.get('error') or out}")
        return out

    def subject(self, sid: str) -> dict:
        return self.call("GET", f"/subjects/{sid}")

    def fill(self, sid: str, row: dict) -> None:
        data = {fd["key"]: smoke_runner._sample(fd) for fd in row.get("fields") or []
                if fd.get("key")}
        if data:
            self.call("POST", f"/subjects/{sid}/sections/{row['id']}", {"data": data})

    def finish(self, sid: str, step: str) -> None:
        self.call("POST", f"/subjects/{sid}/steps/{step}", {"action": "finish"})

    def open_through(self, sid: str, target: str) -> None:
        """Fill and finish every step before `target`, then fill `target`
        itself — the smoke harness's walk, minus its picture-making: no
        step before the item's art step needs a picture to finish."""
        rows = self.subject(sid)["steps"]
        ids = [r["id"] for r in rows]
        if target not in ids:
            raise GoldenError(f"the subject has no step called {target}")
        for row in rows[:ids.index(target)]:
            if row.get("status") == "done":
                continue
            self.fill(sid, row)
            self.finish(sid, row["id"])
        self.fill(sid, rows[ids.index(target)])

    def run_job(self, sid: str, cmd: str, step: str, args: dict,
                timeout: float = JOB_TIMEOUT) -> dict:
        job = self.call("POST", "/jobs", {"cmd": cmd, "subject": sid, "step": step,
                                          "args": args, "ack_soft": True})
        deadline = time.time() + timeout
        while job.get("status") in ("queued", "running"):
            if time.time() >= deadline:
                raise GoldenError(f"the {cmd} job did not finish in {int(timeout)} s")
            time.sleep(0.5)
            job = self.call("GET", f"/jobs/{job['id']}")
        if job.get("status") != "done":
            raise GoldenError(f"the {cmd} job ended {job.get('status')}: "
                              f"{job.get('error') or 'no reason given'}")
        return job


# ---- the scratch game ------------------------------------------------------------------

def _scratch_game(base: Path):
    """The capture recipe's game: the starter template, named, inside
    the suite's minimal Godot project. Rebuilt every run."""
    dest = base / "game"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(PKG_DIR / "templates" / "project", dest)
    cfg = dest / "depthdriver.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Golden capture"),
                   encoding="utf-8")
    (dest / "project.godot").write_text(
        suite.PROJECT_GODOT.format(w=suite.WINDOW[0], h=suite.WINDOW[1]), encoding="utf-8")
    game = load_game(dest)
    if game.problems:
        raise GoldenError("the capture game does not load: " + "; ".join(game.problems))
    return game


# ---- shape extraction --------------------------------------------------------------------

def _picture_shape(path: Path) -> dict:
    try:
        with Image.open(path) as im:
            return {"kind": "still", "format": (im.format or "").lower(),
                    "width": im.width, "height": im.height, "seconds": None}
    except (OSError, ValueError):
        return {"kind": "still", "format": path.suffix.lstrip(".").lower(),
                "width": None, "height": None, "seconds": None}


def _film_shape(path: Path) -> dict:
    from depthdriver.clip import edit as clip_edit

    try:
        info = clip_edit.info(path)
        return {"kind": "clip", "format": path.suffix.lstrip(".").lower(),
                "width": info["w"], "height": info["h"],
                "seconds": round(float(info["sec"]), 1)}
    except Exception:  # noqa: BLE001 — an unprobeable film is a fact, not a crash
        return {"kind": "clip", "format": path.suffix.lstrip(".").lower(),
                "width": None, "height": None, "seconds": None}


def _base_shape(flow: str, request: dict, result: dict, seconds: float) -> dict:
    return {"flow": flow, "fingerprint": suite.fingerprint(),
            "request": request,
            "result": {"ok": bool(result.get("ok")),
                       "keys": sorted(result.keys())},
            "used_keys": None, "outputs": [],
            "seconds_band": suite.band_for(seconds), "notes": []}


# ---- the dances ----------------------------------------------------------------------------

def _run_generate(api: _Api) -> tuple[str, dict, float]:
    """Create the subject, walk it to its art step, set the fixed words,
    and run generate once. Returns (subject id, job result, seconds)."""
    doc = api.call("POST", "/subjects", {"type": suite.SUBJECT_TYPE,
                                         "name": "Golden generate"})["subject"]
    sid = doc["id"]
    api.open_through(sid, suite.SUBJECT_STEP)
    stored = api.api.b.store.load(sid)
    section = stored.setdefault("sections", {}).setdefault(
        suite.SUBJECT_STEP, {}).setdefault("data", {})
    section["look"] = suite.LOOK
    api.api.b.store.save(stored, propagate=False)
    started = time.time()
    job = api.run_job(sid, "generate", suite.SUBJECT_STEP, dict(suite.GENERATE_ARGS))
    return sid, job.get("result") or {}, time.time() - started


def _generate_shape(api: _Api, sid: str, result: dict, seconds: float) -> dict:
    request = {"action": "generate", "type": suite.SUBJECT_TYPE, "step": suite.SUBJECT_STEP,
               "args": dict(suite.GENERATE_ARGS), "look": suite.LOOK,
               "setup": api.api.b.setup_for("still")}
    shape = _base_shape("generate", request, result, seconds)
    used = result.get("used") or []
    if used:
        shape["used_keys"] = sorted(used[0].keys())
    for entry in result.get("added") or []:
        path = api.api.b.root / entry["path"]
        if path.is_file():
            shape["outputs"].append(_picture_shape(path))
    shape["notes"] = ["The still's pixel size comes from the setup that served it; "
                      "it is recorded as a fact of the capture, not held against "
                      "a practice replay."]
    return shape


def _preview_shape(api: _Api, result: dict, seconds: float) -> dict:
    from depthdriver.drivers import preview_run as preview_driver

    request = {"action": "preview-run", "type": suite.SUBJECT_TYPE, "step": suite.PREVIEW_STEP,
               "view": result.get("view"), "frames": preview_driver.FRAMES,
               "fps": preview_driver.FPS, "window": list(suite.WINDOW)}
    shape = _base_shape("preview", request, result, seconds)
    video = result.get("video")
    if not video:
        raise GoldenError("the preview flow produced no film: the preview run "
                          "named no video. A shape recorded now would hold a "
                          "preview with no outputs — and an output count of "
                          "none compares equal to none forever, so it could "
                          "never fail on outputs. The run is refused, not "
                          "recorded; fix the preview run and run it again")
    path = api.api.b.root / video
    if not path.is_file():
        raise GoldenError(f"the preview flow produced no film: the preview run "
                          f"named {video}, but that file is not on disk. A "
                          "shape recorded now would hold a preview with no "
                          "outputs — and an output count of none compares "
                          "equal to none forever, so it could never fail on "
                          "outputs. The run is refused, not recorded; fix the "
                          "preview run and run it again")
    shape["outputs"].append(_film_shape(path))
    shape["notes"] = ["The film's frame size is the capture game's window (in the "
                      "request); the film's length is the preview driver's own "
                      "frame count and rate, so the length is compared and the "
                      "frame size is recorded."]
    return shape


def run_flows(mode: str, base: Path, *, client=None, host: dict | None = None,
              progress=print, wait_s: float = 900) -> dict[str, dict]:
    """Run both flows in `mode` ("live" or "practice") on a fresh
    capture game under `base`, and return their shapes by flow id.
    Live refuses in plain words when ComfyUI does not answer or Godot
    is not set up — a capture on the wrong machine should say so, not
    record a broken shape."""
    if mode not in ("live", "practice"):
        raise GoldenError(f"unknown mode {mode!r} — 'live' or 'practice'")
    simulate = mode == "practice"
    game = _scratch_game(base)
    if not simulate and client is None:
        from depthdriver.comfy.client import Client
        from depthdriver.config.host import load_host

        client = Client.from_host(host if host is not None else load_host(), game.wip)
    api = _Api(game, simulate, client=client, host=host)
    if not simulate:
        if not smoke_runner.wait_for_idle(client, wait_s, progress):
            raise GoldenError("ComfyUI stayed busy; the capture was not made")
        from depthdriver.drivers import preview_run as preview_driver

        preview_driver.godot_bin(api.api.b.host)  # refuse early, before the long dance
    try:
        progress(f"run  generate ({mode})")
        sid, result, seconds = _run_generate(api)
        shapes = {"generate": _generate_shape(api, sid, result, seconds)}
        progress(f"run  preview ({mode})")
        # The preview actions ride on the export step: approve the still the
        # generate flow made and walk the subject there, the way a person
        # would before previewing a change they mean to send to the game.
        added = result.get("added") or []
        if not added:
            raise GoldenError("the generate flow registered no picture to preview")
        api.call("POST", f"/subjects/{sid}/stills",
                 {"path": added[0]["path"], "state": "approved"})
        api.open_through(sid, suite.PREVIEW_STEP)
        started = time.time()
        job = api.run_job(sid, "preview-run", suite.PREVIEW_STEP, {})
        shapes["preview"] = _preview_shape(api, job.get("result") or {}, time.time() - started)
        return shapes
    finally:
        # The store holds its database open; on Windows an open handle
        # makes the scratch game undeletable, and everywhere it is a
        # handle leaked into whatever runs next.
        try:
            api.api.b.store.close()
        except Exception:  # noqa: BLE001 — closing is tidiness, not the run
            pass


# ---- capture and check ---------------------------------------------------------------------

def run_capture(base: Path, *, host: dict | None = None, progress=print,
                wait_s: float = 900) -> dict:
    """One live capture: both flows on the real backend, wrapped in the
    archive document with its provenance (when, which machine, which
    profile — the ledger's own words). The caller writes it through
    the store; on the reference PC that write is the act that is then
    committed to the repo."""
    from depthdriver.config.host import load_host
    from depthdriver.smoke import ledger as ledger_mod

    from . import store as store_mod

    host = host if host is not None else load_host()
    shapes = run_flows("live", base, host=host, progress=progress, wait_s=wait_s)
    for out in shapes["preview"].get("outputs") or []:
        if out.get("kind") == "clip" and out.get("seconds") is None:
            raise GoldenError(
                "the capture's preview film could not be probed, so its length "
                "is unknown — an archive made now would never compare film "
                "lengths. Check that the film can be probed on this machine "
                "(ffprobe), then capture again")
    return {"schema": store_mod.SCHEMA,
            "captured": {"at": ledger_mod.now_iso(), **ledger_mod.machine_label(host)},
            "flows": shapes}


def run_check(base: Path, archive: dict) -> list[str]:
    """Replay both flows in practice mode and hold their shapes against
    the archive's. Returns the drift, in plain words; an empty list is
    a match. A flow whose golden fingerprint no longer matches the
    suite's is a stale capture, reported as such — never compared
    against a story it no longer tells."""
    problems: list[str] = []
    shapes = run_flows("practice", base, progress=lambda msg: None)
    current = suite.fingerprint()
    for flow in suite.FLOWS:
        golden = (archive.get("flows") or {}).get(flow)
        if golden is None:
            problems.append(f"{flow}: the archive has no golden run for this flow — "
                            "capture one (`dd golden --capture` on the reference PC)")
            continue
        if golden.get("fingerprint") != current:
            problems.append(f"{flow}: the golden run was captured against a different "
                            "flow definition — capture a fresh golden run "
                            "(`dd golden --capture` on the reference PC)")
            continue
        problems.extend(suite.compare_shape(flow, golden, shapes[flow]))
    return problems
