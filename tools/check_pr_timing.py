#!/usr/bin/env python3
"""The check_pr timing recorder (issue #2036): one durable timing
row per run.

    TimingRecorder(path, mode).install() arms the recorder;
    write(verdict) appends the run's row.

The row is one JSON object per line with named fields (start, end,
duration_s, mode, verdict, pid), appended to the caller's log path —
never rewritten — so the log reads as data: one row per run, cost
questions answered by reading it. Exactly one row per run, however
the run ends: write() is idempotent, and install() arms the two
exits a plain return never reaches — an atexit fallback (verdict
"incomplete": the run died by exception or interpreter shutdown
before naming a verdict) and handlers for SIGTERM/SIGINT/SIGHUP
(verdict "killed": a cap or a person stopped the run; the handler
writes the row, restores the default disposition and re-raises the
signal so the run's exit still reads as killed). A write failure is
reported on stderr and swallowed: the accounting must never flip
the gate it measures. A run killed by SIGKILL cannot write anything
from inside the process; that is the one case no in-process
instrument can cover.
"""
from __future__ import annotations

import atexit
import datetime
import json
import os
import signal
import sys
import time
from pathlib import Path


def _utc_stamp(when: float) -> str:
    return datetime.datetime.fromtimestamp(
        when, tz=datetime.timezone.utc).isoformat()


class TimingRecorder:
    """Writes one run's timing row to the durable log (issue #2036)."""

    def __init__(self, path: Path, mode: str) -> None:
        self.path = path
        self.mode = mode
        self.started_wall = time.time()
        self.started_mono = time.monotonic()
        self.verdict: str | None = None
        self._written = False

    def write(self, verdict: str | None = None) -> None:
        if self._written:
            return
        self._written = True
        ended_wall = time.time()
        row = {
            "start": _utc_stamp(self.started_wall),
            "end": _utc_stamp(ended_wall),
            "duration_s": round(time.monotonic() - self.started_mono, 3),
            "mode": self.mode,
            "verdict": verdict or self.verdict or "incomplete",
            "pid": os.getpid(),
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, sort_keys=True) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
        except OSError as exc:
            print(f"check_pr: timing log write failed ({self.path}): {exc}",
                  file=sys.stderr, flush=True)

    def _on_signal(self, signum, _frame) -> None:
        self.write("killed")
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    def install(self) -> None:
        atexit.register(self.write)
        for name in ("SIGTERM", "SIGINT", "SIGHUP"):
            signum = getattr(signal, name, None)
            if signum is None:
                continue
            try:
                signal.signal(signum, self._on_signal)
            except (ValueError, OSError):
                # Not the main thread, or the platform refuses: the
                # atexit fallback still covers ordinary exits.
                pass
