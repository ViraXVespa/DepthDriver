"""The studio's liveness: its exits on the record, and a read that
tells a down studio from a live one (issue #1241).

On 2026-12-10 the laptop studio exited silently at ~22:27–22:35 CST.
Nothing restarted it, nothing logged why it exited, and nothing
surfaced the outage — a human found it down, and its cause stands
UNMEASURED in HQ's record because the process left no last words
anywhere the programme reads. Every other long-lived laptop process
had a named substrate story by then (the watcher's lock and session
log, #833/#1041; the queue runner's own log); the studio had none.

This module is the studio's story, in two halves:

- The record. `dd studio` writes a liveness record beside the host
  file when it starts — its own identity, read from itself: the pid,
  the command line it was launched with, the substrate stamp
  (checkout, interpreter, version), the address it serves, the game.
  On every exit Python can see it finalizes the record: when, the
  exit kind (clean / interrupted / exception), the process exit code,
  the exception's type and message when there is one — the cause, on
  the record — and the last log lines the process produced (a ring
  over the root and uvicorn.error loggers; see LogRing). An exit
  Python cannot see — a hard kill, a power loss, a crash below the
  interpreter — leaves the record standing at "running", and the
  read names exactly that instead of inventing a cause: the absence
  is itself the measurement.
- The read. `status()` (surfaced as `dd studio --status`) probes the
  studio the way the heartbeat looks at the watcher: is it answering,
  and what checkout does its /info carry? Beside the record, that
  separates the states the programme needs to tell apart — serving
  (with the stamp, and the divergence named when the checkout has
  moved), down with a recorded cause, down with no record of leaving,
  and never recorded. The read is a read: it writes nothing, signals
  nothing, and identifies the process by the record's own command
  line, never by a port's say-so (the R4 rule: identity from the
  process itself, or not at all).

Restart-on-exit is refused, on the record (issue #1241): the deploy
path already owns starting the studio, with verification and
rollback (#639), and an independent restarter duplicates that
authority — it can relaunch old code against a rollback, or
crash-loop a broken deploy so the failure never stands as a down
state to be read. Detection plus the recorded cause is the gap this
issue names; the supervised restore stays the deploy job's, now
found within one heartbeat cycle instead of by a human opening the
page.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from depthdriver.config.host import host_path

RECORD_NAME = "studio-liveness.json"
LAST_LINES = 40

# The loggers whose lines are the studio process's last words: the
# root logger (the programme's own logging) and uvicorn.error (the
# serving shell's — uvicorn configures its own handlers at run time
# and its "uvicorn" logger does not propagate, but uvicorn.error's
# records pass through its handlers here before they reach it).
_RING_LOGGERS = ("", "uvicorn.error")


def liveness_path(env: dict | None = None) -> Path:
    """The record's home: beside the host file, the machine's own
    DepthDriver state — one studio per machine, so one record."""
    return host_path(env).parent / RECORD_NAME


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _write(path: Path, doc: dict) -> None:
    """Write the record whole: a reader mid-exit must never meet a
    torn file, so the new record replaces the old in one rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


class LogRing(logging.Handler):
    """A bounded ring of the last log lines the process produced.

    emit() runs on whatever thread logs, including inside the
    serving loop; it only formats and appends, so a logging hiccup
    can never take the studio down (logging's own handleError
    discipline covers the rest).
    """

    def __init__(self, keep: int = LAST_LINES) -> None:
        super().__init__()
        self._lines: deque[str] = deque(maxlen=keep)
        self.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._lines.append(self.format(record))
        except Exception:
            pass

    def lines(self) -> list[str]:
        return list(self._lines)


def attach_ring(ring: LogRing) -> None:
    for name in _RING_LOGGERS:
        logging.getLogger(name).addHandler(ring)


def detach_ring(ring: LogRing) -> None:
    for name in _RING_LOGGERS:
        logging.getLogger(name).removeHandler(ring)


def record_start(path: Path, *, pid: int, command: list[str],
                 checkout: str | None, interpreter: str, version: str,
                 host: str, port: int, game: str) -> dict:
    """The record as the studio starts: the process's own identity,
    read from itself — never inferred from a port or a process list."""
    doc = {
        "state": "running",
        "pid": pid,
        "command": list(command),
        "checkout": checkout,
        "interpreter": interpreter,
        "version": version,
        "host": host,
        "port": port,
        "game": game,
        "started_at": _now(),
        "exited_at": None,
        "exit_code": None,
        "exit_kind": None,
        "exit_detail": "",
        "last_lines": [],
    }
    _write(path, doc)
    return doc


def read_record(path: Path) -> dict | None:
    """The record as it stands, or None when no studio has written
    one (or it cannot be read — named by the caller as no record,
    never guessed at)."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def record_exit(path: Path, *, code: int, kind: str, detail: str = "",
                last_lines=()) -> dict | None:
    """Finalize the standing record with the exit's facts. A record
    that is not standing (already exited, or none) is left as it is —
    the first exit's account is the record."""
    doc = read_record(path)
    if doc is None or doc.get("state") != "running":
        return None
    doc.update({
        "state": "exited",
        "exited_at": _now(),
        "exit_code": code,
        "exit_kind": kind,
        "exit_detail": detail,
        "last_lines": list(last_lines),
    })
    _write(path, doc)
    return doc


class Supervision:
    """Run a serving body under the record: the start written on
    entry, the exit written on the way out, however it leaves. Clean
    return is code 0; KeyboardInterrupt is "interrupted"; anything
    else is "exception" with its type and message as the recorded
    cause, and propagates — supervision records the failure, it does
    not hide it.

    The record is a witness, never a gate: a start that cannot be
    written leaves the watch `unwatched` (the OSError, for the caller
    to name in its output) and the body still runs; an exit that
    cannot be written is dropped silently rather than mask the real
    exit with a bookkeeping error."""

    def __init__(self, path: Path, *, start: dict,
                 ring: LogRing | None = None) -> None:
        self.path = path
        self.start = start
        self.ring = ring
        self.unwatched: OSError | None = None

    def __enter__(self) -> "Supervision":
        try:
            record_start(self.path, **self.start)
        except OSError as exc:
            self.unwatched = exc
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        code, kind, detail = 0, "clean", ""
        if exc_type is not None:
            if issubclass(exc_type, KeyboardInterrupt):
                kind, detail = "interrupted", "KeyboardInterrupt"
            else:
                code, kind = 1, "exception"
                detail = f"{exc_type.__name__}: {exc}"
        if self.unwatched is None:
            try:
                record_exit(self.path, code=code, kind=kind, detail=detail,
                            last_lines=self.ring.lines()
                            if self.ring is not None else ())
            except OSError:
                pass
        return False


def supervised(path: Path, *, start: dict,
               ring: LogRing | None = None) -> Supervision:
    """The watch over one serving run — see Supervision."""
    return Supervision(path, start=start, ring=ring)


def _probe(host: str, port: int, pin: str, opener, timeout: float) -> dict:
    """The answering leg: GET /api/studio/info on the recorded (or
    configured) address. The substrate view it carries is the stamp
    leg. With a PIN set, a 401 is still an answer; the probe then
    logs in with the host file's own PIN — the programme reading its
    own studio with its own credentials — and asks again. Any
    transport failure is "not answering", never an exception."""
    bind = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    base = f"http://{bind}:{port}"
    out = {"answering": False, "checkout": None, "checkout_now": None,
           "diverged": None, "words": ""}

    def ask(cookie: str | None):
        req = urllib.request.Request(base + "/api/studio/info")
        if cookie:
            req.add_header("Cookie", cookie)
        return opener(req, timeout=timeout)

    try:
        try:
            resp = ask(None)
        except urllib.error.HTTPError as err:
            if err.code != 401 or not pin:
                out["answering"] = True  # something answered, in refusal
                out["words"] = (f"the studio answered HTTP {err.code} — it is "
                                "up, but its /info could not be read")
                return out
            login = urllib.request.Request(
                base + "/api/studio/login",
                data=json.dumps({"pin": pin}).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            try:
                resp = opener(login, timeout=timeout)
            except urllib.error.HTTPError as login_err:
                out["answering"] = True
                out["words"] = (f"the studio answered on {host}:{port} but "
                                f"the host file's PIN did not open it (HTTP "
                                f"{login_err.code}) — it is up; its stamp "
                                "could not be read")
                return out
            cookie = resp.headers.get("Set-Cookie", "").split(";")[0] or None
            try:
                resp = ask(cookie)
            except urllib.error.HTTPError as err:
                out["answering"] = True
                out["words"] = (f"the studio answered HTTP {err.code} even "
                                "after login — it is up, but its /info "
                                "could not be read")
                return out
        with resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return out
    out["answering"] = True
    substrate = payload.get("substrate") or {}
    out["checkout"] = substrate.get("checkout")
    out["checkout_now"] = substrate.get("checkout_now")
    out["diverged"] = substrate.get("diverged")
    out["words"] = substrate.get("words") or ""
    return out


def status(env: dict | None = None, *, path: Path | None = None,
           host: str | None = None, port: int | None = None,
           pin: str = "", opener=None, timeout: float = 3.0) -> dict:
    """The liveness read: the record and the probe, named as one
    state. Pure read — writes nothing, signals nothing.

    States: "serving" (answering; the stamp and its divergence ride
    along), "down-recorded" (not answering; the record carries the
    exit and its cause), "down-unrecorded" (not answering and the
    record still stands at running: the process left without its
    exit being seen — killed, power, a crash below Python; the read
    says so and invents nothing), "no-record" (not answering and no
    record stands)."""
    path = liveness_path(env) if path is None else path
    record = read_record(path)
    if host is None:
        host = (record or {}).get("host") or "127.0.0.1"
    if port is None:
        port = int((record or {}).get("port") or 8189)
    probe = _probe(host, port, pin, opener or urllib.request.urlopen, timeout)
    out = {"state": "", "answering": probe["answering"],
           "checkout": probe["checkout"], "diverged": probe["diverged"],
           "record": record, "words": ""}
    if probe["answering"]:
        out["state"] = "serving"
        stamp = (probe["checkout"] or "unreadable")[:12]
        out["words"] = (f"the studio is answering on {host}:{port}, "
                        f"serving checkout {stamp}"
                        + (f" — {probe['words']}" if probe["words"] else ""))
    elif record is None:
        out["state"] = "no-record"
        out["words"] = (f"nothing answers on {host}:{port}, and no liveness "
                        "record stands on this machine — no studio has "
                        "recorded a start, or the record is gone")
    elif record.get("state") == "exited":
        out["state"] = "down-recorded"
        detail = record.get("exit_detail") or ""
        out["words"] = (
            f"the studio is down: it exited at {record.get('exited_at')} "
            f"({record.get('exit_kind')}, exit code {record.get('exit_code')}"
            + (f" — {detail}" if detail else "") + ")"
            + (f"; its last words are in {path}"
               if record.get("last_lines") else ""))
    else:
        out["state"] = "down-unrecorded"
        out["words"] = (
            f"the studio is down and left no exit record: the record still "
            f"stands at running (pid {record.get('pid')}, started "
            f"{record.get('started_at')}, checkout "
            f"{(record.get('checkout') or 'unreadable')[:12]}), so the "
            "process left without its exit being seen — a hard kill, a "
            "power loss, or a crash below Python; no cause can be named "
            "from the record")
    return out
