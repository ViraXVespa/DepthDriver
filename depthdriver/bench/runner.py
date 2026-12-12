"""The benchmark runner: run the suite, keep every picture, record the batch.

The per-run machinery is the smoke runner's — the same case runner (with
the seed passed per repetition), the same VRAM poll, the same idle wait,
the same scratch-game discipline — because a benchmark that measured
differently from smoke would make the two systems' numbers incomparable.
What is bench's own: the repetition loop, the second (style-locked)
scratch game, the tune task, the artifact retention (every picture, not
smoke's two slots), and the batch record.

A batch is all-or-recorded: each finished task is scored and held in
memory, and the batch is written to the store when the run completes. A
cancel stops the batch the way it stops a tune — nothing half-written is
presented as a result.
"""
from __future__ import annotations

import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from depthdriver import PKG_DIR
from depthdriver.comfy.client import ComfyCancelled
from depthdriver.config.host import load_host
from depthdriver.config.load import load_game
from depthdriver.smoke import fixtures
from depthdriver.smoke import ledger as ledger_mod
from depthdriver.smoke import runner as smoke_runner

from . import measure, store as store_mod, suite


class BenchError(ValueError):
    """A benchmark that cannot start, said in plain words."""


# ---- scratch games ----------------------------------------------------------------

def _scratch_game(base: Path, *, styled: bool = False):
    """A fresh game from the starter template (smoke's discipline: a bench
    never touches a real game's subjects). The styled build carries the
    benchmark style lock as its game-wide [style] lock."""
    dest = base / "game"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(PKG_DIR / "templates" / "game", dest)
    cfg = dest / "depthdriver.toml"
    text = cfg.read_text(encoding="utf-8").replace("{name}", "Benchmark")
    if styled:
        text = _write_style_lock(text)
    cfg.write_text(text, encoding="utf-8")
    game = load_game(dest)
    if game.problems:
        raise BenchError("the starter template does not load: " + "; ".join(game.problems))
    return game


def _write_style_lock(text: str) -> str:
    """Replace the [style] section's prompt/negative with the benchmark
    lock's, and give the section the lock's palette. Section-bounded: the
    [style.types.*] sections below keep their own words (they extend the
    game lock, the way a real game's would)."""
    lines = text.splitlines()
    out: list[str] = []
    in_style = False
    palette_done = False
    for line in lines:
        if re.match(r"^\[style\]\s*$", line):
            in_style = True
            out.append(line)
            continue
        if in_style and line.startswith("["):
            in_style = False
        if in_style and re.match(r"^prompt\s*=", line):
            out.append(f'prompt = "{suite.STYLE_PROMPT}"')
            out.append(f'palette = "{", ".join(suite.STYLE_PALETTE)}"')
            palette_done = True
            continue
        if in_style and re.match(r"^negative\s*=", line):
            out.append(f'negative = "{suite.STYLE_NEGATIVE}"')
            continue
        if in_style and re.match(r"^palette\s*=", line):
            continue  # replaced by the line inserted after prompt
        out.append(line)
    if not palette_done:
        raise BenchError("the starter template's [style] section has no prompt line to lock")
    return "\n".join(out) + "\n"


# ---- one judged run -----------------------------------------------------------------

def _one_run(case, game, client, fixture_paths: dict, out_root: Path, seed: int,
             cancelled=None) -> tuple[dict, list[Path]]:
    """One repetition of one case: (verdict, output paths), with the smoke
    runner's exceptions folded the way a sweep folds them — a broken run is
    a finding (a fail record), never a sunk batch. A cancel propagates."""
    try:
        return smoke_runner.run_workflow_case(case, game, client, fixture_paths,
                                              out_root, cancelled=cancelled, seed=seed)
    except (smoke_runner.CaseInterrupted, ComfyCancelled):
        raise
    except Exception as exc:  # noqa: BLE001 — a broken run is a finding
        return ({"verdict": "fail", "measurements": {}, "notProven": [],
                 "problems": [f"{type(exc).__name__}: {exc}"], "request": None}, [])


def _keep(batch_id: str, setup_id: str, task: str, seed: int | None,
          outputs: list[Path], store_file: Path) -> list[dict]:
    """Copy a run's outputs into the batch's artifact folder — every
    picture kept, named by its seed (tune turns by their turn instead)."""
    kept: list[dict] = []
    root = store_mod.artifacts_root(store_file) / batch_id / setup_id / task
    for i, src in enumerate(outputs):
        if not Path(src).is_file():
            continue
        stem = f"seed-{seed}" if seed is not None else Path(src).stem
        if len(outputs) > 1:
            stem = f"{stem}-{i + 1}"
        dest = root / f"{stem}{Path(src).suffix}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        kept.append({"name": dest.name,
                     "path": f"benchmark-artifacts/{batch_id}/{setup_id}/{task}/{dest.name}"})
    return kept


def _run_record(seed, verdict: dict, outputs: list[Path], seconds: float,
                vram: int | None, batch_id: str, setup_id: str, task: str,
                store_file: Path) -> dict:
    return {"seed": seed, "verdict": verdict["verdict"],
            "seconds": round(seconds, 1), "vram_mib": vram,
            "measurements": verdict.get("measurements") or {},
            "problems": verdict.get("problems") or [],
            "notProven": verdict.get("notProven") or [],
            "request": verdict.get("request"),
            "artifacts": _keep(batch_id, setup_id, task, seed, outputs, store_file)}


# ---- the tasks ------------------------------------------------------------------------

def _picture_task(setup, task: str, game, client, fixture_paths, base: Path,
                  batch_id: str, seeds, store_file: Path, progress, cancelled,
                  wait_s: float) -> dict:
    """The make/style tasks: the setup's case, once per seed, in the given
    scratch game (plain for make, style-locked for style)."""
    runs: list[dict] = []
    for seed in seeds:
        if not smoke_runner.wait_for_idle(client, wait_s, progress):
            # Not made is not failed (issue #1341): the record carries
            # "error" — the schema's word for a run with no judgment, the
            # same word the tune task uses for a run that could not be
            # made — never "fail", or the scores judge queue contention:
            # a fully blocked setup would score accuracy 0.0 and earn a
            # "Broken" mark candidate without producing a single picture.
            # The CLI still exits 1: batch_failed counts "error" too.
            runs.append({"seed": seed, "verdict": "error", "seconds": None, "vram_mib": None,
                         "measurements": {}, "notProven": [], "request": None, "artifacts": [],
                         "problems": ["ComfyUI stayed busy; the run was not made"]})
            continue
        progress(f"run  {setup.id} {task} seed {seed}")
        poll = smoke_runner.VramPoll(client)
        poll.start()
        started = time.time()
        out_root = game.wip / "bench" / f"{setup.id}-{task}-{seed}"
        try:
            verdict, outputs = _one_run(setup.case, game, client, fixture_paths,
                                        out_root, seed, cancelled=cancelled)
        finally:
            poll.stop()
        runs.append(_run_record(seed, verdict, outputs, time.time() - started,
                                poll.peak_mib(), batch_id, setup.id, task, store_file))
    scores = measure.score_runs(runs)
    kept = [Path(store_file).parent / a["path"] for r in runs for a in r["artifacts"]
            if a["name"].lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
    drift = measure.consistency(kept)
    if drift is not None:
        scores["consistency"] = drift
    if task == "style":
        shares = [measure.palette_adherence(p, suite.STYLE_PALETTE) for p in kept]
        shares = [s for s in shares if s is not None]
        if shares:
            scores["adherence"] = round(sum(shares) / len(shares), 4)
    return {"runs": runs, "scores": scores}


def _tune_task(setup, game, client, base: Path, batch_id: str, store_file: Path,
               progress, cancelled) -> dict:
    """The tune task: the production tune loop, the setup as editor, from
    the fixed start picture against the bench checklist. One run record:
    the tune report is the run's measurement, its turns the pictures."""
    from depthdriver.core import catalog
    from depthdriver.drivers import review as vision
    from depthdriver.drivers import tune as tune_mod

    root = base / "tune" / setup.id
    start = suite.tune_start_picture(root / "start.png")
    review_row = next((w for w in catalog.workflows()
                       if w["kind"] == "review" and w.get("file")), None)
    if review_row is None:
        return {"runs": [{"seed": suite.TUNE_SEED, "verdict": "error", "seconds": None,
                          "vram_mib": None, "measurements": {}, "notProven": [],
                          "request": None, "artifacts": [],
                          "problems": ["no review workflow is saved, so the tune loop has no reviewer"]}],
                "scores": {"status": "error", "turns": None, "limit": suite.TUNE_TURNS}}
    checks_doc = suite.tune_checks()
    ask = vision.comfy_asker(game, client=client, workflow=review_row["id"],
                             key="", cancelled=cancelled)

    def review(path: Path) -> dict:
        return vision.review_image(checks_doc, path, suite.TUNE_ROLE, ask)

    edit = tune_mod.comfy_editor(game, type_id="item", step="art", seed=suite.TUNE_SEED,
                                 workflow=setup.id, client=client, cancelled=cancelled)
    progress(f"run  {setup.id} tune (up to {suite.TUNE_TURNS} turns)")
    poll = smoke_runner.VramPoll(client)
    poll.start()
    started = time.time()
    try:
        report = tune_mod.run_tune(checks_doc, start, suite.TUNE_ROLE, root / "turns",
                                   review, edit, turns=suite.TUNE_TURNS,
                                   seed=suite.TUNE_SEED, cancelled=cancelled)
    finally:
        poll.stop()
    seconds = time.time() - started
    turns_dir = root / "turns"
    outputs = sorted(turns_dir.glob("turn-*.png")) if turns_dir.is_dir() else []
    record = {"seed": suite.TUNE_SEED,
              "verdict": "pass" if report.get("status") == "pass" else "fail",
              "seconds": round(seconds, 1), "vram_mib": poll.peak_mib(),
              "measurements": {"tune_status": report.get("status"),
                               "tune_turns": report.get("turns"),
                               "tune_limit": report.get("limit")},
              "problems": [] if report.get("status") == "pass" else
                          [f"the tune loop stopped as '{report.get('status')}' after "
                           f"{report.get('turns')} turn(s)"],
              "notProven": ["The tune count pairs this editor with the review model "
                            f"({review_row['id']}); the reviewer is the same for every "
                            "setup, so comparisons hold, but the number is the pair's."],
              "request": {"action": "tune", "workflow": setup.id,
                          "prompt": "Remove one of the two figures (bench-tune checklist)",
                          "seed": suite.TUNE_SEED, "size": None, "models": [],
                          "settings": {"turns": suite.TUNE_TURNS, "role": suite.TUNE_ROLE}},
              "artifacts": _keep(batch_id, setup.id, "tune", None, outputs, store_file)}
    return {"runs": [record], "scores": measure.score_tune(report)}


# ---- the batch -------------------------------------------------------------------------

def run_batch(setup_ids: list[str] | None = None, task_names: tuple[str, ...] = suite.TASKS,
              seeds: tuple[int, ...] = suite.SEEDS, *, client=None,
              store_file: Path | None = None, progress=print, cancelled=None,
              wait_s: float = 900) -> dict:
    """Run one benchmark batch and record it. Returns the batch dict (the
    same shape the store keeps). Raises BenchError when a named setup is
    unknown or not benchmarkable."""
    store_file = store_file or store_mod.store_path()
    setups = suite.derive_setups()
    if setup_ids:
        picked = []
        for name in setup_ids:
            found = suite.setup_by_id(setups, name)
            if found is None:
                raise BenchError(f"no setup named '{name}' — `dd bench --list` shows them")
            if found.excluded:
                raise BenchError(f"'{name}' is not benchmarked: {found.excluded}")
            picked.append(found)
        setups = picked
    else:
        setups = [s for s in setups if not s.excluded]
    if not setups:
        raise BenchError("no benchmarkable setups — every catalog workflow is excluded or missing")

    host = load_host()
    machine = ledger_mod.machine_label(host)
    batch_id = "bench-" + datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    base = store_file.parent / "bench-run"
    plain = _scratch_game(base / "plain")
    styled = _scratch_game(base / "styled", styled=True)
    fixture_paths = fixtures.build(base / "fixtures")
    if client is None:
        from depthdriver.comfy.client import Client

        client = Client.from_host(host, plain.wip)

    wanted = [t for t in suite.TASKS if t in task_names]
    batch: dict = {"id": batch_id, "at": ledger_mod.now_iso(), **machine,
                   "fingerprint": suite.fingerprint(setups, tuple(wanted), tuple(seeds)),
                   "seeds": list(seeds), "setups": {}}
    for setup in setups:
        entry: dict = {}
        for task in wanted:
            if task not in setup.tasks:
                continue
            if task == "tune":
                entry[task] = _tune_task(setup, plain, client, base, batch_id,
                                         store_file, progress, cancelled)
            else:
                game = styled if task == "style" else plain
                entry[task] = _picture_task(setup, task, game, client, fixture_paths,
                                            base, batch_id, tuple(seeds), store_file,
                                            progress, cancelled, wait_s)
        batch["setups"][setup.id] = entry
        progress(f"done {setup.id}")
    store_mod.record(batch, store_file)
    # Opt-in telemetry: one bench_result report per setup per task, so a
    # contributor's batch scores reach the community hardware data with
    # no manual report. A no-op when telemetry is off, and reporting
    # never raises into the batch.
    from depthdriver import telemetry

    telemetry.report_bench_batch(batch, client=client, host=host)
    return batch
