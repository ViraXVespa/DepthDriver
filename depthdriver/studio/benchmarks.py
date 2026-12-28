"""The Benchmarks page's backend family, split out of studio/backend.py
(#680): the latest batch's scores, fits and mark candidates, the setups a
new batch can pick, and the in-flight batch's run and cancel state.

The methods live on BenchmarksMixin and Backend composes it, so the
routes and the practice backend's overrides meet exactly where they
always did. ApiError is imported inside the methods that raise it, the
way studio/hardware.py does it: backend imports this module at its top
level, so a module-level import back would be a cycle.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from depthdriver import hwprofiles as profiles

# Pairs each batch state's lock with the state on first use, so two
# requests share one lock even when both arrive before the state exists.
_bench_publish = threading.Lock()


class BenchmarksMixin:
    """The benchmarks surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired) while
    this surface's methods live in their own module, unchanged."""

    def _bench_doc(self) -> dict:
        """The benchmark store document. One source for every surface that
        reads it, the way _smoke_doc is for the ledger. Machine-level, not
        game-level: benchmarks measure this PC's model setups."""
        from depthdriver.bench import store as bench_store

        return bench_store.load()

    def _bench_state(self) -> dict:
        """The in-flight batch's state, held on the backend (never in the
        store — the store holds finished batches only)."""
        with _bench_publish:
            if not hasattr(self, "_bench_run_state"):
                self._bench_run_state = {"running": False, "lines": [], "error": None,
                                         "batch": None, "cancel": False}
            if not hasattr(self, "_bench_run_lock"):
                self._bench_run_lock = threading.Lock()
            return self._bench_run_state

    def bench(self) -> dict:
        """The Benchmarks page: the latest batch's scores, fits and mark
        candidates with every kept picture attached, the setups a new batch
        can pick, and the in-flight batch's progress when one is running."""
        from depthdriver.bench import artifacts as bench_artifacts
        from depthdriver.bench import report as bench_report
        from depthdriver.bench import suite as bench_suite
        from depthdriver.studio.backend import ApiError

        try:
            doc = self._bench_doc()
        except ValueError as exc:
            raise ApiError(500, f"The benchmark store is damaged: {exc}") from None
        from depthdriver.bench import store as bench_store

        batch = bench_store.latest(doc)
        payload_batch = None
        if batch is not None:
            payload_batch = dict(batch)
            setups_payload = {}
            for setup_id, tasks in (batch.get("setups") or {}).items():
                tasks_payload = {}
                for task, entry in (tasks or {}).items():
                    runs = []
                    for run in (entry or {}).get("runs") or []:
                        runs.append({**run, "artifacts": [
                            {**ref, "exists": bench_artifacts.locate(ref) is not None,
                             "url": bench_artifacts.file_url(ref)}
                            for ref in run.get("artifacts") or []]})
                    tasks_payload[task] = {"runs": runs, "scores": (entry or {}).get("scores") or {}}
                setups_payload[setup_id] = tasks_payload
            payload_batch["setups"] = setups_payload
        state = self._bench_state()
        # The Run sheet's smart default (§7.10) is computed from the same
        # sources the Build page reads: the pick for each kind (the project's
        # own pick, else this machine's profile) and the setups' marks.
        picks = {}
        for kind in profiles.KINDS:
            wid, _by = profiles.pick(kind, self.model_picks(), self.profile)
            if wid:
                picks[kind] = wid
        marks = self.marks()
        return {"batch": payload_batch,
                "rows": bench_report.rows(batch) if batch else [],
                "setups": [{"id": s.id, "label": s.label, "kind": s.kind,
                            "tasks": list(s.tasks), "excluded": s.excluded,
                            "pick": picks.get(s.kind) == s.id,
                            "mark": self.status.state("workflows", s.id, marks)}
                           for s in bench_suite.derive_setups()],
                "run": {"running": state["running"], "lines": state["lines"][-30:],
                        "error": state["error"], "batch": state["batch"]},
                "simulated": self.simulated}

    def bench_run(self, body: dict) -> dict:
        """Start a benchmark batch on a background thread. A batch in flight
        refuses a second start; the page follows progress through bench()."""
        from depthdriver.bench import runner as bench_runner
        from depthdriver.bench import suite as bench_suite
        from depthdriver.comfy.client import ComfyCancelled, ComfyError
        from depthdriver.studio.backend import ApiError

        state = self._bench_state()
        # The check and the flag share this state's lock, before the
        # checks below; a refused start gives the flag back (issue #1862).
        with self._bench_run_lock:
            if state["running"]:
                raise ApiError(409, "A benchmark batch is already running — wait for it to finish.")
            state["running"] = True
        try:
            raw_setups = body.get("setups") or []
            raw_tasks = body.get("tasks") or bench_suite.TASKS
            if not isinstance(raw_setups, (list, tuple)) or \
                    not all(isinstance(s, str) for s in raw_setups):
                raise ApiError(400, "Benchmark setups must be a list of setup names.")
            if not isinstance(raw_tasks, (list, tuple)) or \
                    not all(isinstance(t, str) for t in raw_tasks):
                raise ApiError(400, "Benchmark tasks must be a list of task names.")
            setups = list(raw_setups)
            tasks = tuple(raw_tasks)
            bad = [t for t in tasks if t not in bench_suite.TASKS]
            if bad:
                raise ApiError(400, f"Unknown benchmark task(s): {', '.join(bad)}. "
                                    f"Tasks are: {', '.join(bench_suite.TASKS)}.")
            state.update({"running": True, "lines": [], "error": None,
                          "batch": None, "cancel": False})

            def progress(line: str) -> None:
                state["lines"].append(str(line))

            def work() -> None:
                try:
                    client = self.comfy_client
                    if client is None:
                        from depthdriver.comfy.client import Client

                        client = Client.from_host(self.host, None)
                    batch = bench_runner.run_batch(setups or None, tasks, bench_suite.SEEDS,
                                                   client=client, progress=progress,
                                                   cancelled=lambda: state["cancel"])
                    state["batch"] = batch["id"]
                except ComfyCancelled:
                    state["error"] = "The batch was cancelled; nothing was recorded."
                except (bench_runner.BenchError, ComfyError) as exc:
                    # The designed errors already speak in plain words; the
                    # page shows the message, never the class name (C6:
                    # error states are designed states).
                    state["error"] = str(exc)
                except Exception:  # noqa: BLE001 — the page shows a designed sentence; the trace goes to the studio log
                    logging.getLogger(__name__).exception("benchmark batch failed")
                    state["error"] = ("The batch stopped on an unexpected problem; "
                                      "nothing was recorded. The details are in the studio log.")
                finally:
                    state["running"] = False

            threading.Thread(target=work, daemon=True).start()
        except Exception:  # noqa: BLE001 — a refused start gives the running flag back
            with self._bench_run_lock:
                state["running"] = False
            raise
        return {"started": True}

    def bench_cancel(self) -> dict:
        """Ask the in-flight batch to stop: the run in flight is interrupted
        at the server and nothing is recorded, the way a tune cancel works."""
        state = self._bench_state()
        if state["running"]:
            state["cancel"] = True
        return {"cancelling": state["running"]}

    def resolve_bench_file(self, batch: str, setup: str, task: str, name: str) -> Path:
        """A kept benchmark picture the page may read, named by its batch,
        setup, task and file name; anything outside the kept store is refused."""
        from depthdriver.bench import artifacts as bench_artifacts
        from depthdriver.studio.backend import ApiError

        try:
            return bench_artifacts.resolve(batch, setup, task, name)
        except ValueError as exc:
            raise ApiError(404, str(exc)) from None
