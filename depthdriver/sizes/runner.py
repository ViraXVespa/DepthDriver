"""The size runner: run the suite, keep every picture, record the batch.

The per-run machinery is the smoke runner's — the same case runner (with
the seed passed per repetition), the same VRAM poll, the same idle wait,
the same scratch-game discipline — because a size measurement taken
differently from smoke would not be comparable with anything. What is
the suite's own: the pair loop, the finish (each made picture brought
down to the pair's draw size and kept beside it), the draw-size quality
reading, and the batch record.

A batch is all-or-recorded: each finished run is scored and held in
memory, and the batch is written to the store when the run completes. A
cancel stops the batch the way it stops a tune — nothing half-written
is presented as a result.
"""
from __future__ import annotations

import shutil
import time
from datetime import datetime
from pathlib import Path

from depthdriver import PKG_DIR
from depthdriver.comfy.client import ComfyCancelled
from depthdriver.config.host import load_host
from depthdriver.config.load import load_game
from depthdriver.core import profiles
from depthdriver.smoke import fixtures
from depthdriver.smoke import ledger as ledger_mod
from depthdriver.smoke import runner as smoke_runner

from . import measure, store as store_mod, suite


class SizesError(ValueError):
    """A size batch that cannot start, said in plain words."""


# ---- the scratch game ---------------------------------------------------------

def _scratch_game(base: Path):
    """A fresh game from the starter template (smoke's discipline: a
    suite run never touches a real game's subjects). The game is only
    the run driver's context — the asks are workflow cases, not subject
    work — and its [models] section stays commented out, so the profile's
    picks are what run, exactly as a new game's would."""
    dest = base / "game"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(PKG_DIR / "templates" / "project", dest)
    cfg = dest / "depthdriver.toml"
    text = cfg.read_text(encoding="utf-8").replace("{name}", "Sizes")
    cfg.write_text(text, encoding="utf-8")
    game = load_game(dest)
    if game.problems:
        raise SizesError("the starter template does not load: " + "; ".join(game.problems))
    return game


def resolve_setups(host: dict) -> dict:
    """The setup each workflow kind runs, resolved the way production
    resolves it: the active profile's pick, the catalog's first of the
    kind behind it — and a kind the profile leaves out resolves to
    none, with the profile's reason named. {kind: workflow id} for
    every kind the asks use."""
    profile = profiles.active(host)
    out: dict = {}
    for ask in suite.ASKS:
        if ask.kind in out:
            continue
        wid, _who = profiles.pick(ask.kind, None, profile)
        if wid is None:
            why = profiles.left_out(ask.kind, None, profile)
            if why is not None:
                raise SizesError(f"the {profile['id']} profile leaves '{ask.kind}' out: {why} — "
                                 f"the {ask.id} ask cannot run on this profile")
            raise SizesError(f"no workflow of kind '{ask.kind}' to run the {ask.id} ask with")
        out[ask.kind] = wid
    return out


# ---- one judged run -------------------------------------------------------------

def _one_run(case, game, client, fixture_paths: dict, out_root: Path, seed: int,
             cancelled=None) -> tuple[dict, list[Path]]:
    """One repetition of one case: (verdict, output paths), with the
    smoke runner's exceptions folded the way a sweep folds them — a
    broken run is a finding (a fail record), never a sunk batch. A
    cancel propagates."""
    try:
        return smoke_runner._run_workflow_case(case, game, client, fixture_paths,
                                               out_root, cancelled=cancelled, seed=seed)
    except (smoke_runner.CaseInterrupted, ComfyCancelled):
        raise
    except Exception as exc:  # noqa: BLE001 — a broken run is a finding
        return ({"verdict": "fail", "measurements": {}, "notProven": [],
                 "problems": [f"{type(exc).__name__}: {exc}"], "request": None}, [])


def _keep(batch_id: str, pair: suite.Pair, ask: suite.Ask, seed: int,
          made: Path, store_file: Path) -> tuple[list[dict], Path, Path | None]:
    """Copy a run's made picture into the batch's artifact folder and
    finish it there: the draw-size picture is made from the kept copy,
    so what is measured is what a person later opens. Returns the
    artifact references, the kept made picture, and the finished
    picture's path (None when the made picture does not decode)."""
    root = store_mod.artifacts_root(store_file) / batch_id / pair.id / ask.id
    root.mkdir(parents=True, exist_ok=True)
    kept_made = root / f"seed-{seed}-make{made.suffix}"
    shutil.copyfile(made, kept_made)
    refs = [{"name": kept_made.name, "role": "made",
             "path": f"size-artifacts/{batch_id}/{pair.id}/{ask.id}/{kept_made.name}"}]
    finished = measure.finish(kept_made, pair.draw, root / f"seed-{seed}-draw.png")
    if finished is not None:
        refs.append({"name": finished.name, "role": "finished",
                     "path": f"size-artifacts/{batch_id}/{pair.id}/{ask.id}/{finished.name}"})
    return refs, kept_made, finished


# ---- the batch --------------------------------------------------------------------

def run_batch(pair_names: list[str] | None = None, ask_ids: list[str] | None = None,
              seeds: tuple[int, ...] = suite.SEEDS, *, client=None,
              store_file: Path | None = None, progress=print, cancelled=None,
              wait_s: float = 900) -> dict:
    """Run one size batch and record it. Returns the batch dict (the
    same shape the store keeps). Raises SizesError when a named pair or
    ask is not in the suite."""
    store_file = store_file or store_mod.store_path()
    pairs = suite.load_pairs()
    if pair_names:
        picked = []
        for name in pair_names:
            found = suite.pair_by_name(pairs, name)
            if found is None:
                known = ", ".join(p.name for p in pairs)
                raise SizesError(f"no pair named '{name}' — the configured pairs are: {known} "
                                 "(add one in depthdriver/catalog/sizes.yaml)")
            picked.append(found)
        pairs = picked
    asks = list(suite.ASKS)
    if ask_ids:
        picked_asks = []
        for name in ask_ids:
            found = suite.ask_by_id(name)
            if found is None:
                raise SizesError(f"no ask named '{name}' — the asks are: "
                                 f"{', '.join(suite.ASK_IDS)}")
            picked_asks.append(found)
        asks = picked_asks

    host = load_host()
    machine = ledger_mod.machine_label(host)
    setups = resolve_setups(host)
    derived = suite.derived_cases()
    batch_id = "sizes-" + datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    base = store_file.parent / "sizes-run"
    game = _scratch_game(base / "plain")
    fixture_paths = fixtures.build(base / "fixtures")
    if client is None:
        from depthdriver.comfy.client import Client

        client = Client.from_host(host, game.wip)

    batch: dict = {"id": batch_id, "at": ledger_mod.now_iso(), **machine,
                   "fingerprint": suite.fingerprint(pairs, tuple(asks), setups, tuple(seeds)),
                   "seeds": list(seeds),
                   "pairs": [{"draw": p.draw, "make": p.make} for p in pairs],
                   "setups": setups, "results": {}}
    for pair in pairs:
        pair_entry: dict = {}
        for ask in asks:
            case = suite.case_for(ask, setups[ask.kind], pair, derived)
            runs: list[dict] = []
            for seed in seeds:
                if not smoke_runner.wait_for_idle(client, wait_s, progress):
                    # Not made is not failed (issue #1349): the record carries
                    # the schema's "error" word — a run with no judgment, which
                    # the scores count but never judge — never "fail", or the
                    # batch scores queue contention as a judged failure.
                    runs.append({"seed": seed, "verdict": "error", "seconds": None,
                                 "vram_mib": None, "measurements": {}, "notProven": [],
                                 "request": None, "draw_quality": {}, "seam": None,
                                 "artifacts": [],
                                 "problems": ["ComfyUI stayed busy; the run was not made"]})
                    continue
                progress(f"run  {pair.name} {ask.id} seed {seed}")
                poll = smoke_runner._VramPoll(client)
                poll.start()
                started = time.time()
                out_root = game.wip / "sizes" / f"{pair.id}-{ask.id}-{seed}"
                try:
                    verdict, outputs = _one_run(case, game, client, fixture_paths,
                                                out_root, seed, cancelled=cancelled)
                finally:
                    poll.stop()
                refs: list[dict] = []
                quality: dict = {}
                seam = None
                if outputs and Path(outputs[0]).is_file():
                    refs, kept_made, finished = _keep(batch_id, pair, ask, seed,
                                                      Path(outputs[0]), store_file)
                    if finished is not None:
                        quality = measure.draw_quality(kept_made, finished)
                        if ask.judge == "tile":
                            seam = measure.seam_at_draw(finished)
                runs.append({"seed": seed, "verdict": verdict["verdict"],
                             "seconds": round(time.time() - started, 1),
                             "vram_mib": poll.peak_mib(),
                             "measurements": verdict.get("measurements") or {},
                             "problems": verdict.get("problems") or [],
                             "notProven": verdict.get("notProven") or [],
                             "request": verdict.get("request"),
                             "draw_quality": quality, "seam": seam,
                             "artifacts": refs})
            pair_entry[ask.id] = {"runs": runs, "scores": measure.score_ask(runs)}
            progress(f"done {pair.name} {ask.id}")
        batch["results"][pair.id] = pair_entry
    store_mod.record(batch, store_file)
    return batch
