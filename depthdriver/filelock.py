"""The machine-level file lock: one writer at a time, across processes.

The one coordinator issue #1947 names for both the job registry and
the subject store: a one-byte lock on a file a process already holds
open, waited on for up to thirty seconds and then refused in plain
words. It coordinates processes, not layers, so it stands in the
foundation row beside the record grammar — any layer may import it,
and it imports no layered module.
"""
from __future__ import annotations

import os
import time


def acquire_lock(fh) -> None:
    """Block until this process holds the lock, or 30 seconds have passed.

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
                    raise TimeoutError("the file lock is still held after 30 seconds")
                time.sleep(0.02)
    import fcntl
    while True:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if time.time() > deadline:
                raise TimeoutError("the file lock is still held after 30 seconds")
            time.sleep(0.02)


def release_lock(fh) -> None:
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
