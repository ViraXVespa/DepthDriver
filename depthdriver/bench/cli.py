"""``dd bench``: run a benchmark batch for model setups, or print the
latest batch's scores.

A local tool, not a CI job — run it when the studio and the card are idle.
See docs/BENCHMARKS.md for the design. Exit codes: 0 = the batch ran (or
the report printed), 1 = a run in the batch failed outright or ComfyUI
stayed busy, 2 = usage trouble or ComfyUI unreachable.
"""
from __future__ import annotations

from . import report as report_mod
from . import runner, store as store_mod, suite


def _parse_seeds(text: str | None) -> tuple[int, ...] | None:
    if not text:
        return suite.SEEDS
    try:
        seeds = tuple(int(p) for p in text.split(",") if p.strip())
    except ValueError:
        return None
    if len(set(seeds)) != len(seeds):
        # A repeated seed writes its picture over the earlier run's kept
        # file (both are seed-<n>.png) and counts again in the scores,
        # so the batch's records would point several runs at one picture
        # and the consistency measure would compare it with itself.
        return None
    return seeds or None


def _parse_tasks(text: str | None) -> tuple[str, ...] | None:
    if not text:
        return suite.TASKS
    tasks = tuple(p.strip() for p in text.split(",") if p.strip())
    if not tasks or any(t not in suite.TASKS for t in tasks):
        return None
    return tasks


def batch_failed(batch: dict) -> bool:
    """True when any run failed its check or crashed before a score.

    A tune that dies outright is recorded as verdict ``error`` (see the
    bench runner). Counting only ``fail`` let that batch exit 0.
    """
    return any(r.get("verdict") in ("fail", "error")
               for tasks_ in batch.get("setups", {}).values()
               for t in tasks_.values()
               for r in (t.get("runs") or []))


def cmd_bench(a) -> int:
    if a.list_:
        for s in suite.derive_setups():
            print(f"  {s.id:<22} {s.describe()}")
        return 0
    if a.report:
        try:
            doc = store_mod.load()
        except ValueError as exc:
            print(exc)
            return 2
        batch = store_mod.latest(doc)
        if batch is None:
            print("No benchmark batch has been run on this machine yet — `dd bench` runs one.")
            return 0
        print(report_mod.render_text(batch))
        return 0
    seeds = _parse_seeds(a.seeds)
    if seeds is None:
        print("--seeds wants a comma list of integers, each seed once, e.g. --seeds 101,202,303")
        return 2
    tasks = _parse_tasks(a.tasks)
    if tasks is None:
        print(f"--tasks wants a comma list from: {', '.join(suite.TASKS)}")
        return 2
    from depthdriver.comfy.client import Client
    from depthdriver.config.host import load_host

    host = load_host()
    client = Client.from_host(host, None)
    if client.queue_depth() is None:
        print("ComfyUI did not answer — is it running? (The URL comes from the host file, or DD_COMFY_URL.)")
        return 2
    try:
        batch = runner.run_batch(a.setups or None, tasks, seeds, client=client,
                                 wait_s=0 if a.no_wait else a.wait)
    except runner.BenchError as exc:
        print(f"bench: {exc}")
        return 2
    except ValueError as exc:
        # A store that will not load raises ValueError from record(), after
        # the batch has run. That is bad input, exit 2, not a traceback.
        print(exc)
        return 2
    print(f"\nBenchmark batch {batch['id']} recorded: {store_mod.store_path()}")
    print(report_mod.render_text(batch))
    return 1 if batch_failed(batch) else 0


def add_parser(sub) -> None:
    s = sub.add_parser("bench", help="benchmarks for model setups: run the fixed suite with fixed seeds and score each setup, or print the latest batch's scores")
    s.add_argument("setups", nargs="*", help="setup names (catalog workflow ids); default: every benchmarkable setup")
    s.add_argument("--tasks", help="comma list of tasks to run: make, style, tune (default: all the setup has)")
    s.add_argument("--seeds", help="comma list of seeds, one run per seed (default: the suite's fixed set)")
    s.add_argument("--report", action="store_true", help="print the latest batch's scores, fits and mark candidates; run nothing")
    s.add_argument("--list", dest="list_", action="store_true", help="list the setups and the tasks each one gets; run nothing")
    s.add_argument("--wait", type=float, default=900, help="seconds to wait for a busy ComfyUI queue before skipping a run (default 900)")
    s.add_argument("--no-wait", action="store_true", help="do not wait for a busy ComfyUI queue; a busy run is recorded as not made")
    s.set_defaults(fn=cmd_bench)
