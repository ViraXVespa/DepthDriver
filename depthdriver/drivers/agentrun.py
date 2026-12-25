"""A detached agent-route run: the process that owns one generate job
(issue #2720).

An agent-route run waits — on the agent's own tools, for an answer
file in its session folder. Started inside an MCP session, that wait
lived and died with the session's process: a batch session that
exited when its calls were done, or a runtime restart, took the
standing job with it, and the job stood `lost` in the registry, its
step request unpublished or its answer unwatched. The resident
service is optional setup (issue #2033) and cannot be this route's
answer; the per-session spawn is the standing route.

So the MCP `generate_start` hands an agent-route run to this module
running as its own process, detached from the session that asked for
it. The handoff is a spec file in the job's session folder — the
folder the step request and the answer already live in — and the
worker is an ordinary DepthDriver process: it loads the game, starts
the job in the one registry through the same `execute.start_run` the
session would have used, and waits for the job to finish. The job's
heartbeat, its step request and its filing publish from the worker,
so the run reads the same from every surface, and the session that
started it may end whenever it likes.

A worker that cannot start its job still leaves the job's record:
the failure is published as the job's own error row in the registry
(the spec carries the registry's path, so the row can be published
even when the game itself no longer loads), and a failure before
even that stands in the worker's log beside the spec. A worker
killed mid-run leaves the standing registry form: the job reads
`lost` once its heartbeat stales, with the reason the registry
itself states.

Run it as:

    python -m depthdriver.drivers.agentrun --game <DIR> --spec <FILE>

Nothing runs this by hand; `generate_start` spawns it.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

from depthdriver.core.jobs import ACTIVE, Job, Registry
from depthdriver.drivers import execute

SPEC_FILE = "run-spec.json"
LOG_FILE = "worker.log"
SPEC_SCHEMA = "dd.agent-run/1"


# ---- the server's side: write the spec, start the worker --------------

def start_detached(server, *, kind: str, backend_name: str | None,
                   plan_kw: dict) -> Job:
    """The production `generate_start` starter for the agent route:
    hand the run to a worker process and return the job as it stands
    at the handoff — queued, its id the worker will start it under.
    The step request publishes from the worker as it plans, exactly
    as it raced the starting session's first read before; callers
    read it back with `generate_status`, from any session.

    A worker that cannot be started is a refusal, in plain words
    naming the lifetime binding: the alternative the caller would
    fall back to is a run that dies with its session."""
    game = server.backend.store.game
    job_id = uuid.uuid4().hex[:12]
    session = execute.session_dir(game, job_id)
    session.mkdir(parents=True, exist_ok=True)
    plan = {
        "type_id": plan_kw.get("type_id"), "step": plan_kw.get("step"),
        "subject": plan_kw.get("subject"), "fields": plan_kw.get("fields") or {},
        "images": [str(p) for p in plan_kw.get("images") or []],
        "seed": plan_kw.get("seed"), "workflow": plan_kw.get("workflow"),
        "adjust": plan_kw.get("adjust") or "",
        "prompt": plan_kw.get("prompt"), "negative": plan_kw.get("negative"),
        "size": list(plan_kw["size"]) if plan_kw.get("size") else None,
        "pick": plan_kw.get("pick"), "drop": plan_kw.get("drop"),
        "exclude_streams": plan_kw.get("exclude_streams"),
        "panel": plan_kw.get("panel"),
    }
    spec = {"schema": SPEC_SCHEMA, "job_id": job_id, "kind": kind,
            "backend": backend_name, "jobs": str(server.jobs.path),
            "plan": plan}
    spec_path = session / SPEC_FILE
    tmp = spec_path.with_suffix(spec_path.suffix + ".tmp")
    tmp.write_text(json.dumps(spec, indent=1), encoding="utf-8")
    tmp.replace(spec_path)
    try:
        spawn_worker(game.root, spec_path, session / LOG_FILE)
    except OSError as exc:
        raise ValueError(
            f"this generation run cannot be started here: its worker "
            f"process could not be started ({exc}), and a run started "
            f"inside this session would die with the session — the job "
            f"lost whole, its step request unpublished. Start the run "
            f"where a worker can be started, or through the resident "
            f"service.") from None
    job = Job("generate", plan["subject"],
              {"kind": kind, "type": plan["type_id"], "step": plan["step"],
               "backend": "agent"},
              gpu=False, simulated=False)
    job.id = job_id
    job.step = plan["step"] or None
    return job


def spawn_worker(game_root: Path, spec_path: Path, log_path: Path,
                 *, popen=None) -> object:
    """Start the worker as its own process, in its own session, its
    output going to the log beside the spec. Detached on every
    platform this house runs on: a new session on POSIX, a detached
    process on Windows — the worker's lifetime is its own, never
    the spawning session's."""
    argv = [sys.executable, "-m", "depthdriver.drivers.agentrun",
            "--project", str(game_root), "--spec", str(spec_path)]
    kwargs: dict = {"stdin": subprocess.DEVNULL, "close_fds": True}
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    else:
        kwargs["start_new_session"] = True
    with open(log_path, "ab") as log:
        kwargs["stdout"] = log
        kwargs["stderr"] = subprocess.STDOUT
        return (popen or subprocess.Popen)(argv, **kwargs)


# ---- the worker's side --------------------------------------------------

def _publish_failure(spec: dict, exc: BaseException) -> None:
    """Leave the job's record when the worker cannot start the job:
    an error row in the registry the spec names, carrying the reason
    in plain words. Best-effort — a registry that cannot be written
    leaves the words in the worker's log instead."""
    plan = spec.get("plan") or {}
    job = Job("generate", plan.get("subject"),
              {"kind": spec.get("kind"), "type": plan.get("type_id"),
               "step": plan.get("step"), "backend": "agent"},
              gpu=False, simulated=False)
    job.id = spec["job_id"]
    job.step = plan.get("step") or None
    job.status = "error"
    job.error = (f"the run's worker could not start the job: "
                 f"{str(exc) or exc.__class__.__name__}")
    job.finished = time.time()
    try:
        registry = Registry(Path(spec["jobs"]))
        registry.jobs[job.id] = job
        registry.save()
    except Exception:
        print(f"agentrun: could not publish the failed job row: {exc}",
              file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dd-agentrun",
        description="Own one detached agent-route generate job "
                    "(issue #2720): start it in the shared registry "
                    "from a run spec and wait for it to finish.")
    parser.add_argument("--project", "--game", dest="game", required=True,
                        help="the game folder the run belongs to")
    parser.add_argument("--spec", required=True, type=Path,
                        help="the run spec generate_start wrote")
    args = parser.parse_args(argv)
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    try:
        from depthdriver.config.find import find_game
        from depthdriver.config.host import load_host
        from depthdriver.config.load import load_game
        from depthdriver.studio.backend import Backend

        root, _how = find_game(args.game)
        game = load_game(root)
        store = Backend(game).store
        plan = spec["plan"]
        job = execute.start_run(
            game, store, spec["kind"], backend_name=spec.get("backend"),
            registry=execute.registry_for(game), job_id=spec["job_id"],
            type_id=plan["type_id"], step=plan["step"],
            subject=plan["subject"], fields=plan["fields"],
            images=[Path(p) for p in plan["images"]], seed=plan["seed"],
            workflow=plan["workflow"], adjust=plan["adjust"],
            prompt=plan["prompt"], negative=plan["negative"],
            size=tuple(plan["size"]) if plan["size"] else None,
            host=load_host(), pick=plan["pick"], drop=plan["drop"],
            exclude_streams=plan["exclude_streams"], panel=plan["panel"])
    except Exception as exc:
        _publish_failure(spec, exc)
        print(f"agentrun: {exc}", file=sys.stderr, flush=True)
        return 1
    while job.status in ACTIVE:
        time.sleep(0.2)
    return 0 if job.status == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
