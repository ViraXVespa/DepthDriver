"""Job registry for the studio. Jobs run in threads; the page polls events by sequence number.

The registry is kept in memory and mirrored to one JSON file. The file is a live record,
not a snapshot: while a job runs, its owning process republishes the file on a short tick
— the job's stage, progress and events, plus a heartbeat stamp per job — so any other
process that opens the same file (the studio server, an MCP server, a second studio) can
follow the run as it happens, not only after it finishes. A job whose owner is alive
(heartbeat fresh) reads as running in every process; a job left active by a process that
stopped reads `lost` once its heartbeat goes stale. A reload (or a server restart) still
lists finished jobs.

Every save takes a lock beside the file and re-reads before it writes, so two processes
on the same file cannot erase each other's jobs. A model job is refused while another
model job on that file is still queued or running. Finished jobs past KEEP leave memory
as well as the file, and a finished job keeps the same 200 events in memory that the
file does.

Cancel is a request. In the owning process it is the job's own flag, which job bodies
poll at stage boundaries. From another process it is a small file beside the registry
(the same `cancel/<job id>.json` the store's request_cancel writes): the owner absorbs
it on its tick and the body's next poll stops the run.
"""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Iterator

ACTIVE = ("queued", "running")
# Every word a job's status can be. The studio API and the studio JS take
# their job words from here (the JS maps are pinned to this list by a guard
# test); a status read back from the jobs file that is not in this list is
# treated as `lost`.
STATUSES = ("queued", "running", "done", "failed", "error", "cancelled", "lost")
KEEP = 60  # finished jobs kept in the file
FLUSH_TICK = 0.5   # seconds between live republishes while a job runs
HEARTBEAT_STALE = 15.0  # an active job whose heartbeat is older than this reads lost


def _live(row: dict, now: float) -> bool:
    """An active row is a live run only while its owner's heartbeat is fresh."""
    try:
        heartbeat = float(row.get("heartbeat") or 0)
    except (TypeError, ValueError):
        return False
    return heartbeat > 0 and now - heartbeat <= HEARTBEAT_STALE


class Cancelled(Exception):
    """Raised inside a job body when the page asked to cancel."""


class GpuBusy(Exception):
    """Raised when a model job is started while another model job on this file is still going."""

    def __init__(self, job: "Job") -> None:
        self.job = job
        super().__init__(f"{job.cmd} is running. One model job runs at a time.")


def _event_kept(event: object) -> bool:
    """An event the registry can show. Anything else — a bare value, a missing
    sequence number, a boolean (which is an int in Python) — is dropped on load
    so one bad event cannot stop the studio from starting."""
    if not isinstance(event, dict):
        return False
    seq = event.get("seq")
    return isinstance(seq, int) and not isinstance(seq, bool)


def _acquire_lock(fh) -> None:
    """Block until this process holds the registry lock, or 30 seconds have passed.

    The lock covers one byte at the start of the file. On Windows that
    region cannot be read while another handle holds it, so this never
    reads the byte: an empty file gets one byte, then the lock is tried
    until it lands."""
    deadline = time.time() + 30
    try:
        fh.seek(0, os.SEEK_END)
        if fh.tell() == 0:
            fh.write(b"\0")
            fh.flush()
    except OSError:
        pass  # the other holder already wrote the byte and still has it locked
    try:
        fh.seek(0)
    except OSError:
        pass
    if os.name == "nt":
        import msvcrt
        while True:
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                if time.time() > deadline:
                    raise TimeoutError("the jobs file lock is still held after 30 seconds")
                time.sleep(0.02)
    import fcntl
    while True:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if time.time() > deadline:
                raise TimeoutError("the jobs file lock is still held after 30 seconds")
            time.sleep(0.02)


def _release_lock(fh) -> None:
    if os.name == "nt":
        import msvcrt
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        return
    import fcntl
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


class Job:
    def __init__(self, cmd: str, subject: str | None, args: dict, *, gpu: bool, simulated: bool) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.cmd = cmd
        self.subject = subject
        self.args = args
        self.gpu = gpu
        self.simulated = simulated
        self.status = "queued"
        self.stage = ""
        self.pct = 0.0
        self.events: list[dict] = []
        self.result: dict | None = None
        self.error: str | None = None
        self.created = time.time()
        self.finished: float | None = None
        self.heartbeat = 0.0  # the owning process's last live stamp for this job
        self.cancel_requested = False
        self.cancel_hook: Callable[[], None] | None = None
        self.step: str | None = None
        self.ask_about: dict = {}       # {"action": "type/step/cmd", "workflow": id}: what "Did that work?" marks
        self.answer: dict | None = None  # {"state", "note", "at"} once the page answered
        self.seen: float | None = None  # when the page last looked at this job (issue #1903)
        self._lock = threading.Lock()

    # Called from the job body.
    def _next_seq(self) -> int:
        """The next event number. The list is trimmed, and a reload restores
        only its tail, so the length is not a sequence number."""
        if not self.events:
            return 1
        return max(int(e.get("seq") or 0) for e in self.events) + 1

    def emit(self, kind: str, msg: str = "", pct: float | None = None, **extra: object) -> None:
        with self._lock:
            if pct is not None:
                self.pct = max(0.0, min(100.0, float(pct)))
            if kind == "stage":
                self.stage = msg
            self.events.append({"seq": self._next_seq(), "t": round(time.time(), 3), "kind": kind,
                                "msg": msg, "pct": round(self.pct, 1), **extra})
            if len(self.events) > 2000:
                self.events = self.events[-2000:]

    def check_cancel(self) -> None:
        if self.cancel_requested:
            raise Cancelled()

    def sleep(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end:
            self.check_cancel()
            time.sleep(min(0.05, max(0.0, end - time.time())))
        self.check_cancel()

    def view(self, since: int = 0) -> dict:
        with self._lock:
            return {
                "id": self.id, "cmd": self.cmd, "subject": self.subject, "args": self.args,
                "status": self.status, "stage": self.stage, "pct": round(self.pct, 1),
                "simulated": self.simulated, "gpu": self.gpu, "step": self.step,
                "ask_about": dict(self.ask_about), "answer": dict(self.answer) if self.answer else None,
                "seen": self.seen,
                "created": self.created, "finished": self.finished,
                "heartbeat": self.heartbeat, "cancel_requested": self.cancel_requested,
                "result": self.result, "error": self.error,
                "events": [e for e in self.events if e["seq"] > since],
                "last_seq": self.events[-1]["seq"] if self.events else 0,
            }

    def row(self) -> dict:
        v = self.view(10 ** 9)
        v.pop("events")
        return v

    def _absorb(self, row: dict, now: float) -> None:
        """Take another process's published state for this job (a watcher
        refreshing a run it does not own). The status follows the live rule:
        active with a stale heartbeat reads lost here, and revives if the
        owner's heartbeat does."""
        with self._lock:
            status = row.get("status", "lost")
            if status not in STATUSES:
                status = "lost"
            if status in ACTIVE and not _live(row, now):
                status = "lost"
                self.error = self.error or "The studio server stopped while this job ran."
            self.status = status
            self.stage = row.get("stage", "")
            self.step = row.get("step")
            self.ask_about = dict(row.get("ask_about") or {})
            self.answer = row.get("answer") or None
            try:
                self.seen = float(row["seen"]) if row.get("seen") is not None else None
            except (TypeError, ValueError):
                self.seen = None
            try:
                self.pct = float(row.get("pct") or 0)
            except (TypeError, ValueError):
                self.pct = 0.0
            self.result = row.get("result")
            if status != "lost":
                self.error = row.get("error")
            self.finished = row.get("finished")
            try:
                self.heartbeat = float(row.get("heartbeat") or 0)
            except (TypeError, ValueError):
                self.heartbeat = 0.0
            self.cancel_requested = self.cancel_requested or bool(row.get("cancel_requested"))
            self.events = list(row.get("events") or [])


class Registry:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.jobs: dict[str, Job] = {}
        self._owned: set[str] = set()  # job ids this process started and runs
        self._lock = threading.Lock()
        self._stamp: tuple[int, int] | None = None  # the file as last read or written here
        self._flusher: threading.Thread | None = None
        self._load()

    # ---- the shared file ------------------------------------------------

    def _file_stamp(self) -> tuple[int, int] | None:
        try:
            st = self.path.stat()
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def _read_rows(self) -> list[dict] | None:
        """The file's job rows, or None when the file cannot be read.

        Valid JSON of the wrong shape starts empty rather than raising: a
        list at the root, a jobs value that is not a list, a row that is
        not an object. Events without an integer sequence number are
        dropped, so listing jobs cannot raise KeyError on seq."""
        try:
            root = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(root, dict):
            return []
        rows = root.get("jobs")
        if not isinstance(rows, list):
            return []
        clean = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            events = row.get("events")
            row["events"] = [e for e in events if _event_kept(e)] if isinstance(events, list) else []
            clean.append(row)
        return clean

    def _job_from_row(self, row: dict, now: float) -> Job:
        job = Job(row.get("cmd", "?"), row.get("subject"), row.get("args") or {},
                  gpu=bool(row.get("gpu")), simulated=bool(row.get("simulated")))
        job.id = row.get("id", job.id)
        job.created = float(row.get("created") or 0)
        job._absorb(row, now)
        return job

    def _merge(self, rows: list[dict]) -> None:
        """Fold the file's rows into memory. Caller holds the lock. Jobs this
        process owns keep their live objects — only a cancel request is taken
        from the file for them; every other row refreshes the watcher's copy."""
        now = time.time()
        for row in rows:
            jid = row.get("id")
            if not jid:
                continue
            if jid in self._owned:
                job = self.jobs.get(jid)
                if job is not None and row.get("cancel_requested"):
                    job.cancel_requested = True
                continue
            job = self.jobs.get(jid)
            if job is None:
                self.jobs[jid] = self._job_from_row(row, now)
            else:
                job._absorb(row, now)
        self._retain()

    def _retain(self) -> list[Job]:
        """Drop finished jobs past KEEP and cap a finished job's events at
        200, the same bound the file uses. Caller holds the registry lock.
        A job that is still queued or running stays, events and all."""
        jobs = sorted(self.jobs.values(), key=lambda j: j.created)
        done = [j for j in jobs if j.status not in ACTIVE]
        for j in done[:-KEEP]:
            self.jobs.pop(j.id, None)
            self._owned.discard(j.id)
        for j in done[-KEEP:]:
            with j._lock:
                if len(j.events) > 200:
                    j.events = j.events[-200:]
        kept = {j.id for j in done[-KEEP:]}
        return [j for j in jobs if j.status in ACTIVE or j.id in kept]

    def _load(self) -> None:
        rows = self._read_rows()
        if rows is None:
            return
        with self._lock:
            self._merge(rows)
            self._stamp = self._file_stamp()

    def refresh(self) -> None:
        """Re-read the file if another process republished it, so reads here
        follow runs this process did not start."""
        stamp = self._file_stamp()
        if stamp is None or stamp == self._stamp:
            return
        rows = self._read_rows()
        if rows is None:
            return
        with self._lock:
            if stamp == self._stamp:
                return  # our own save landed between the stat and the lock
            self._merge(rows)
            self._stamp = stamp

    @contextlib.contextmanager
    def _file_lock(self) -> Iterator[None]:
        """The cross-process lock beside the jobs file. Not reentrant: do not
        call save or start while already inside it."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path.with_name(self.path.name + ".lock"), "a+b")
        try:
            _acquire_lock(fh)
            try:
                yield
            finally:
                _release_lock(fh)
        finally:
            fh.close()

    def _reload_for_write(self) -> None:
        """Fold the file into memory before a write. Caller holds both locks,
        so the merge and the write that follows are one publication."""
        rows = self._read_rows()
        if rows is None:
            return
        self._merge(rows)
        self._stamp = self._file_stamp()

    def _publish(self) -> None:
        """Write memory to the file. Caller holds both locks."""
        keep = self._retain()
        rows = []
        for j in keep:
            v = j.view(0)
            v["events"] = v["events"][-200:]
            rows.append(v)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The temp name carries the pid: two processes must not write through
        # the same temp file. The file lock keeps their replaces apart too.
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"schema": "dd.studio.jobs/1", "jobs": rows}, indent=1) + "\n", encoding="utf-8")
        tmp.replace(self.path)
        self._stamp = self._file_stamp()

    def save(self) -> None:
        # Re-read under the file lock before writing, so a save never
        # replaces the shared record with a stale copy — another process's
        # jobs included, and a cancel request for a job we own above all.
        with self._file_lock():
            with self._lock:
                self._reload_for_write()
                self._publish()

    # ---- cancel relay -----------------------------------------------------

    def _cancel_path(self, job_id: str) -> Path:
        return self.path.parent / "cancel" / f"{job_id}.json"

    def _absorb_cancel_file(self, job: Job) -> None:
        """A cancel asked from another process lands as a file beside the
        registry (the store's request_cancel writes the same file); the owner
        takes it up here and the job body's next cancel poll stops the run."""
        path = self._cancel_path(job.id)
        if path.is_file():
            job.cancel_requested = True
            try:
                path.unlink()
            except OSError:
                pass

    def owns(self, job_id: str) -> bool:
        return job_id in self._owned

    def request_cancel(self, job_id: str) -> Job | None:
        """Ask for a job to stop, from whichever process is asked. A job this
        process owns takes the flag directly; a job owned elsewhere gets the
        request file its owner absorbs on its tick."""
        self.refresh()
        job = self.jobs.get(job_id)
        if job is None or job.status not in ACTIVE:
            return job
        job.cancel_requested = True
        if job_id not in self._owned:
            path = self._cancel_path(job_id)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"job": job_id, "at": time.time()}) + "\n", encoding="utf-8")
            except OSError:
                pass
        return job

    # ---- reads --------------------------------------------------------------

    def busy_gpu(self) -> Job | None:
        self.refresh()
        with self._lock:
            for j in self.jobs.values():
                if j.gpu and j.status in ACTIVE:
                    return j
        return None

    def get(self, job_id: str) -> Job | None:
        self.refresh()
        return self.jobs.get(job_id)

    def rows(self) -> list[dict]:
        self.refresh()
        return [j.row() for j in sorted(self.jobs.values(), key=lambda j: -j.created)]

    # ---- running --------------------------------------------------------------

    def _ensure_flusher(self) -> None:
        with self._lock:
            if self._flusher is not None:
                return
            thread = threading.Thread(target=self._flush_loop, name="studio-jobs-flush", daemon=True)
            self._flusher = thread
        thread.start()

    def _flush_loop(self) -> None:
        """Republish while any job of ours runs: progress and heartbeats out,
        cancel files in. Stops on its own once nothing of ours is active."""
        while True:
            time.sleep(FLUSH_TICK)
            with self._lock:
                active = [j for j in self.jobs.values()
                          if j.id in self._owned and j.status in ACTIVE]
                if not active:
                    self._flusher = None
                    return
                now = time.time()
                for j in active:
                    j.heartbeat = now
                    self._absorb_cancel_file(j)
            self.save()

    def start(self, job: Job, body: Callable[[Job], dict]) -> Job:
        with self._file_lock():
            with self._lock:
                self._reload_for_write()
                if job.gpu:
                    for other in self.jobs.values():
                        if other.gpu and other.status in ACTIVE:
                            raise GpuBusy(other)
                self.jobs[job.id] = job
                self._owned.add(job.id)
                job.heartbeat = time.time()
                self._publish()
        self._ensure_flusher()

        def run() -> None:
            job.status = "running"
            job.emit("stage", "Starting", 0)
            try:
                job.result = body(job) or {}
                job.status = "done" if job.result.get("ok", True) else "failed"
                if job.status == "failed" and not job.error and ("reason" in job.result or "error" in job.result):
                    # The reason rides the job itself, not only the result's
                    # own keys: the build/check jobs (body, smooth, edit,
                    # mesh, proportion) carry theirs as the result's
                    # `reason` — the mesh report's last try saying why
                    # nothing was kept, a ComfyUI failure included — and a
                    # job's readers — the studio page, the smoke sweep —
                    # read `error`. A result that carries a reason field
                    # but leaves it empty says so in words rather than
                    # leaving the job blank. Verdict results (a review's
                    # fail) carry no reason field: they speak through
                    # their verdict and stay error-free, as designed.
                    job.error = (str(job.result.get("reason") or job.result.get("error") or "").strip()
                                 or "the job reported a failure without giving a reason")
                    job.emit("log", f"failed: {job.error}")
                job.emit("stage", "Done" if job.status == "done" else "Finished with a fail", 100)
            except Cancelled:
                job.status = "cancelled"
                job.emit("stage", "Cancelled")
            except Exception as exc:  # the page shows the message; the log keeps the detail
                job.status = "error"
                job.error = str(exc) or exc.__class__.__name__
                job.emit("log", f"error: {job.error}")
            finally:
                job.finished = time.time()
                try:
                    self._cancel_path(job.id).unlink(missing_ok=True)
                except OSError:
                    pass
                self.save()

        threading.Thread(target=run, name=f"studio-job-{job.id}", daemon=True).start()
        return job
