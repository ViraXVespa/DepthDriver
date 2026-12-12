"""Opt-in anonymous telemetry: the client half of the roadmap item.

Off by default. A user who turns it on in the host file ([telemetry]
enabled = true) shares anonymous numbers only — a hardware hash (a
hardware *class*: GPU model name + total VRAM, hashed; never a serial or
any per-machine identity), which workflow ran, its peak VRAM, how long it
took, tune iteration counts, benchmark batch scores and pass/fail results — to feed the community
hardware recommendations. No prompts, pictures, names or game content are
ever put in a report; the report builders below only accept the fixed
fields each event defines.

Every report is readable before it is sent: reports are appended, as the
exact JSON bodies that will be posted, to a spool file beside the host
file (telemetry-spool.jsonl). `dd telemetry` shows what is pending,
`dd telemetry send` posts it, `dd telemetry clear` drops it unsent. The
spool is never trimmed: a spooled report stays there until a flush sends
it or the user clears it — nothing already spooled is ever discarded
silently. (Until #1258 the spool silently kept only the newest 500
lines, dropping the oldest unsent reports; the promise above is the
contract, so the trim went, not the promise.)

Sending is fire-and-forget: a flush posts with a 3-second timeout, stops
at the first failure and keeps what it could not send for the next flush.
Nothing here ever raises into the work that triggered a report, and a
report that does not fit the endpoint's caps is dropped, never truncated.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from depthdriver import __version__
from depthdriver.config.host import host_path, load_host

DEFAULT_ENDPOINT = "https://depthdriver-telemetry.viraxvespa.workers.dev"
_TIMEOUT_S = 3.0
_MAX_EVENT_CHARS = 64
_MAX_PROPS_BYTES = 4096
_MAX_BODY_BYTES = 8192
_FLUSH_LIMIT = 50

_lock = threading.Lock()
_flush_guard = threading.Lock()
_kick_lock = threading.Lock()
_flush_thread: threading.Thread | None = None


# ---- configuration ------------------------------------------------------

def settings(host: dict | None = None) -> dict:
    host = load_host() if host is None else host
    section = host.get("telemetry") or {}
    return {
        "enabled": bool(section.get("enabled", False)),
        "endpoint": str(section.get("endpoint") or DEFAULT_ENDPOINT).rstrip("/"),
    }


def enabled(host: dict | None = None) -> bool:
    return settings(host)["enabled"]


def spool_path(host: dict | None = None) -> Path:
    host = load_host() if host is None else host
    return Path(host["_path"]).parent / "telemetry-spool.jsonl"


def _write_spool(path: Path, text: str) -> None:
    """Replace the spool's whole content atomically: write a temp file
    beside it and rename over. A reader — this process or another, e.g.
    `dd telemetry preview` while a run spools — always opens a complete
    old or new file, never a half-rewritten one. (The in-place rewrite
    this replaces could be read mid-truncate as an empty spool: the
    #599 flake, where a flush's write-back raced the reader.)"""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


# ---- the hardware hash ----------------------------------------------------

def hardware_hash(client) -> str | None:
    """A short hash of the hardware class: GPU model name + total VRAM.
    Identical hardware gives the identical hash on every machine that has
    it, which is the point — reports group by hardware for the community
    recommendations without identifying any one machine. None when
    ComfyUI does not answer with a device."""
    if client is None:
        return None
    name_fn = getattr(client, "device_name", None)
    vram_fn = getattr(client, "device_vram", None)
    if name_fn is None or vram_fn is None:
        return None
    try:
        name, vram = name_fn(), vram_fn()
    except Exception:
        return None
    if not name or not vram:
        return None
    return hashlib.sha256(f"{name}|{vram[0]}".encode("utf-8")).hexdigest()[:16]


# ---- reporting ------------------------------------------------------------

def _body(event: str, props: dict | None) -> dict | None:
    """The exact POST body for one report, or None when it cannot fit the
    endpoint's caps (an oversize report is dropped, never truncated)."""
    if not event or len(event) > _MAX_EVENT_CHARS:
        return None
    body: dict = {"event": event, "app_version": __version__}
    if props:
        if len(json.dumps(props).encode("utf-8")) > _MAX_PROPS_BYTES:
            return None
        body["props"] = props
    if len(json.dumps(body).encode("utf-8")) > _MAX_BODY_BYTES:
        return None
    return body


def report(event: str, props: dict | None = None, *, host: dict | None = None, kick: bool = True) -> bool:
    """Spool one report and kick a background flush. Returns True when the
    report was spooled. A no-op (False) when telemetry is off, the report
    does not fit the caps, or the spool cannot be written — reporting never
    raises into the work that triggered it."""
    try:
        if not enabled(host):
            return False
        body = _body(event, props)
        if body is None:
            return False
        path = spool_path(host)
        with _lock:
            lines: list[str] = []
            if path.is_file():
                lines = path.read_text(encoding="utf-8").splitlines()
            lines.append(json.dumps(body))
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_spool(path, "\n".join(lines) + "\n")
    except Exception:
        return False
    if kick:
        _kick_flush(host)
    return True


def pending(host: dict | None = None) -> list[dict]:
    """The spooled reports, verbatim — what `dd telemetry preview` shows
    and what a flush would post, in order. Takes the spool lock, like
    every other access: a read must never interleave with a rewrite
    (#599). Callers already holding the lock use `_pending`."""
    with _lock:
        return _pending(host)


def _pending(host: dict | None = None) -> list[dict]:
    path = spool_path(host)
    if not path.is_file():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            out.append(parsed)
    return out


def clear(host: dict | None = None) -> int:
    """Drop every pending report unsent. Returns how many were dropped."""
    with _lock:
        count = len(_pending(host))
        path = spool_path(host)
        if path.is_file():
            path.unlink()
        return count


# ---- sending ----------------------------------------------------------------

def _post(endpoint: str, body: dict, opener) -> bool:
    data = json.dumps(body).encode("utf-8")
    # The User-Agent names the client honestly (the collector stores no
    # user agent; it is transport only) — and Cloudflare refuses the
    # default Python-urllib agent outright, so an unnamed client would
    # never get a report through.
    req = urllib.request.Request(endpoint + "/", data=data,
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": f"DepthDriver/{__version__}"})
    try:
        with opener(req, timeout=_TIMEOUT_S) as resp:
            return resp.status == 204
    except Exception:
        return False


def flush(host: dict | None = None, *, opener=None) -> tuple[int, int]:
    """Post pending reports, oldest first. Returns (sent, kept). Stops at
    the first failure and keeps the rest (and everything after it) in the
    spool for the next flush. Never raises.

    Exactly one flush sends at a time, whichever path called it — the
    background kick from report() or an explicit `dd telemetry send`.
    A flush that arrives while another is already sending claims
    nothing and returns at once: the in-flight flush owns the pending
    reports, so one spooled report is posted by exactly one flush, and
    anything that flush cannot send stays spooled for the next one."""
    if not _flush_guard.acquire(blocking=False):
        with _lock:
            return (0, len(_pending(host)))
    try:
        opener = opener or urllib.request.urlopen
        cfg = settings(host)
        with _lock:
            bodies = _pending(host)
        if not cfg["enabled"]:
            return (0, len(bodies))
        if not bodies:
            return (0, 0)
        sent = 0
        for body in bodies[:_FLUSH_LIMIT]:
            if not _post(cfg["endpoint"], body, opener):
                break
            sent += 1
        with _lock:
            # The spool lock is not held while posting, so new reports
            # may have been spooled meanwhile: drop exactly one spool
            # entry per posted body and keep everything else, new
            # arrivals included.
            kept = _pending(host)
            for body in bodies[:sent]:
                with contextlib.suppress(ValueError):
                    kept.remove(body)
            if not sent:
                # Nothing posted, so nothing to drop: the spool on disk
                # already holds exactly `kept` (report() maintains it
                # under this same lock). Rewriting it anyway is a write
                # with no purpose — and a background flush's late write
                # can land in a directory its owner is already removing
                # (the #599 recurrence: a kicked flush outliving a
                # test's temp dir, its write-back re-creating the spool
                # mid-rmtree). A flush that sends nothing writes nothing.
                return (0, len(kept))
            path = spool_path(host)
            try:
                if kept:
                    _write_spool(path, "".join(json.dumps(b) + "\n" for b in kept))
                elif path.is_file():
                    path.unlink()
            except Exception:
                pass
            return (sent, len(kept))
    finally:
        _flush_guard.release()


def _kick_flush(host: dict | None) -> None:
    """Flush in a daemon thread so the triggering work never waits on the
    network. One flush at a time; a report spooled during a flush is
    picked up by the next kick. The kick lock keeps the thread handle
    exact — two racing reports cannot start two threads and leave one
    untracked — so `_flush_thread` always names the one writer
    wait_for_flush() must join."""
    global _flush_thread
    with _kick_lock:
        if _flush_thread is not None and _flush_thread.is_alive():
            return

        def go() -> None:
            try:
                flush(host)
            except Exception:
                pass

        _flush_thread = threading.Thread(target=go, daemon=True)
        _flush_thread.start()


def wait_for_flush(timeout: float | None = None) -> bool:
    """Wait until no kicked background flush is running; True when the
    module is quiet, False when the timeout ran out first.

    This is the spool's lifecycle edge. report() hands sending to a
    daemon thread, so the thread can outlive the work that triggered it;
    a caller that is about to remove or replace the host directory — a
    test's temporary directory, an installer swapping a config folder —
    calls this first. After it returns True, nothing will write the
    spool again until the next report. (Before this existed, a kicked
    flush's write-back could re-create the spool inside a directory
    being removed and fail the removal: the #599 recurrence.) An
    explicit flush() is synchronous — its caller already owns its
    lifecycle and needs no waiting."""
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        thread = _flush_thread
        if thread is None or thread is threading.current_thread() \
                or not thread.is_alive():
            return True
        if deadline is None:
            thread.join()
        else:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            thread.join(remaining)


# ---- reporting a benchmark batch ------------------------------------------------

def report_bench_batch(batch: dict, *, client=None, host: dict | None = None) -> int:
    """Spool one `bench_result` report per setup per task in a finished
    benchmark batch. Returns how many reports were spooled (0 when
    telemetry is off).

    Props per report: setup (the model setup id), task, seeds (the batch's
    seed set), fingerprint (the suite fingerprint the batch ran under),
    and the task's scores — for the picture tasks: runs/judged/passed,
    accuracy, median_seconds, peak_vram_mib, and where the task produced
    them, consistency_off_palette_worst / consistency_accent_retention
    (make and style) and adherence (style); for the tune task:
    tune_status (the stop word when the loop did not pass), tune_turns
    (when it passed) and tune_limit. Plus hw, the hardware-class hash,
    when ComfyUI names its device. Absent measures are omitted, never
    invented. No prompts, pictures, file paths or game content are in a
    report — a batch's scores only, exactly like the other events."""
    if not enabled(host):
        return 0
    hw = hardware_hash(client)
    count = 0
    for setup_id, tasks in (batch.get("setups") or {}).items():
        for task, entry in (tasks or {}).items():
            scores = (entry or {}).get("scores") or {}
            props: dict = {"setup": setup_id, "task": task,
                           "seeds": batch.get("seeds"),
                           "fingerprint": batch.get("fingerprint")}
            if task == "tune":
                props["tune_status"] = scores.get("status")
                if scores.get("turns") is not None:
                    props["tune_turns"] = scores["turns"]
                if scores.get("limit") is not None:
                    props["tune_limit"] = scores["limit"]
            else:
                for key in ("runs", "judged", "passed", "accuracy",
                            "median_seconds", "peak_vram_mib", "adherence"):
                    if scores.get(key) is not None:
                        props[key] = scores[key]
                consistency = scores.get("consistency") or {}
                if consistency.get("off_palette_worst") is not None:
                    props["consistency_off_palette_worst"] = consistency["off_palette_worst"]
                if consistency.get("accent_retention") is not None:
                    props["consistency_accent_retention"] = consistency["accent_retention"]
            props = {k: v for k, v in props.items() if v is not None}
            if hw:
                props["hw"] = hw
            if report("bench_result", props, host=host):
                count += 1
    return count


# ---- measuring a model run ----------------------------------------------------

class _PeakVram:
    """Peak whole-card VRAM used while a run goes, polled from the client
    (the smoke runner's _VramPoll measures the same way). A poll that
    never answers leaves the peak unknown (None), never a guessed number."""

    def __init__(self, client) -> None:
        self._fn = getattr(client, "device_vram", None) if client is not None else None
        self._peak: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._fn is None:
            return

        def loop() -> None:
            while True:
                try:
                    got = self._fn()
                except Exception:
                    got = None
                if got:
                    used = got[0] - got[1]
                    self._peak = used if self._peak is None else max(self._peak, used)
                if self._stop.wait(0.5):
                    return

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def peak_mib(self) -> int | None:
        return None if self._peak is None else round(self._peak / (1024 * 1024))


@contextlib.contextmanager
def measure_run(client, *, model: str, kind: str, host: dict | None = None):
    """Time and VRAM-watch one model run; on exit, spool a `model_run`
    report. The caller sets state["ok"] = True when the run succeeded; an
    exception leaves it False and propagates. A pure passthrough (no
    polling, no reporting) when telemetry is off.

    Props: model (the workflow id — the model setup that ran), kind,
    seconds, vram_mib (peak, when measurable), ok, hw (hardware hash,
    when ComfyUI names its device)."""
    state = {"ok": False}
    if not enabled(host):
        yield state
        return
    poll = _PeakVram(client)
    poll.start()
    started = time.monotonic()
    try:
        yield state
    finally:
        poll.stop()
        props: dict = {"model": model, "kind": kind,
                       "seconds": round(time.monotonic() - started, 2),
                       "ok": bool(state["ok"])}
        peak = poll.peak_mib()
        if peak is not None:
            props["vram_mib"] = peak
        hw = hardware_hash(client)
        if hw:
            props["hw"] = hw
        report("model_run", props, host=host)
