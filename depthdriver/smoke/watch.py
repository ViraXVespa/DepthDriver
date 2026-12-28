"""The smoke watch: `dd smoke --watch`, the idle-time background mode.

A plain sweep runs when someone starts it. The watch is the long-running
form Vira asked for: it stays resident on the machine that hosts ComfyUI
and works through what is owed — in the accounting vocabulary the
coverage read and the Smoke page share (issue #811): the cases awaiting
a run (never run, out of date, interrupted, and — at the very back of
the queue — cases whose last run recorded no prompt and are owed a
redo), the failed verdicts it re-runs once a session, and last the
reviews awaiting judgement — whenever nothing else is using the card,
and gets out of the way the moment anything else arrives. Its log
names the owed work by those same parts, never one bare "owed" total:
the figure and the coverage read are two answers to the same question
or they are both wrong.

The rules it lives by:

- **Idle-gated starts.** A case starts only after ComfyUI has been
  continuously quiet — empty queue, no new foreign prompts in history —
  for a whole idle window (150 s by default, `--idle-seconds`). That
  full window is the *startup* gate: a fresh process proves the machine
  quiet before its first case. After a yield the re-entry is shorter
  (issue #2020, the Author's ruling of 2026-12-14): the yield already
  freed the card the moment the other work arrived, so re-entry only
  confirms the foreign work has cleared — an empty queue and no new
  foreign prompts across a short confirmation (15 s by default,
  `--confirm-seconds`) — and the case resumes. The split is deliberate:
  her ruling named the post-yield window, not the startup gate. Between
  two of its own cases, when nothing foreign was seen, it goes straight
  on.
- **Yield, never fight.** While a case runs, the guard watches the queue
  and the history. Foreign work — any prompt id the watch did not submit —
  means yield: the case's own prompt is interrupted (the drivers' own
  `cancelled` shape does it), the card is freed so the other work starts
  clean, and the case is recorded `interrupted`: not a failure, just owed
  again. A job the watch did not submit is never interrupted, deleted or
  freed around: the guard only ever lets a cancel fire while one of the
  watch's own prompts is the running one (or nothing is running, when an
  interrupt can hit nothing at all).
- **One watch per machine.** A lock file beside the ledger names the
  holder's pid and the moment its process started; a second watch
  refuses in plain words. A lock whose pid is gone is stale and is
  taken over — and so is a lock whose pid a new process has recycled,
  because the recorded start no longer matches the process holding
  the number.
- **It says what it is doing.** The holder keeps the lock file current
  with its activity — the case it is running or reviewing, or that it
  is waiting — so a reader of the lock (the studio's Smoke page, via
  `status()` below) can name the watch's present work instead of
  guessing from the ledger's last finished entry. The record is a
  state, not a log: only transitions are written, and a case in flight
  keeps the moment it started.
- **Clean stops.** SIGINT/SIGTERM set the stop flag: the case in flight
  is interrupted the same way a yield interrupts it, the ledger keeps
  every finished entry (it is written atomically, per case), and the
  lock is released.
- **Reviews last.** The VL review follow-up (smoke/review.py) is owed
  work too, and it is the lowest-priority work there is: a review runs
  only when no generation case is owed at all, under the same gate and
  the same yield — a review the guard interrupts records nothing and
  stays owed, exactly like a case.
- **Set-asides are keyed to the code.** A review that could not run
  is set aside for the session so the watch cannot spin on it — but
  the set-aside names the checkout stamp it formed under, and a
  moved stamp returns the case to the queue on the next cycle, named
  in the log with its reason (issue #812): the blockage was the
  review path's, and the review path is what changed. A generation
  case's recorded fail is a verdict, not a blockage, and earns no
  such return — it lifts on a fingerprint change or a restart, as
  before.
- **Reviews are bounded too (issue #2018).** Every wait inside a
  review is bounded on its own — the asker's wait gives up after
  its timeout, twice an ask, twice a review — but the phase as a
  whole owned no bound: a review whose collection never lands (its
  prompt gone from the server's history, say) burned every wait to
  its full timeout in turn and could sit in `reviewing` for an
  hour with nothing outstanding anywhere, presenting as ordinary
  activity while the card idled. A review now carries a deadline
  of its own (DEFAULT_REVIEW_TIMEOUT_SECONDS, set from
  the phase's own arithmetic at the constant), enforced through
  the same `cancelled` poll every wait in the path already makes:
  at the deadline the poll turns true, the wait cancels the
  review's own prompt, and the interrupt that comes back is read
  as what it is — a stop and a yield keep their standing meanings,
  and only an interrupt neither explains, arriving past the
  bound, is the timeout. A timed-out review records the timeout
  on its case's entry (the review-error record, so the case's
  review state reads could-not-run and it stays owed) and is set
  aside for the session under the review set-aside above, keyed
  to the code it timed out under: the watch moves on, and the
  case re-earns when the review code changes or the watch
  restarts, exactly like a review that could not run.
- **Blocked cases are set aside too.** A `blocked` verdict records
  nothing, so before issue #1979 a case whose block was permanent —
  its setup missing on this machine, Tesseract not installed for
  the OCR case — was retried at the head of the queue forever and
  starved every case behind it (309 identical attempts in a day,
  the counts frozen because a blocked verdict moves nothing). The
  runner names its blocks: a setup block (its reason carries the
  runner's `setup: ` prefix) is set aside on its first verdict —
  retrying it under the same environment cannot change it — and a
  queue that stays busy sets its case aside after
  BLOCKED_SET_ASIDE_AFTER consecutive blocks. The server going away
  is neither: it is no case's fault, every case would meet it, and
  the server may come back, so it is never counted and never sets
  anything aside. A blocked set-aside is keyed to the fingerprint
  it formed under, like the fail set-aside, and is recorded in the
  lock so the studio can name it (see WatchLock).
- **Cases that cannot run, and cases that only time out, are set
  aside too.** When the runner itself raises before recording
  anything — the sweep's setup or the write side failing, not a
  per-case exception, which already verdicts — the case stays owed
  at the head with nothing recorded, so before issue #1981 it was
  retried forever the same way. Could-not-run outcomes now count
  toward the same bound, and at the bound the case is set aside,
  named in the log and recorded in the lock with the error that
  caused it; a run of them across different cases is the sweep's
  own setup failing and is named as such when it forms. A recorded
  `timeout` verdict is owed again at the head of the schedule, so
  before issue #1982 a case that deterministically timed out
  re-ran back-to-back forever; consecutive timeouts now count
  toward the same bound before the set-aside forms, so a single
  slow run keeps its retry. Both set-asides are keyed to the
  fingerprint they formed under, like the blocked set-aside, and
  lift on a fingerprint change or a restart.`
- **Documented failures are deferred, not re-earned (issue #2043).**
  The Author's rule (2026-12-14): no draining operation runs over
  material whose outcome can only confirm a documented open issue —
  the fix lands first, the drain re-earns after. The link map beside
  the ledger (smoke/docissues.py) ties a failure signature — a case
  id plus the suspicion classes standing on its entry — to the
  GitHub issue documenting it. At selection time a case whose
  standing verdict is FAIL and whose signature is linked is held
  out of the drain while the issue reads open; when a read says the
  issue is closed, the case returns on the next cycle and re-earns.
  A PASS standing always re-earns — a fingerprint move under a
  passing case is regression detection, not confirmation — and a
  case with no link is never touched: the skip is only as wide as
  the documentation. An unreadable issue state changes nothing: it
  neither defers a case that was draining nor releases one already
  deferred. Deferrals and releases are named in the log as they
  form and lift, and the held cases are counted on the studio
  surface as their own class (`documented`) — never silently
  dropped, never counted as earned.
- **The review phase is metered to the specimen list (issue #2348).**
  The corpus-feed ruling (2026-12-17): the watch's VL reviews are
  corpus specimens, not verdicts, and the tuning programme's need
  for them is finite and stated — so the review phase runs
  only for the standing entries DD #2340's specimen list names
  (smoke/specimens.py, a store beside the ledger), and every other
  review-owed case's review phase does not run. The held cases are
  the metered set: keyed to the fingerprint they were metered
  under (a re-earned run is a different run, not the specimen),
  named in the log as they are held and as they are released — a
  case the list names later joins the review queue at the next
  selection — and recorded in the lock so the studio counts them
  as their own class (`metered`), never silently dropped, never
  counted as awaiting judgement the watch intends to give. The
  machine checks are not metered: generation drains over the whole
  backlog exactly as before. A missing list is an empty list and
  meters everything — the meter fails toward not reviewing, never
  toward silently restoring the unmetered drain — and a damaged
  list holds the standing meter until it reads again, the
  documented-issue map's rule.
- **Current code, or a loud restart.** A Python process cannot pick up
  changed code, so a long-lived watch is one checkout pull away from
  deriving its cases with yesterday's schemas and registries — and
  doing it silently, looking alive (2026-12-08: a watch started the
  previous afternoon failed every action case against the new starter
  template for hours). The watch reads the checkout's HEAD when it
  starts and again at every cycle boundary; a moved HEAD means the
  files on disk are no longer the code in memory, so the watch
  restarts itself — between cases, never mid-case — by re-execing the
  same command, and says so in the log in as many words. A watch whose
  code did not come from a readable git checkout cannot check, and
  says that at startup instead of staying silent.
- **It fetches for itself (issue #2022).** The moved-HEAD check
  above can only see a checkout that has already moved, and for a
  running watch nothing moved it: the launcher moves it at start,
  and after that the loop's first link was a substrate check or a
  human noticing the lag. So at the same two points where the loop
  consults the moved-HEAD comparison — the cycle boundary, and the
  re-check after an idle-gate window — the watch first fetches its
  origin itself (the same bounded fetch the stale-start probe
  makes) and reads current main. A move it finds is taken up only
  once it has *settled*: merges land in bursts, and a restart per
  merge would spend the drain proving startup gates, so the
  fetched head must stand unchanged for a settle window (60 s by
  default, `--settle-seconds`) before the watch fast-forwards its
  own checkout — on its branch, with a clean tree, fast-forward
  only. A checkout that cannot advance (a dirty tree, a detached
  HEAD, a divergence) is left exactly as it stands, the skip is
  named in the log once per cause, and the watch runs on. A failed
  fetch announces once per episode and never blocks a case: the
  cycle proceeds on the pre-fetch stamp, and unknowable never
  triggers a restart (issue #425). The fetch and the advance happen
  only at those boundary points, never mid-case — and the standing
  comparison and re-exec close the loop, as before.
- **No stale starts.** The mid-run check cannot catch a watch that
  STARTS on a checkout already behind: its loaded stamp is the stale
  HEAD itself, so nothing ever "moves" (2026-12-09, issue #833: a
  restart restarted the process without moving its checkout, and the
  watch spent an evening re-proving cases under old fingerprints
  while other surfaces, on current code, reported different numbers
  with no visible cause). So a start is checked too, against current
  main (the CLI wires the probe; see checkout_remote_head): a
  positive reading that the checkout stands somewhere else refuses
  the start, in those words — the checkout is stale — and not one
  case runs. An unreadable side is honest ignorance, never a
  refusal. The holder also records its code's stamp in its lock, so
  the surfaces that report on the watch can name its code beside
  their own.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import cases as cases_mod
from . import coverage as coverage_mod
from . import docissues as docissues_mod
from . import ledger as ledger_mod
from . import review as review_mod
from . import runner as runner_mod
from . import schedule as schedule_mod
from . import specimens as specimens_mod
from .cli import _encode_safe_streams, select

DEFAULT_IDLE_SECONDS = 150.0
# The post-yield re-entry confirmation (issue #2020): after a yield the
# card is already free — the yield freed it the moment the foreign work
# arrived — so re-entry does not re-prove the startup gate's whole
# window. It confirms the foreign work has cleared: this many seconds
# of continuous quiet (an empty queue, no new foreign prompts in
# history) across the watch's ordinary polls. At the default 5 s poll
# that is three consecutive quiet polls — long enough for a prompt
# still landing in the queue or the history to show itself, short
# enough that the channel's unrecoverable seconds are not spent
# re-proving a quiet the yield already established.
DEFAULT_CONFIRM_SECONDS = 15.0
DEFAULT_POLL_SECONDS = 5.0
DEFAULT_RECHECK_SECONDS = 60.0
# The settle window for a fetched move (issue #2022): a fetched
# origin/main must stand unchanged this long before the watch moves
# its own checkout to it. Merges land in bursts — a landing wave is
# several merges inside a minute — and every restart costs the new
# process its whole startup gate before its first case, so a restart
# per merge would spend the drain re-proving quiet. Sixty seconds of
# an unchanged head is a burst over, at the price of a minute's lag
# on a lone merge: the debounce the Dec 12 substrate record named,
# recorded here as the watch's own.
DEFAULT_SETTLE_SECONDS = 60.0

# How long one review may run before the watch calls it timed out
# (issue #2018). The number is the review phase's own arithmetic,
# not a fresh guess: the review step asks at most twice (the ask,
# and one re-ask when the first reply cannot be read —
# review.review_entry), an ask waits at most twice (the asker's
# two attempts — drivers.review comfy_asker), and one wait is
# bounded at the asker's 480 s. A review working as designed can
# therefore spend at most 2 × 2 × 480 = 1920 s inside its waits;
# a review still in a wait past that is not slow, it is hung —
# every wait it could legitimately be in has already given up.
# The observation that filed the issue sat in `reviewing` for an
# hour with nothing outstanding on the server: twice this bound.
DEFAULT_REVIEW_TIMEOUT_SECONDS = 1920.0

# How many times in a row a case may be blocked by a queue that
# stays busy before the watch sets it aside for the session (issue
# #1979). Every blocked verdict costs a whole idle window — the
# watch re-gates before each retry — so three in a row is three
# windows of contention that never cleared: past that, the case is
# not about to run, it is standing in the queue's weather, and the
# cases behind it should not wait on it. A setup block does not use
# this bound at all — it is set aside on its first verdict, because
# the environment it names cannot change under the same session
# (see _blocked_class).
BLOCKED_SET_ASIDE_AFTER = 3

# How long an issue-state read (issue #2043) is trusted before the
# watch asks GitHub again: a state that was read — open or closed —
# for two minutes, a state that could not be read for thirty
# seconds, so an unreachable API is retried soon without being
# polled every cycle. The deferral the read drives is a drain
# decision, not a race: minutes of lag between an issue closing
# and its case returning cost one cycle at most.
ISSUE_STATE_CACHE_SECONDS = 120.0
ISSUE_STATE_MISS_CACHE_SECONDS = 30.0


# ---- knowing our own prompts from everyone else's ------------------------------------

class TrackedClient:
    """The ComfyUI client, wrapped so every prompt id it submits is
    remembered. The watch tells its own work from foreign work by those
    ids — in the queue, and in history. Everything else delegates."""

    def __init__(self, inner) -> None:
        self._inner = inner
        self.own_ids: list[str] = []

    def queue(self, graph):
        pid = self._inner.queue(graph)
        self.own_ids.append(pid)
        return pid

    def __getattr__(self, name):
        return getattr(self._inner, name)


class YieldGuard:
    """The yield decision for the case in flight, in the drivers' own
    `cancelled` shape: a no-arg callable the waits poll.

    It returns True only when the watch must stop the case *and* stopping
    is safe — one of the watch's own prompts is the running one, or
    nothing is running (an interrupt then hits nothing). While a foreign
    prompt is running and ours is not, it returns False: ComfyUI's
    /interrupt hits whatever is running, and that must never be somebody
    else's job. Our prompt is then still waiting its turn; the cancel
    fires the moment it is the running one, or the case completes and
    the yield applies to the next case instead."""

    def __init__(self, tracked: TrackedClient, *, clock=time.monotonic,
                 history_poll_s: float = 5.0, stop=None) -> None:
        self.tracked = tracked
        self.clock = clock
        self.history_poll_s = history_poll_s
        self.stop = stop or (lambda: False)
        self.yielded = False
        self.reason = ""
        self._baseline: set[str] = set()
        self._last_history_check: float | None = None

    # -- server reads (a client without them simply never yields)
    def _queue_ids(self):
        fn = getattr(self.tracked, "queue_ids", None)
        return fn() if fn is not None else None

    def _history_ids(self):
        fn = getattr(self.tracked, "history_ids", None)
        return fn() if fn is not None else None

    def _foreign_in(self, running: list[str], pending: list[str]) -> bool:
        own = set(self.tracked.own_ids)
        return any(pid not in own for pid in running + pending)

    def _foreign_in_history(self, ids: set[str]) -> bool:
        own = set(self.tracked.own_ids)
        return any(pid not in own and pid not in self._baseline for pid in ids)

    # -- the case lifecycle
    def begin_case(self) -> None:
        self.yielded = False
        self.reason = ""
        ids = self._history_ids()
        self._baseline = set(ids) if ids is not None else set()
        self._last_history_check = self.clock()

    def _poll_foreign(self) -> None:
        if self.yielded:
            return
        state = self._queue_ids()
        if state is not None and self._foreign_in(*state):
            self.yielded = True
            self.reason = "other work arrived in the ComfyUI queue"
            return
        # History is the backstop for work that came and went between
        # queue polls; it is read on a throttle, not on every poll.
        now = self.clock()
        if self._last_history_check is None or now - self._last_history_check >= self.history_poll_s:
            self._last_history_check = now
            ids = self._history_ids()
            if ids is not None and self._foreign_in_history(ids):
                self.yielded = True
                self.reason = "other work ran on ComfyUI while the case was running"

    def cancelled(self) -> bool:
        if self.stop():
            if not self.yielded:
                self.yielded = True
                self.reason = "the watch was stopped"
        else:
            self._poll_foreign()
        if not self.yielded:
            return False
        state = self._queue_ids()
        if state is None:
            return False  # cannot verify whose prompt is running: do not risk it
        running, _pending = state
        own = set(self.tracked.own_ids)
        if any(pid in own for pid in running):
            return True
        return not running


# ---- the single-instance lock ----------------------------------------------------------

def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _process_start(pid: int) -> int | None:
    """A token for the moment the process named by `pid` started, or
    None when it cannot be read (issue #1875). Two processes that hold
    the same pid at different times — the recycled-pid case, a reboot
    handing a dead watch's number to an unrelated program — never
    share this token, so a lock recorded by one holder cannot be
    mistaken for another process that later inherits the pid. The
    token's units are the platform's own (Windows: the creation
    FILETIME; macOS: microseconds since the epoch, from libproc;
    Linux: clock ticks since boot, from /proc); it is only
    ever compared for equality against a token read the same way."""
    if pid <= 0:
        return None
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            created = wintypes.FILETIME()
            exited = wintypes.FILETIME()
            kernel = wintypes.FILETIME()
            user = wintypes.FILETIME()
            if not ctypes.windll.kernel32.GetProcessTimes(
                    handle, ctypes.byref(created), ctypes.byref(exited),
                    ctypes.byref(kernel), ctypes.byref(user)):
                return None
            return (created.dwHighDateTime << 32) | created.dwLowDateTime
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    if sys.platform == "darwin":
        import ctypes
        import struct

        info = ctypes.create_string_buffer(136)  # struct proc_bsdinfo
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        if lib.proc_pidinfo(pid, 3, ctypes.c_uint64(1), info, 136) != 136:
            return None
        sec, usec = struct.unpack_from("=QQ", info, 120)
        return sec * 1_000_000 + usec
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return None
    # The command name in parentheses may itself contain spaces and
    # parentheses; the fields after the LAST close-paren are plain,
    # and starttime is the 20th of them (field 22 overall).
    rest = stat.rpartition(")")[2].split()
    try:
        return int(rest[19])
    except (IndexError, ValueError):
        return None


def _holder_live(doc: dict) -> bool:
    """Whether a lock document names a watch that is still running
    (issue #1875): its pid is alive AND, when the lock recorded the
    holder's process start token, the process now holding that pid
    started when the lock says it did. A recycled pid fails the
    second test, so the stale lock it rides on reads stale. A lock
    from before start-token recording carries no token and is judged
    on the pid alone, as locks always were: a live watch on old code
    is a live watch, never a second watch's excuse to start. A token
    that cannot be read back (a platform without one) likewise falls
    back to the pid test rather than refusing a live holder."""
    pid = doc.get("pid")
    if not isinstance(pid, int) or not _pid_alive(pid):
        return False
    recorded = doc.get("proc_start")
    if not isinstance(recorded, int):
        return True
    current = _process_start(pid)
    return current is None or current == recorded


def lock_path(ledger_file: Path | None = None) -> Path:
    base = ledger_file or ledger_mod.ledger_path()
    return base.parent / "smoke-watch.lock"


class WatchLock:
    """One watch per machine: a small JSON file beside the ledger naming
    the holder's pid and the moment its process started. A live holder
    refuses a second watch in plain words; a dead holder's lock is stale
    and taken over — and a lock whose pid a new process has recycled is
    stale the same way, because the start token no longer matches the
    process holding the number (issue #1875).

    Neither outcome is silent (issue #2251). The takeover is said on
    the log with the gone watch named, and a live holder is not
    refused on sight: the starter waits it out over the startup
    window (wait_seconds — the watch's own idle window, wired from
    the same flag), polling at the watch's poll step and saying the
    wait and the holder on the log as it goes, in the idle gate's
    announcement shape. The holder may be a watch in its last breath
    — a restart hands over through this lock — and a successor that
    refuses on sight kills a start that should simply have outwaited
    it; the 2026-12-16 reload's successors instead stood alive and
    wrote nothing for ten minutes, which from every surface looked
    exactly like a watch that was running. A holder still alive when
    the window closes is refused in the standing plain words."""

    def __init__(self, path: Path, *, wait_seconds: float = DEFAULT_IDLE_SECONDS,
                 poll_seconds: float = DEFAULT_POLL_SECONDS,
                 clock=time.monotonic, sleep=time.sleep, log=print) -> None:
        self.path = path
        self.wait_seconds = float(wait_seconds)
        self.poll_seconds = float(poll_seconds)
        self.clock = clock
        self.sleep = sleep
        self.log = log
        self.acquired = False
        # The code stamp note_code was told, remembered before any
        # write is attempted: _store folds it into every record this
        # holder writes, so the stamp rides the next record that
        # lands even when the code record's own write was the one
        # denied (issue #2218).
        self._code_stamp: str | None = None
        # The checkout that code lives in, remembered the same way
        # (issue #2322): the stamp names the watch's code, and the
        # checkout names where that code stands, so a reader on
        # another checkout — the studio, serving an older tree —
        # can derive the cases with the code that recorded the
        # ledger instead of its own.
        self._code_checkout: str | None = None

    def _holder(self) -> dict:
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return doc if isinstance(doc, dict) else {}

    def _holder_snapshot(self) -> tuple[str | None, dict]:
        """The lock's raw text beside its parsed document, read in one
        pass: acquire compares the text it decided on against the text
        it later moves aside, so a lock swapped in between is never
        mistaken for the one that was read."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except OSError:
            return None, {}
        try:
            doc = json.loads(text)
        except ValueError:
            return text, {}
        return text, doc if isinstance(doc, dict) else {}

    def _refusal(self, holder: dict) -> str:
        """The standing plain words for a live holder: the second watch
        does not start, and the holder is named."""
        return (f"another smoke watch is already running (pid {holder.get('pid')}, "
                f"started {holder.get('started', 'at an unknown time')}); "
                f"not starting a second one. Its lock is {self.path}")

    def acquire(self) -> str | None:
        """None when the lock is ours; otherwise plain words naming the holder.

        A stale lock is taken over at once (the takeover says itself
        on the log — see _take_over_stale). A live holder is waited
        out over the startup window before it is refused: the wait
        polls at the watch's poll step, names the holder on the log
        when it begins and counts the remainder down in 30 s steps
        the way the idle gate announces its own waits, and a holder
        that dies inside the wait leaves a stale lock the next poll
        takes over like any other. A takeover the machine denies for
        a moment (a reader holding the file — the denial issue #2218
        measured on this path) is a wait of the same species, under
        the same window, said once on the log. With wait_seconds at
        zero the window is already closed: the refusal is instant,
        as it was before the wait existed."""
        # The folder beside the ledger may not exist yet on a fresh machine
        # (nothing has run there); the ledger's own writes create it, and the
        # lock — often the first thing a watch does — must too.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = self.clock() + self.wait_seconds
        wait_named_for: tuple | None = None  # the holder the wait on the log names
        last_step: int | None = None        # the 30 s step last announced
        denial_named = False
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                text, holder = self._holder_snapshot()
                if _holder_live(holder):
                    remaining = deadline - self.clock()
                    if remaining <= 0:
                        return self._refusal(holder)
                    who = (holder.get("pid"), holder.get("started"))
                    if wait_named_for != who:
                        self.log(f"smoke watch: waiting — another smoke watch "
                                 f"holds the lock (pid {who[0]}, started "
                                 f"{who[1] or 'at an unknown time'}); waiting up "
                                 f"to {int(self.wait_seconds)} s for it to finish")
                        wait_named_for = who
                        last_step = None
                    step = int(remaining // 30)
                    if last_step is None:
                        last_step = step
                    elif step < last_step:
                        self.log(f"smoke watch: still waiting — the lock is "
                                 f"held (pid {who[0]}); "
                                 f"{int(remaining + 0.999)} s of the wait left")
                        last_step = step
                    self.sleep(min(self.poll_seconds, remaining))
                    continue
                if self._take_over_stale(text, holder):  # stale: the holder is gone
                    continue
                # The way did not clear: the takeover was denied, or the
                # lock it moved was a fresh holder's and stands restored.
                # Either way the next read decides — after a poll's wait,
                # inside the same window, and said once on the log.
                remaining = deadline - self.clock()
                if remaining <= 0:
                    return "the smoke watch lock kept changing hands; not starting"
                if not denial_named:
                    self.log("smoke watch: waiting — the lock changed while "
                             "it was being taken over; reading it again")
                    denial_named = True
                self.sleep(min(self.poll_seconds, remaining))
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"pid": os.getpid(),
                           "proc_start": _process_start(os.getpid()),
                           "started": datetime.now().astimezone().isoformat(timespec="seconds")}, fh)
            self.acquired = True
            return None

    def _take_over_stale(self, read_text: str | None,
                         holder: dict | None = None) -> bool:
        """Clear a stale lock so this starter can create its own, and
        say whether the way stands clear (issue #1875). The rename is
        the atomic step the old unlink-and-retry lacked: exactly one
        starter can move the lock aside. The moved file is then
        compared against the very text the stale decision was read
        from — if a fresh holder's lock was moved instead (the old
        holder released and a new watch started in the gap), the
        fresh lock is restored untouched and this starter goes back
        to reading, so two starters can never each clear the other's
        fresh lock and both run. A takeover that lands is said on the
        log with the gone watch named (issue #2251): the break is
        the moment a succession un-wedges, and a silent one left the
        2026-12-16 reload's operators reading a standing lock with
        no account of how it cleared."""
        tomb = self.path.with_name(f"{self.path.name}.stale-{os.getpid()}")
        try:
            os.replace(self.path, tomb)
        except FileNotFoundError:
            return True  # the holder released between the read and now
        except OSError:
            return False
        try:
            moved_text: str | None = tomb.read_text(encoding="utf-8")
        except OSError:
            moved_text = None
        if moved_text == read_text:
            gone = holder if holder is not None else {}
            if not gone and read_text:
                try:
                    parsed = json.loads(read_text)
                except ValueError:
                    parsed = None
                gone = parsed if isinstance(parsed, dict) else {}
            pid = gone.get("pid")
            self.log(f"smoke watch: the lock's watch is gone (pid "
                     f"{pid if isinstance(pid, int) else 'unknown'}, started "
                     f"{gone.get('started') or 'at an unknown time'}); "
                     f"taking over its lock")
            try:
                tomb.unlink()
            except FileNotFoundError:
                pass
            return True
        # Not the lock that was read: a fresh holder's. Put it back
        # untouched — os.link is atomic and never clobbers, so a lock
        # that arrived in the meantime stands and the moved copy is
        # dropped; where linking is unavailable, move it back only
        # while the path stands empty.
        try:
            os.link(tomb, self.path)
        except FileExistsError:
            pass  # a newer lock already stands; the moved copy is spent
        except OSError:
            if not self.path.exists():
                try:
                    os.replace(tomb, self.path)
                    return False
                except OSError:
                    pass
        try:
            tomb.unlink()
        except FileNotFoundError:
            pass
        return False

    def release(self) -> None:
        if self.acquired:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            self.acquired = False

    def _store(self, doc: dict) -> None:
        """Write the lock document atomically (a sibling temp file,
        replaced over the lock) so a reader never sees a torn record.
        A code stamp this holder has been told (see note_code) is
        folded into the document first: the stamp rides every record
        the holder writes, so it lands with the next write that
        succeeds even when the code record's own write was denied
        (issue #2218). The checkout the code lives in folds the
        same way, beside it (issue #2322)."""
        if self._code_stamp is not None and doc.get("code") != self._code_stamp:
            doc["code"] = self._code_stamp
        if self._code_checkout is not None \
                and doc.get("checkout") != self._code_checkout:
            doc["checkout"] = self._code_checkout
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def note_activity(self, activity: dict) -> None:
        """Record what the holder is doing now, in the lock itself: the
        case being run or reviewed ({"kind", "case", "label", "since"}),
        or {"kind": "waiting", "since"} between cases — a waiting
        record may also carry its "reason", the gate's blocker in
        plain words (issue #1039). The pid and the
        start time are preserved; the write is atomic (a sibling temp
        file, replaced over the lock) so a reader never sees a torn
        record. Only the holder writes — a lock this process does not
        hold is left alone."""
        if not self.acquired:
            return
        doc = self._holder()
        doc.update({"pid": os.getpid(), "activity": activity})
        self._store(doc)

    def note_code(self, stamp: str) -> None:
        """Record the checkout stamp of the code the holder is running,
        in the lock itself, under the same holder-only, atomic-write
        rules as note_activity. The lock's readers (the studio's Smoke
        page, via status()) can then name the watch's code beside the
        figures they computed with their own code — two surfaces on
        different code stop presenting as one contradiction with no
        visible cause (issue #833). The stamp is remembered before
        the write is attempted (issue #2218): if this write is the
        one denied, the stamp still rides the next record the holder
        writes, folded in by _store — the record and the code are
        no longer separate acts with separate fates."""
        if not self.acquired:
            return
        self._code_stamp = stamp
        # The checkout this code lives in rides beside the stamp
        # (issue #2322): this module's own tree, resolved by the
        # same probe that reads the stamp — the lock's holder is
        # the watch, so the tree this code stands in is the watch's
        # checkout. A reader serving another checkout (the studio
        # on its standing tree) derives the ledger's cases from
        # this tree, so its staleness judgements are the recording
        # code's, not the serving code's. Installed code resolves
        # no checkout and records none — the absence is the truth.
        root = _own_checkout(None)
        if root is not None:
            self._code_checkout = str(root)
        doc = self._holder()
        doc.update({"pid": os.getpid(), "code": stamp})
        if self._code_checkout is not None:
            doc["checkout"] = self._code_checkout
        self._store(doc)

    def note_set_asides(self, case_ids) -> None:
        """Record the holder's generation set-asides — the cases that
        recorded a fresh fail this session and stand set aside until
        their state changes or the watch restarts (see Watcher) — in
        the lock itself, under the same holder-only, atomic-write
        rules as note_activity. The watch's own owed_cases excludes a
        set-aside case while its state is still "fail"; the lock's
        readers (the studio's Smoke page, via status()) apply the
        same exclusion to their owed_next, so the page's list is the
        watch's list (issue #1727) instead of a list the watch itself
        would not run."""
        if not self.acquired:
            return
        doc = self._holder()
        doc.update({"pid": os.getpid(), "set_asides": sorted(case_ids)})
        self._store(doc)

    def note_blocked_set_asides(self, records) -> None:
        """Record the holder's blocked set-asides — the cases whose
        runs were blocked and stand set aside until their fingerprint
        changes or the watch restarts (see Watcher) — in the lock
        itself, under the same holder-only, atomic-write rules as
        note_set_asides. Each record is {"case": the id, "setup":
        whether the block was a setup block}: the studio's Smoke
        page counts the setup ones in its headline counts (issue
        #1979), so the next stall of that species announces itself
        instead of presenting as frozen counts, and applies the
        whole set to its owed_next the way it applies the fail
        set-asides (issue #1727), so the page's list stays the
        watch's list."""
        if not self.acquired:
            return
        doc = self._holder()
        doc.update({"pid": os.getpid(), "blocked_set_asides": list(records)})
        self._store(doc)

    def note_unrunnable_set_asides(self, records) -> None:
        """Record the holder's unrunnable set-asides — the cases the
        runner itself raised on before recording anything, set aside
        at the bound (see Watcher) — in the lock itself, under the
        same holder-only, atomic-write rules as
        note_blocked_set_asides. Each record is {"case": the id,
        "error": the error the runner raised}: the studio applies
        the set to its owed_next the way it applies the other
        set-asides (issue #1727), so the page's list stays the
        watch's list, and the error names what is broken — a sweep
        setup that fails for every case reads differently from one
        case's own defect (issue #1981)."""
        if not self.acquired:
            return
        doc = self._holder()
        doc.update({"pid": os.getpid(),
                    "unrunnable_set_asides": list(records)})
        self._store(doc)

    def note_timeout_set_asides(self, case_ids) -> None:
        """Record the holder's timeout set-asides — the cases that
        timed out consecutively to the bound and stand set aside
        until their fingerprint changes or the watch restarts (see
        Watcher) — in the lock itself, under the same holder-only,
        atomic-write rules as note_set_asides. The studio applies
        the exclusion to its owed_next the way it applies the fail
        set-asides (issue #1727), so the page's list stays the
        watch's list (issue #1982)."""
        if not self.acquired:
            return
        doc = self._holder()
        doc.update({"pid": os.getpid(),
                    "timeout_set_asides": sorted(case_ids)})
        self._store(doc)

    def note_metered(self, records) -> None:
        """Record the holder's VL-meter set — the review-owed cases
        whose review phase the specimen list's meter holds (see
        Watcher) — in the lock itself, under the same holder-only,
        atomic-write rules as the set-aside notes. Each record is
        {"case": the id, "fingerprint": the standing entry's
        fingerprint the case was metered under}: the studio's Smoke
        page counts the held reviews as their own class (issue
        #2348), so a backlog whose reviews are all metered reads as
        metered, not as a watch that has stopped reviewing."""
        if not self.acquired:
            return
        doc = self._holder()
        doc.update({"pid": os.getpid(), "metered": list(records)})
        self._store(doc)


def status(ledger_file: Path | None = None) -> dict | None:
    """The live watch's own record, for surfaces that report on it (the
    studio's Smoke page): the lock document of a watch that is still
    running — {pid, proc_start?, started, activity?, code?,
    set_asides?, blocked_set_asides?, unrunnable_set_asides?,
    timeout_set_asides?, metered?} — or None when no watch is
    running: no lock, an unreadable lock, or a stale lock whose holder
    is gone — including a lock whose pid an unrelated process has
    recycled, which the recorded process start token exposes (issue
    #1875; see _holder_live). A watch from before activity recording
    holds a lock with no "activity"; that absence is itself the truth
    (a watch is alive, its present work unrecorded), and the caller
    words it as such.
    "code" is the checkout stamp of the code the holder is running
    (see WatchLock.note_code); a watch from before code recording
    holds a lock without one, and that absence is the truth the same
    way. "checkout" is the tree that code lives in, recorded beside
    the stamp (issue #2322); a watch from before checkout recording
    — or running installed code, which resolves no checkout —
    holds a lock without one, under the same rule. "metered" is
    the holder's VL-meter set — the review-owed cases whose review
    phase the specimen list's meter holds (see
    WatchLock.note_metered) — under the same rule. "set_asides" is
    the holder's generation set-asides (see
    WatchLock.note_set_asides); a watch from before set-aside
    recording holds a lock without one, and that absence is the truth
    the same way. "blocked_set_asides" is the holder's blocked
    set-asides (see WatchLock.note_blocked_set_asides), under the
    same rule. "unrunnable_set_asides" is the holder's set-asides
    for cases the runner itself raised on (see
    WatchLock.note_unrunnable_set_asides), and "timeout_set_asides"
    its set-asides for consecutively timing-out cases (see
    WatchLock.note_timeout_set_asides), under the same rule."""
    path = lock_path(ledger_file)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    if not _holder_live(doc):
        return None
    return doc


# ---- knowing whether our own code is still the checkout's code -------------------------

def _own_checkout(root: Path | None) -> Path | None:
    """Resolve the checkout the probes below may speak for (issue
    #1868), or None when there is none. An explicit `root` — the
    tests' seam, and any caller naming its own checkout — is trusted
    as given. Without one, the checkout is the tree this file lives
    in, and it is spoken for only when it is provably DepthDriver's
    own checkout: a `.git` at its root (the guard smoke/why.py
    already applies to REPO_DIR) and a pyproject.toml naming the
    depthdriver project. Installed code fails the first test in the
    general case — site-packages holds neither — and the enclosing-
    repo case fails the second: an installed DepthDriver inside an
    unrelated project's repository must not have that project's HEAD
    read back as this code's own stamp. None is honest ignorance,
    the answer the probes' docstrings always promised for installed
    code."""
    if root is not None:
        return root
    here = Path(__file__).resolve().parents[2]
    if not (here / ".git").exists():
        return None
    import tomllib

    try:
        doc = tomllib.loads((here / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    project = doc.get("project") if isinstance(doc, dict) else None
    if not isinstance(project, dict) or project.get("name") != "depthdriver":
        return None
    return here


def checkout_head(root: Path | None = None) -> str | None:
    """The HEAD commit of the git checkout the running code came from,
    or None when that cannot be read — the code was installed rather
    than checked out, git is missing, the read failed. `root` names the
    checkout explicitly (the tests); production leaves it None and the
    checkout is the one this very file lives in. None is honest
    ignorance, never a match: a watch that cannot read its HEAD cannot
    notice staleness, and its startup line says so."""
    here = _own_checkout(root)
    if here is None:
        return None
    try:
        done = subprocess.run(["git", "-C", str(here), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    head = done.stdout.strip()
    return head or None


def checkout_remote_head(root: Path | None = None) -> str | None:
    """The HEAD of origin/main for the checkout the running code came
    from — what "current main" means to a starting watch — or None
    when that cannot be read. A best-effort `git fetch` runs first so
    the ref is as fresh as the network allows; a failed fetch is not
    fatal (the last-fetched ref still reads, and the launcher that
    moves the checkout fetches as part of the move). A checkout whose
    refs cannot be read at all answers None: honest ignorance, never
    a mismatch — the startup check (Watcher._stale_start) refuses
    only on a positive reading that the checkout stands somewhere
    else."""
    here = _own_checkout(root)
    if here is None:
        return None
    try:
        subprocess.run(["git", "-C", str(here), "fetch", "origin", "--quiet"],
                       capture_output=True, text=True, timeout=30)
        done = subprocess.run(["git", "-C", str(here), "rev-parse", "origin/main"],
                              capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    head = done.stdout.strip()
    return head or None


def _git_out(root: Path, *args: str) -> str | None:
    """One read-only git command against a checkout: its trimmed output,
    or None when the command fails for any reason — git missing, not a
    checkout, the ref absent. The currency probes below are built of
    these; a failed read is honest ignorance, never a zero."""
    try:
        done = subprocess.run(["git", "-C", str(root), *args],
                              capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip()


def checkout_state(root: Path | None = None, at: str | None = None) -> dict | None:
    """The state of the checkout the running code came from (issue
    #1116): its HEAD, the branch it stands on (or that it stands on no
    branch — a detached HEAD), whether it carries uncommitted changes
    and how many, and its distance from origin/main — how many commits
    it stands behind and ahead of that ref. The whole account is read
    from the checkout's own local git state; this probe never fetches,
    so the origin comparison is against the origin/main ref recorded
    in the checkout, as fresh as the last fetch made it. A checkout
    with no origin/main recorded answers origin fields of None: the
    distance is unknown, never zero. None overall when HEAD itself
    cannot be read — the checkout_head rule: installed code, git
    missing, the read failed; honest ignorance, never a clean bill.

    `at` names the commit the distance is measured from instead of
    the checkout's HEAD (issue #1719): a resident process passes the
    stamp of the code it loaded, so a checkout fast-forwarded under
    it — HEAD now standing at origin/main — does not make the code
    it still serves read as current. A distance that cannot be read
    from `at` (the commit is not in this checkout, the read failed)
    answers counts of None: unknown, never zero.

    Detached is a positive reading or an honest unknown, never a
    guess: a branch read by either probe settles it false, git's own
    sign of a detached HEAD (rev-parse --abbrev-ref answering the
    literal "HEAD") settles it true, and when neither probe can tell,
    detached answers None."""
    here = _own_checkout(root)
    if here is None:
        return None
    head = checkout_head(here)
    if head is None:
        return None
    branch = _git_out(here, "symbolic-ref", "--quiet", "--short", "HEAD")
    detached: bool | None = None
    if branch is not None:
        detached = False
    else:
        abbrev = _git_out(here, "rev-parse", "--abbrev-ref", "HEAD")
        if abbrev == "HEAD":
            detached = True
        elif abbrev:
            branch, detached = abbrev, False
    status = _git_out(here, "status", "--porcelain")
    changed = len([line for line in status.splitlines() if line.strip()]) \
        if status is not None else None
    origin = _git_out(here, "rev-parse", "--verify", "--quiet",
                      "origin/main^{commit}")
    behind = ahead = None
    if origin is not None:
        base = at or "HEAD"
        behind_raw = _git_out(here, "rev-list", "--count",
                              f"{base}..origin/main")
        ahead_raw = _git_out(here, "rev-list", "--count",
                             f"origin/main..{base}")
        behind = int(behind_raw) if behind_raw is not None else None
        ahead = int(ahead_raw) if ahead_raw is not None else None
    return {"head": head, "branch": branch, "detached": detached,
            "dirty": bool(changed) if changed is not None else None,
            "changed": changed, "origin_main": origin,
            "behind": behind, "ahead": ahead}


def checkout_advance(root: Path | None = None) -> dict | None:
    """Move the running code's own checkout to origin/main — the
    fast-forward the watch performs for itself at a cycle boundary
    (issue #2022) — or say, in the result, why it did not move.

    The advance is guarded the way every house advance is: the
    checkout must stand on main (the branch the currency probes
    name — origin/main is what "current" means here), its
    working tree must be clean, and its relation to origin/main must
    be a pure fast-forward (behind, never ahead). Anything else is a
    skip with its reason in plain words: a dirty tree is a person's
    work in progress, a checkout standing elsewhere is a person's
    arrangement, a divergence is a person's decision — none of them
    is this function's to override. It never pushes, never merges a
    conflict, never stashes. The fetch that freshens origin/main is
    the caller's (checkout_remote_head, in the watch); this function
    reads the ref that fetch left, and verifies the landing: a
    checkout that does not stand at origin/main afterwards did not
    advance, whatever git said.

    Returns None when the checkout itself cannot be read at all
    (installed code, git missing — honest ignorance, the
    checkout_head rule). Otherwise a dict: {"result": "advanced",
    "from", "to"} when the checkout moved; {"result": "current",
    "head"} when it already stands at origin/main; {"result":
    "skipped", "reason", "head", "origin_main"} when a guard
    refused, with the reason fit for the watch's log."""
    here = _own_checkout(root)
    if here is None:
        return None
    state = checkout_state(here)
    if state is None:
        return None
    head, origin = state["head"], state["origin_main"]

    def skipped(reason: str) -> dict:
        return {"result": "skipped", "reason": reason,
                "head": head, "origin_main": origin}

    if origin is None:
        return skipped("origin/main cannot be read in this checkout, "
                       "so there is nothing to advance to")
    if head == origin:
        return {"result": "current", "head": head}
    if state["detached"] or state["branch"] is None:
        return skipped("the checkout does not stand on a branch "
                       "(a detached HEAD), so there is no branch "
                       "to advance")
    if state["branch"] != "main":
        return skipped(f"the checkout stands on branch "
                       f"{state['branch']}, not main, so advancing "
                       "it is not this watch's to do")
    if state["dirty"] is None:
        return skipped("the working tree's state cannot be read, "
                       "so the advance cannot prove it would move "
                       "nothing of a person's")
    if state["dirty"]:
        return skipped("the working tree has uncommitted changes, "
                       "which are a person's work in progress")
    if state["ahead"] is None or state["behind"] is None:
        return skipped("the checkout's distance from origin/main "
                       "cannot be read, so a fast-forward cannot "
                       "be proved")
    if state["ahead"] > 0:
        return skipped("the checkout has commits origin/main does "
                       "not — it has diverged, and a fast-forward "
                       "cannot move it")
    try:
        done = subprocess.run(
            ["git", "-C", str(here), "merge", "--ff-only", "origin/main"],
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return skipped("the fast-forward itself could not run")
    if done.returncode != 0:
        return skipped("git refused the fast-forward")
    landed = checkout_head(here)
    if landed != origin:
        return skipped("the checkout did not land on origin/main "
                       "after the fast-forward")
    return {"result": "advanced", "from": head, "to": landed}


def reexec() -> None:
    """Replace this process with a fresh run of the same command — the
    only way a Python process picks up changed code. The replacement
    inherits the console (and with it the launcher's log redirection),
    the working directory and the arguments, so a scheduled-task
    launcher sees one continuous watch. On Windows the exec starts the
    new process and ends this one rather than truly replacing it; the
    effect the watch needs — old code gone, new code running, the lock
    re-acquired by the newcomer — is the same."""
    os.execv(sys.executable, [sys.executable, *sys.argv])


# ---- the watch itself --------------------------------------------------------------------

def _blocked_class(reason: str) -> str:
    """The runner's own classes for a blocked verdict, told apart by
    the reason the runner itself recorded (runner.run_cases, issue
    #1753): "setup", "busy" or "server".

    A setup block names itself with the runner's `setup: ` prefix —
    the environment cannot run the case: a node pack or a model the
    server does not have, a local extra that is not installed (the
    OCR case's Tesseract). Nothing about the machine changes while
    the watch sits in one session, so retrying it cannot change the
    answer. The server going away names itself in both its forms
    ("setup: ComfyUI went away — it is not answering" and the sweep's
    cascade line for the cases behind one that met it), and it is
    kept apart from the setup class the prefix alone would put it
    in: it is no case's fault, every case would meet it, and the
    server may come back. Anything else is the queue staying busy —
    the transient contention the blocked verdict was designed for."""
    if "went away" in reason:
        return "server"
    if reason.startswith("setup:"):
        return "setup"
    return "busy"


class Watcher:
    """The resident loop. Clock and sleep are injected so the tests can run
    the whole lifecycle — gates, yields, resumes — on a fake clock with no
    real waiting."""

    def __init__(self, client, *, idle_seconds: float = DEFAULT_IDLE_SECONDS,
                 confirm_seconds: float = DEFAULT_CONFIRM_SECONDS,
                 poll_seconds: float = DEFAULT_POLL_SECONDS,
                 recheck_seconds: float = DEFAULT_RECHECK_SECONDS,
                 settle_seconds: float = DEFAULT_SETTLE_SECONDS,
                 review_timeout_seconds: float = DEFAULT_REVIEW_TIMEOUT_SECONDS,
                 clock=time.monotonic, sleep=time.sleep, progress=print,
                 ledger_file: Path | None = None, scratch_base: Path | None = None,
                 review_ask=None, stamp=None, activity=None, advance=None,
                 remote_stamp, code_note=None, set_asides_note=None,
                 blocked_set_asides_note=None,
                 unrunnable_set_asides_note=None,
                 timeout_set_asides_note=None,
                 metered_note=None,
                 issue_state=None) -> None:
        self.tracked = TrackedClient(client)
        self.idle_seconds = float(idle_seconds)
        self.confirm_seconds = float(confirm_seconds)
        self.poll_seconds = float(poll_seconds)
        self.recheck_seconds = float(recheck_seconds)
        self.settle_seconds = float(settle_seconds)
        self.review_timeout_seconds = float(review_timeout_seconds)
        self.clock = clock
        self.sleep = sleep
        self.progress = progress
        self.ledger_file = ledger_file
        self.scratch_base = scratch_base
        self.stop_event = threading.Event()
        self.guard = YieldGuard(self.tracked, clock=clock, stop=self.stop_event.is_set)
        # Cases that recorded a fresh fail during THIS watch session. A
        # recorded fail is owed by design (a one-shot `dd smoke` re-runs
        # failures), but a resident watch must not spin on one: a case
        # that fails in half a second would otherwise be retried forever
        # at full speed, starving everything behind it. The set-aside
        # lifts by itself when the case's fingerprint changes (its state
        # stops being "fail") and when the watch restarts.
        self.session_failed: set[str] = set()
        # The same set-aside for the VL review step, and for the same
        # reason: a review that cannot run (the review workflow missing,
        # a kept picture deleted by hand) records nothing, so without a
        # set-aside the watch would retry it at full speed forever. It
        # lifts on restart — and, since issue #812, on a code change:
        # each set-aside records the checkout stamp it formed under
        # (_review_set_aside_stamps), and a cycle that observes a
        # different stamp returns those cases to the queue, named in
        # the log. The blockage was the review path's; when the code
        # under the watch changes, the blockage may be gone, and the
        # case should not need a human to notice. `review_ask` is the
        # tests' seam for the review step's asker; production leaves
        # it None and the step builds the review driver's own asker.
        self.session_review_failed: set[str] = set()
        self._review_set_aside_stamps: dict[str, str | None] = {}
        # Cases a review-contract move returned to the queue, already
        # named in the log this session (see _announce_contract_returns):
        # the naming happens once per case, not once per cycle.
        self._announced_returns: set[str] = set()
        # Cases set aside this session because their runs were blocked
        # (issue #1979): a blocked verdict records nothing, so without
        # a set-aside a case whose block is permanent — its setup
        # missing on this machine — is retried at the head of the
        # queue forever and starves everything behind it. The map is
        # case id -> the fingerprint the case blocked under: like the
        # fail set-aside, it lifts when the case's fingerprint changes
        # (a changed case is a new question) and when the watch
        # restarts. _blocked_setup is the subset whose block was a
        # setup block (see _blocked_class) — the class the studio
        # counts, because a stall of that species must announce
        # itself. _blocked_attempts counts a case's consecutive
        # busy-queue blocks toward BLOCKED_SET_ASIDE_AFTER; any other
        # verdict clears the count.
        self.session_blocked: dict[str, str] = {}
        self._blocked_setup: set[str] = set()
        self._blocked_attempts: dict[str, int] = {}
        # Cases set aside this session because the runner itself
        # raised before recording anything (issue #1981): a raise
        # from run_cases is not a verdict — the case recorded
        # nothing and stayed owed at the head of the queue, so
        # without a set-aside one case whose run raises (a scratch
        # build that will not build, a store that will not open) is
        # retried forever and starves everything behind it. The map
        # is case id -> the fingerprint it failed under, keyed like
        # the blocked set-aside beside it; _unrunnable_attempts
        # counts a case's consecutive could-not-run outcomes toward
        # BLOCKED_SET_ASIDE_AFTER, any completed run clears the
        # count, and _unrunnable_errors keeps the latest error per
        # case for the set-aside's log line and the lock's record.
        # _cnr_streak is the run of consecutive could-not-run
        # outcomes across the whole sweep: when it spans different
        # cases it is the sweep's own setup failing rather than any
        # case, and it is named as such once, when it forms.
        self.session_unrunnable: dict[str, str] = {}
        self._unrunnable_attempts: dict[str, int] = {}
        self._unrunnable_errors: dict[str, str] = {}
        self._cnr_streak: list[str] = []
        self._cnr_streak_named = False
        # Cases set aside this session because they timed out
        # consecutively to the bound (issue #1982): a recorded
        # timeout is a verdict and the case stays owed at the head
        # of the schedule, so a case that deterministically times
        # out would re-run back-to-back forever. The bound leaves a
        # single slow run its retry — only the consecutive run
        # forms the set-aside. The map is keyed like the other
        # set-asides, and _timeout_attempts counts a case's
        # consecutive timeouts; any other verdict clears the count.
        self.session_timed_out: dict[str, str] = {}
        self._timeout_attempts: dict[str, int] = {}
        # Cases held out of the drain by the documented-issue skip
        # (issue #2043): case id -> the issue documenting its
        # failure. Unlike the session set-asides above this is not a
        # session judgement — it is recomputed from the link map and
        # the issues' live states at every selection, and the map is
        # kept only so transitions can be named in the log as they
        # form and lift, and so an unreadable state read releases
        # nothing: a case enters on a read that says its issue is
        # open and leaves on a read that says closed (or when its
        # link or its FAIL standing goes away — a desk's act, named
        # the same way). _issue_state_cache holds each issue's last
        # read with the moment it was taken, on the injected clock.
        self._documented: dict[str, int] = {}
        self._documented_map_damage: str | None = None
        self._issue_state_cache: dict[int, tuple[float, str | None]] = {}
        # The issue-state seam: a callable issue number -> "open" |
        # "closed" | None (unknown). Production leaves it None and
        # the watch reads GitHub through docissues; the tests pass
        # their own reader.
        self._issue_state = issue_state if issue_state is not None \
            else docissues_mod.issue_state
        self.review_ask = review_ask
        # The activity seam: a callable the watch tells what it is doing
        # (see _set_activity). Production passes the lock's
        # note_activity, so the record rides in the lock file the studio
        # reads; the tests pass a recorder; None silences it.
        self.activity = activity
        self._activity_now: dict | None = None
        # The code-currency probe (see checkout_head): the checkout HEAD
        # the running code belongs to. `stamp` is the tests' seam;
        # production leaves it None and the watch reads git itself.
        # loaded_stamp is captured when run() starts — the code this
        # process imported is the code the checkout held then — and a
        # later read that differs means the process is stale.
        self._stamp = stamp if stamp is not None else checkout_head
        self.loaded_stamp: str | None = None
        self._reload_to: str | None = None
        # The self-fetch seams (issue #2022): the boundary probe reads
        # current main through the stale-start seam above
        # (_remote_stamp — checkout_remote_head in production, which
        # fetches first), and moves the checkout through `advance`
        # (checkout_advance in production). A launcher wires both;
        # None leaves the self-fetch off — the watch then notices a
        # moved checkout only when something else moves it, exactly
        # as before this issue — and the fetch's own state lives
        # here: the fetched head awaiting its settle, when it was
        # first seen, whether this failure episode has been
        # announced, and the last advance skip named, so a standing
        # cause is named once rather than once per boundary.
        self._advance = advance
        self._pending_head: str | None = None
        self._pending_since: float | None = None
        self._fetch_failed_announced = False
        self._advance_skip_named: tuple | None = None
        # The stale-start probe (see _stale_start). Required, with no
        # default: a launcher that forgot it used to build a watch that
        # silently skipped the refusal (issue #936). Production passes
        # checkout_remote_head. A test that is not a launcher passes
        # None, and the probe stays off — a watch then cannot make the
        # check and does not pretend to.
        self._remote_stamp = remote_stamp
        # The code-record seam: a callable told the loaded stamp at
        # startup and retried at every cycle boundary until the
        # record lands (the lock's note_code in production, so the
        # lock's readers can name this watch's code); None silences
        # it. _code_recorded stands once the seam has taken the
        # stamp — until then every boundary re-attempts it (issue
        # #2218).
        self._code_note = code_note
        self._code_recorded = False
        # The set-aside record seam: a callable told the generation
        # set-asides once at startup and whenever they change (the
        # lock's note_set_asides in production, so the studio's
        # owed_next can apply the same exclusion this watch applies);
        # None silences it.
        self._set_asides_note = set_asides_note
        # The blocked set-aside record seam: the same shape for the
        # blocked set-asides (the lock's note_blocked_set_asides in
        # production, so the studio can count the setup-blocked ones
        # and apply the whole set to its owed_next); None silences it.
        self._blocked_set_asides_note = blocked_set_asides_note
        # The unrunnable set-aside record seam: the same shape for
        # the set-asides the runner's own raises earn (the lock's
        # note_unrunnable_set_asides in production, so the studio
        # can apply the exclusion to its owed_next and name the
        # error); None silences it.
        self._unrunnable_set_asides_note = unrunnable_set_asides_note
        # The timeout set-aside record seam: the same shape again
        # (the lock's note_timeout_set_asides in production); None
        # silences it.
        self._timeout_set_asides_note = timeout_set_asides_note
        # The VL meter's standing set (issue #2348): case id -> the
        # fingerprint the case was metered under, for the review-owed
        # cases DD #2340's specimen list does not name. Unlike the
        # session set-asides above this is not a session judgement —
        # it is recomputed from the list at every review selection,
        # and the map is kept only so transitions can be named in
        # the log as they form and lift, and so a damaged list
        # releases nothing: a case is held while the list does not
        # name its standing entry, and joins the review queue at the
        # selection where the list names it. _specimen_list_damage
        # holds the standing damage line, so a broken list is named
        # once, not once per selection.
        self._metered: dict[str, str] = {}
        self._specimen_list_damage: str | None = None
        # The metered record seam: a callable told the metered set
        # once at startup and whenever it changes (the lock's
        # note_metered in production, so the studio can count the
        # held reviews as their own class); None silences it.
        self._metered_note = metered_note

    def stop(self) -> None:
        self.stop_event.set()

    def _set_activity(self, kind: str, case=None, reason: str | None = None) -> None:
        """Record what the watch is doing now, through the activity seam:
        running or reviewing a named case, or waiting between cases.
        Only transitions are written — the same work continuing keeps
        its original `since`, so the record says when this work began,
        not when it was last re-announced. A waiting record may carry
        its `reason`: the gate's current blocker in plain words (issue
        #1039), the same words the watch logs. A change of reason is a
        transition and is written, but it keeps the waiting's original
        `since` — the wait began when it began, however often its cause
        changes, and the studio ages the stall from that start. A
        failed write is said in the log and never stops the watch: the
        record is a courtesy to the studio, the cases are the work."""
        if self.activity is None:
            return
        now = self._activity_now
        same_work = (now is not None and now.get("kind") == kind
                     and now.get("case") == (case.id if case is not None else None))
        if same_work and now.get("reason") == reason:
            return
        record: dict = {"kind": kind,
                        "since": now["since"] if same_work and now.get("since")
                        else ledger_mod.now_iso()}
        if case is not None:
            record["case"] = case.id
            record["label"] = case.label
        if reason:
            record["reason"] = reason
        self._activity_now = record
        try:
            self.activity(record)
        except Exception as exc:
            self.progress(f"smoke watch: I could not record what I am doing "
                          f"({type(exc).__name__}: {exc}); the studio cannot "
                          "show my present work until the record writes again")

    def _note_code(self) -> None:
        """Tell the code record (the lock, in production) the loaded
        stamp, through the seam — at startup, and again at every
        cycle boundary until the record lands (issue #2218). The
        record used to be written once at startup: in the measured
        incident a denied first write (the lock's replace refused
        while a reader held it) left the lock codeless for the
        process's whole life, while its activity records wrote on
        without the field. A failed attempt is said in the log on
        every cycle it stands, not once at startup — a watch whose
        code cannot be recorded keeps saying so until it can. A
        landed record is never re-told: the stamp cannot change
        under a running process (a moved checkout is a re-exec,
        whose fresh process records its own)."""
        if self._code_note is None or self.loaded_stamp is None \
                or self._code_recorded:
            return
        try:
            self._code_note(self.loaded_stamp)
        except Exception as exc:
            self.progress(f"smoke watch: I could not record my code's "
                          f"checkout in my lock ({type(exc).__name__}: "
                          f"{exc}); surfaces that report on me cannot "
                          "name my code until the record writes again")
        else:
            self._code_recorded = True

    def _note_set_asides(self) -> None:
        """Tell the set-aside record (the lock, in production) the
        generation set-asides as they now stand, through the seam. A
        failed write is said in the log and never stops the watch: the
        record is a courtesy to the studio, the cases are the work."""
        if self._set_asides_note is None:
            return
        try:
            self._set_asides_note(sorted(self.session_failed))
        except Exception as exc:
            self.progress(f"smoke watch: I could not record my set-asides "
                          f"({type(exc).__name__}: {exc}); the studio's owed "
                          "list cannot see them until the record writes again")

    def _note_blocked_set_asides(self) -> None:
        """Tell the set-aside record (the lock, in production) the
        blocked set-asides as they now stand, through the seam: one
        {"case", "setup"} record per case, sorted by case, so the
        studio can count the setup-blocked ones and apply the whole
        set to its owed list. A failed write is said in the log and
        never stops the watch, as with _note_set_asides."""
        if self._blocked_set_asides_note is None:
            return
        records = [{"case": case_id, "setup": case_id in self._blocked_setup}
                   for case_id in sorted(self.session_blocked)]
        try:
            self._blocked_set_asides_note(records)
        except Exception as exc:
            self.progress(f"smoke watch: I could not record my blocked "
                          f"set-asides ({type(exc).__name__}: {exc}); the "
                          "studio cannot see them until the record writes again")

    def _set_aside_blocked(self, case, reason: str, *, setup: bool) -> None:
        """Set a blocked case aside for the rest of this session
        (issue #1979), keyed to the fingerprint it blocked under, and
        name the set-aside in the log with the runner's own reason —
        a set-aside the machinery decided on is never silent. The
        record the studio reads follows it at once."""
        self.session_blocked[case.id] = case.fingerprint
        if setup:
            self._blocked_setup.add(case.id)
        self._blocked_attempts.pop(case.id, None)
        if setup:
            self.progress(f"smoke watch: {case.id} is blocked by its setup — "
                          f"{reason}; set aside for this session (it returns "
                          "when its fingerprint changes or the watch restarts)")
        else:
            self.progress(f"smoke watch: {case.id} has been blocked "
                          f"{BLOCKED_SET_ASIDE_AFTER} times in a row — {reason}; "
                          "set aside for this session (it returns when its "
                          "fingerprint changes or the watch restarts)")
        self._note_blocked_set_asides()

    def _note_unrunnable_set_asides(self) -> None:
        """Tell the set-aside record (the lock, in production) the
        unrunnable set-asides as they now stand, through the seam:
        one {"case", "error"} record per case, sorted by case — the
        error the runner raised, so a reader can tell a broken sweep
        setup from a broken case. A failed write is said in the log
        and never stops the watch, as with _note_set_asides."""
        if self._unrunnable_set_asides_note is None:
            return
        records = [{"case": case_id,
                    "error": self._unrunnable_errors.get(case_id, "")}
                   for case_id in sorted(self.session_unrunnable)]
        try:
            self._unrunnable_set_asides_note(records)
        except Exception as exc:
            self.progress(f"smoke watch: I could not record my unrunnable "
                          f"set-asides ({type(exc).__name__}: {exc}); the "
                          "studio cannot see them until the record writes "
                          "again")

    def _set_aside_unrunnable(self, case) -> None:
        """Set a case aside for the rest of this session because the
        runner itself raised on it BLOCKED_SET_ASIDE_AFTER times in
        a row (issue #1981), keyed to the fingerprint it failed
        under, and name the set-aside in the log with the error that
        caused it — a set-aside the machinery decided on is never
        silent. The record the studio reads follows it at once."""
        self.session_unrunnable[case.id] = case.fingerprint
        self._unrunnable_attempts.pop(case.id, None)
        error = self._unrunnable_errors.get(case.id, "the runner raised")
        self.progress(f"smoke watch: {case.id} could not run "
                      f"{BLOCKED_SET_ASIDE_AFTER} times in a row — {error}; "
                      "set aside for this session (it returns when its "
                      "fingerprint changes or the watch restarts)")
        self._note_unrunnable_set_asides()

    def _note_timeout_set_asides(self) -> None:
        """Tell the set-aside record (the lock, in production) the
        timeout set-asides as they now stand, through the seam: the
        case ids, sorted, so the studio's owed_next can apply the
        same exclusion owed_cases applies. A failed write is said in
        the log and never stops the watch, as with _note_set_asides."""
        if self._timeout_set_asides_note is None:
            return
        try:
            self._timeout_set_asides_note(sorted(self.session_timed_out))
        except Exception as exc:
            self.progress(f"smoke watch: I could not record my timeout "
                          f"set-asides ({type(exc).__name__}: {exc}); the "
                          "studio cannot see them until the record writes "
                          "again")

    def _note_metered(self) -> None:
        """Tell the metered record (the lock, in production) the VL
        meter's held set as it now stands, through the seam: one
        {"case", "fingerprint"} record per held case, sorted by
        case, so the studio can count the held reviews as their own
        class. A failed write is said in the log and never stops the
        watch, as with the set-aside notes."""
        if self._metered_note is None:
            return
        records = [{"case": case_id, "fingerprint": self._metered[case_id]}
                   for case_id in sorted(self._metered)]
        try:
            self._metered_note(records)
        except Exception as exc:
            self.progress(f"smoke watch: I could not record my metered "
                          f"reviews ({type(exc).__name__}: {exc}); the "
                          "studio cannot see them until the record writes "
                          "again")

    def _set_aside_timed_out(self, case) -> None:
        """Set a case aside for the rest of this session because it
        timed out BLOCKED_SET_ASIDE_AFTER times in a row (issue
        #1982), keyed to the fingerprint it timed out under, and
        name the set-aside in the log. A single slow run costs the
        case nothing but time: only the consecutive run to the bound
        forms the set-aside. The record the studio reads follows it
        at once."""
        self.session_timed_out[case.id] = case.fingerprint
        self._timeout_attempts.pop(case.id, None)
        self.progress(f"smoke watch: {case.id} has timed out "
                      f"{BLOCKED_SET_ASIDE_AFTER} times in a row; "
                      "set aside for this session (it returns when its "
                      "fingerprint changes or the watch restarts)")
        self._note_timeout_set_asides()

    # -- is the code this process is running still the checkout's code?
    def _boundary_moved(self) -> str | None:
        """The cycle boundary's staleness read: the self-fetch first
        (issue #2022), then the standing moved-HEAD comparison. This
        is the only shape the run loop consults — the fetch and any
        advance it earns happen here, at a boundary, never mid-case:
        a case in flight always finishes on the code it started
        with, and the comparison plus the re-exec close the loop."""
        self._self_fetch()
        return self._moved_head()

    def _self_fetch(self) -> None:
        """Fetch origin and, when current main has moved past the
        code this process loaded, move the checkout to it — once the
        move has settled (see DEFAULT_SETTLE_SECONDS). Called only
        from _boundary_moved, at the loop's two boundary points.

        The disciplines, from the issue: a failed fetch announces
        once per episode and never blocks the cycle — the comparison
        proceeds on the pre-fetch stamp, and unknowable never
        triggers a restart (issue #425). A fetched head that differs
        from the loaded stamp is first only *seen* (named in the log
        once per head); while it keeps changing, each new head
        restarts the settle, so a burst of merges is taken up once,
        onto the settled head. A settled head earns one advance
        attempt per boundary until it lands; a skip is named once
        per (head, cause) and retried at later boundaries, because
        the cause — a dirty tree, say — may clear. A checkout a hand
        already moved to current main needs no advance at all: the
        standing comparison closes that loop this very boundary."""
        if self._advance is None or self._remote_stamp is None \
                or self.loaded_stamp is None:
            return
        remote = self._remote_stamp()
        if remote is None:
            if not self._fetch_failed_announced:
                self._fetch_failed_announced = True
                self.progress(
                    "smoke watch: my boundary fetch of origin failed, "
                    "so I cannot tell whether current main has moved "
                    "— I keep running on the code I have and fetch "
                    "again at the next boundary; a failed fetch never "
                    "stops a case")
            return
        self._fetch_failed_announced = False
        if remote == self.loaded_stamp:
            self._pending_head = None
            self._pending_since = None
            return
        local = self._stamp()
        if local is not None and local == remote:
            # A hand (or the launcher) already moved this checkout to
            # current main: nothing to advance, and _moved_head is
            # about to close the loop on its own.
            self._pending_head = None
            self._pending_since = None
            return
        now = self.clock()
        if self._pending_head != remote:
            self._pending_head = remote
            self._pending_since = now
            self._advance_skip_named = None
            self.progress(
                "smoke watch: current main has moved to "
                f"{remote[:12]} — I fetch for myself now, so no hand "
                "has to move this checkout; I will move it and "
                "restart once the move has settled "
                f"({int(self.settle_seconds)} s unchanged), so a "
                "burst of merges earns one restart onto the settled "
                "head, not one per merge")
            return
        if self._pending_since is not None \
                and now - self._pending_since < self.settle_seconds:
            return
        outcome = self._advance()
        if outcome is None:
            # The checkout itself cannot be read (installed code):
            # honest ignorance — the standing comparison still
            # covers a checkout moved by any other hand.
            return
        result = outcome.get("result")
        if result == "advanced":
            self._pending_head = None
            self._pending_since = None
            self._advance_skip_named = None
        elif result == "current":
            self._pending_head = None
            self._pending_since = None
        elif result == "skipped":
            named = (remote, outcome.get("reason"))
            if self._advance_skip_named != named:
                self._advance_skip_named = named
                self.progress(
                    "smoke watch: current main stands at "
                    f"{remote[:12]}, but I cannot move my checkout "
                    f"to it: {outcome.get('reason')}. I keep running "
                    "on the code I have, and I will try again at a "
                    "later boundary — the move waits until the "
                    "checkout can take it")

    def _moved_head(self) -> str | None:
        """The checkout's current HEAD when it has moved since this
        process started; None when it has not — or when either read is
        unknowable (installed code, no git), because unknowable must
        never trigger a restart loop."""
        if self.loaded_stamp is None:
            return None
        now = self._stamp()
        if now is not None and now != self.loaded_stamp:
            return now
        return None

    def _stale_start(self) -> dict | None:
        """The stale-start refusal (issue #833): when a remote probe is
        wired and it positively reads a current main that is not the
        checkout this process loaded from, the watch must not run a
        single case — every result it recorded would be read as
        current by the surfaces that trust the ledger, while its
        fingerprints came from old code. Returns the refusal outcome,
        or None to run on. Either side unreadable is honest ignorance,
        never a refusal: a watch that cannot check says so (when its
        own stamp is known and only the remote read failed, the
        startup lines above have not covered that case, so it is said
        here) and works, as it does for its own stamp."""
        if self._remote_stamp is None:
            return None
        remote = self._remote_stamp()
        if remote is None:
            if self.loaded_stamp is not None:
                self.progress("smoke watch: I could not check my checkout "
                              "against current main (origin/main could not "
                              "be read), so I start on the code I have — if "
                              "this machine's checkout has moved, restart "
                              "the watch once it is current.")
            return None
        if self.loaded_stamp is None or remote == self.loaded_stamp:
            return None
        self.progress(
            "smoke watch: the checkout is stale — it stands at "
            f"{self.loaded_stamp[:12]} but current main is {remote[:12]}, "
            "so I will not run cases on stale code: their results would "
            "be read as current by every surface that trusts this "
            "ledger. Move the checkout to current main and restart the "
            "watch — a current launcher makes the move itself before "
            "starting me.")
        return {"ran": 0, "stale": True,
                "from": self.loaded_stamp, "to": remote}

    def _note_reload(self, moved_to: str) -> None:
        """Record the restart and say, loudly and in plain words, why —
        the log is the only diagnosis surface a background watch has."""
        self._reload_to = moved_to
        self.progress(
            "smoke watch: MY CODE IS STALE — the DepthDriver checkout moved "
            f"from {self.loaded_stamp[:12]} to {moved_to[:12]} while I was "
            "running, and a running process cannot pick up new code: every "
            "case I derive would be derived by the old code. I am restarting "
            "myself now, between cases (nothing was interrupted), so the new "
            "watch process runs the current code.")

    # -- the review set-aside, keyed to the code it formed under (issue #812)
    def _code_stamp(self) -> str | None:
        """The stamp of the code this process is running: the HEAD
        captured when run() started. Before run() (the tests drive
        single reviews directly) it is a fresh read — the best word
        available for the code in memory."""
        return self.loaded_stamp if self.loaded_stamp is not None else self._stamp()

    def _set_aside_review(self, case_id: str) -> None:
        """Set a blocked review aside for the session, stamped with
        the code it blocked under — the stamp is what a later cycle
        compares against to learn the blockage's code is gone."""
        self.session_review_failed.add(case_id)
        self._review_set_aside_stamps[case_id] = self._code_stamp()

    def _drop_review_set_aside(self, case_id: str) -> None:
        self.session_review_failed.discard(case_id)
        self._review_set_aside_stamps.pop(case_id, None)

    def _return_review_set_asides(self) -> None:
        """Return set-aside reviews whose code has changed under the
        watch (issue #812). A set-aside formed under a stamp the
        checkout no longer carries was a blockage of THAT code — a
        review workflow that would not load, a crash in the review
        path — and the fix for it, when it lands, changes no case
        fingerprint: without this, the case waits for a human to
        restart the watch. Each return is named in the log with its
        reason. Unknown stamps never clear anything: a set-aside
        whose forming code is unknowable, or a checkout that cannot
        be read now, keeps waiting — unknowable is not a change.
        Generation set-asides (session_failed) are NOT touched: a
        recorded fail is a verdict, not a blockage."""
        if not self.session_review_failed:
            return
        now = self._stamp()
        if now is None:
            return
        for case_id in sorted(self.session_review_failed):
            formed = self._review_set_aside_stamps.get(case_id)
            if formed is not None and formed != now:
                self._drop_review_set_aside(case_id)
                self.progress(
                    f"smoke watch: {case_id} returned to the queue: the review "
                    "code changed under the watcher — its review could not run "
                    f"under checkout {formed[:12]}, and the checkout is now "
                    f"{now[:12]}; the review is owed again")

    def _announce_contract_returns(self, reviews: list) -> None:
        """Name, once each, the cases a review-contract move returned
        to the review queue (issue #812): their failed-to-judge
        reviews were recorded under an older contract, so the ledger
        owes them a review the current code can judge. The naming is
        the retry's receipt — a return the machinery decided on is
        never silent — and it fires once per case per session, when
        the case first shows up in the queue again."""
        pending = [c for c in reviews if c.id not in self._announced_returns]
        if not pending:
            return
        doc = ledger_mod.load(self.ledger_file)
        for case in pending:
            if not review_mod.contract_returned(case, doc):
                continue
            self._announced_returns.add(case.id)
            entry = (doc.get("cases") or {}).get(case.id) or {}
            old = (entry.get("review") or {}).get("contract") or 0
            self.progress(
                f"smoke watch: {case.id} returned to the queue: the review "
                "code changed under the watcher — its failed-to-judge review "
                f"was recorded under review contract {old}, and the contract "
                f"is now {review_mod.CONTRACT_VERSION}; it is owed a review "
                "the current code can judge")

    # -- what is owed, in the order it should run
    def _issue_state_read(self, number: int) -> str | None:
        """One issue's state through the seam, cached on the injected
        clock (see ISSUE_STATE_CACHE_SECONDS): a watch that re-reads
        the ledger every cycle does not re-ask GitHub every cycle,
        and a state that could not be read is retried sooner than
        one that could."""
        cached = self._issue_state_cache.get(number)
        now = self.clock()
        if cached is not None:
            taken, state = cached
            ttl = ISSUE_STATE_CACHE_SECONDS if state is not None \
                else ISSUE_STATE_MISS_CACHE_SECONDS
            if now - taken < ttl:
                return state
        state = self._issue_state(number)
        self._issue_state_cache[number] = (now, state)
        return state

    def _documented_deferrals(self, all_cases: list, doc: dict) -> dict[str, int]:
        """The documented-issue skip (issue #2043), recomputed at
        selection time: {case id: issue} for the cases held out of
        the drain — standing verdict FAIL, failure signature linked
        in the map beside the ledger, and the issue not read closed.
        A case enters only on a read that says *open* and leaves
        only on a read that says *closed*: an unreadable state holds
        whatever standing the case already had, so a GitHub outage
        neither spends the card re-confirming documented failures
        nor strands a released case. A case whose link is removed,
        whose signature changes (it re-ran elsewhere and failed
        differently), or whose standing verdict stops being FAIL
        leaves the same way — the skip is only as wide as the
        documentation, and every entrance and release is named in
        the log as it happens."""
        try:
            map_doc = docissues_mod.load(docissues_mod.map_path(self.ledger_file))
        except ValueError as exc:
            # A damaged map is a desk's defect, named in the log —
            # and, like an unreadable issue state, it changes
            # nothing: the standing deferrals hold until it reads
            # again, rather than every held case silently rejoining
            # the drain because a hand-kept file broke.
            if self._documented_map_damage != str(exc):
                self._documented_map_damage = str(exc)
                self.progress(f"smoke watch: the documented-issue map is damaged "
                              f"({exc}); the standing deferrals hold until it reads again")
            return dict(self._documented)
        self._documented_map_damage = None
        current: dict[str, int] = {}
        for case_id, issue in docissues_mod.candidates(all_cases, doc, map_doc).items():
            state = self._issue_state_read(issue)
            if state == "closed":
                continue
            if state == "open" or case_id in self._documented:
                current[case_id] = issue
        for case_id, issue in current.items():
            if case_id not in self._documented:
                self.progress(f"smoke watch: {case_id} is deferred — its failure is "
                              f"documented in issue #{issue}, and re-running it now "
                              f"would only confirm it; it re-earns when the issue closes")
        for case_id, issue in self._documented.items():
            if case_id not in current:
                self.progress(f"smoke watch: {case_id} is released from its documented "
                              f"deferral (issue #{issue}) and returns to the drain")
        self._documented = current
        return current

    def owed_cases(self) -> list:
        all_cases = cases_mod.derive_cases()
        doc = ledger_mod.load(self.ledger_file)
        picked = [c for c in (select(all_cases, doc) or []) if not c.skip]
        # A blocked set-aside (issue #1979) excludes its case while
        # the case still carries the fingerprint it blocked under —
        # the same keying as the fail set-aside beside it, whose key
        # is the recorded state. The unrunnable and timeout
        # set-asides (issues #1981, #1982) exclude theirs the same
        # way: keyed to the fingerprint the case failed or timed
        # out under.
        runnable = [c for c in picked
                    if not (c.id in self.session_failed
                            and coverage_mod.case_state(c, doc) == "fail")
                    and not (c.id in self.session_blocked
                             and self.session_blocked[c.id] == c.fingerprint)
                    and not (c.id in self.session_unrunnable
                             and self.session_unrunnable[c.id] == c.fingerprint)
                    and not (c.id in self.session_timed_out
                             and self.session_timed_out[c.id] == c.fingerprint)]
        # The documented-issue skip (issue #2043): a case whose
        # standing FAIL is documented in an open issue is held out
        # of the drain until the issue closes — re-running it would
        # only confirm the documented failure.
        deferred = self._documented_deferrals(all_cases, doc)
        if deferred:
            runnable = [c for c in runnable if c.id not in deferred]
        # Same ordering as a sweep: owed-ness first (never-run cases ahead
        # of prompt-redos), model footprint inside each rank.
        states = {c.id: coverage_mod.case_state(c, doc) for c in runnable}
        return schedule_mod.schedule(runnable, states=states)

    def _review_meter(self, owed: list) -> list:
        """The VL meter (issue #2348), consulted at review selection:
        the review-owed cases the specimen list names, with the rest
        held into the metered set. The list (smoke/specimens.py,
        beside the ledger) is DD #2340's stated specimen list:
        a case is a specimen exactly when the list names its (id,
        fingerprint) pair — the standing entry the review would
        judge. Held cases are named in the log as they are held, and
        released as they lift: a case the list names later joins the
        queue at this selection, and a case whose fingerprint moved
        is a different run, not the specimen, and stays held. A case
        that stops being review-owed at all leaves the metered set
        silently — it is no longer the review phase's business. A
        damaged list holds the standing meter — the cases already
        held stay held, nothing is held or released on a guess —
        and names its damage once, the documented-issue map's rule.
        A missing list is an empty list: every review-owed case is
        held, each named as it is held, because the meter fails
        toward not reviewing, never toward the unmetered drain."""
        try:
            list_doc = specimens_mod.load(
                specimens_mod.list_path(self.ledger_file))
        except ValueError as exc:
            if self._specimen_list_damage != str(exc):
                self._specimen_list_damage = str(exc)
                self.progress(f"smoke watch: the specimen list is damaged "
                              f"({exc}); the standing meter holds until "
                              "it reads again")
            return [c for c in owed
                    if self._metered.get(c.id) != c.fingerprint]
        self._specimen_list_damage = None
        held = specimens_mod.metered(owed, list_doc)
        for case_id, fingerprint in held.items():
            if self._metered.get(case_id) != fingerprint:
                self.progress(f"smoke watch: {case_id}'s review is metered — "
                              "its standing entry is not on DD #2340's "
                              "specimen list, so its review phase does not "
                              "run; it reviews when the list names it")
        owed_ids = {c.id for c in owed}
        for case_id in self._metered:
            if case_id in owed_ids and case_id not in held:
                self.progress(f"smoke watch: {case_id} is released from the "
                              "VL meter — the specimen list names its "
                              "standing entry, and its review is owed again")
        if held != self._metered:
            self._metered = held
            self._note_metered()
        return [c for c in owed if c.id not in held]

    def review_owed_cases(self) -> list:
        """Cases owed a VL review, minus this session's set-asides and
        minus the VL meter's held set (issue #2348): the review phase
        runs only for the standing entries the specimen list names.
        The review step is the watch's lowest-priority work — it spends
        the card judging results generation may still replace — so the
        loop only consults this when no generation is owed at all."""
        all_cases = cases_mod.derive_cases()
        doc = ledger_mod.load(self.ledger_file)
        named = self._review_meter(review_mod.owed_cases(doc, all_cases))
        return [c for c in named if c.id not in self.session_review_failed]

    # -- one VL review, under the same yield discipline as a case
    def _review_cancelled(self, started: float):
        """The cancelled callable one review's waits poll (issue
        #2018): the guard's own yield/stop decision, and — once the
        review has run past its deadline — the deadline itself.
        Every wait in the review path already polls a callable of
        this shape (the asker's wait does), so the bound needs no
        new machinery inside the waits: at the deadline the poll
        turns true, the wait cancels the review's own prompt (the
        client's cancel names its prompt alone, never another's)
        and raises its cancelled error, which the review phase
        reports as an interruption. _run_one_review then tells the
        deadline's interrupt from a yield by what else fired: the
        guard is polled first, so a yield the guard decided is the
        interrupt's cause whenever both stand."""
        guard_cancelled = self.guard.cancelled

        def cancelled() -> bool:
            if guard_cancelled():
                return True
            return self.clock() - started >= self.review_timeout_seconds

        return cancelled

    def _record_timed_out_review(self, case) -> None:
        """Record a review that ran past its deadline (issue
        #2018): the timeout goes on the case's entry as its
        review-error record — in the same words the log names it —
        so the case's review state reads could-not-run and it stays
        owed, re-earning through the standing path; and the case is
        set aside for the session under the review set-aside, keyed
        to the code it timed out under, so the watch moves on to
        its next work instead of re-entering the same hung wait.
        The set-aside returns the case when the review code changes
        or the watch restarts, exactly like a review that could not
        run."""
        bound = int(self.review_timeout_seconds)
        words = (f"the review timed out: it did not finish in {bound} s, "
                 "so the wait it was in was cancelled and the review "
                 "set aside — the case stays owed")
        review_mod.record_review_error(case.id, case.fingerprint, [words],
                                       self.ledger_file)
        self.progress(f"smoke watch: the review of {case.id} timed out — "
                      f"it did not finish in {bound} s, so the wait it "
                      "was in was cancelled; the timeout is recorded on "
                      "the case, the case is set aside for this session, "
                      "and it stays owed")
        self._set_aside_review(case.id)

    def _run_one_review(self, case) -> bool:
        """Review one case's freshest run. True when a review was
        recorded; a review that could not run is set aside for the
        session (see the constructor), one the yield interrupted stays
        owed, and one that runs past the review deadline is set
        aside as timed out, its timeout recorded on the case (issue
        #2018) — all False, and none is the case's fault."""
        self.progress(f"smoke watch: reviewing {case.id} — {case.label}")
        self._set_activity("reviewing", case)
        self.guard.begin_case()
        started = self.clock()
        try:
            outcome = review_mod.run_reviews(
                [case], client=self.tracked, ledger_file=self.ledger_file,
                progress=self.progress, scratch_base=self.scratch_base,
                cancelled=self._review_cancelled(started), ask=self.review_ask)
        except Exception as exc:
            self.progress(f"smoke watch: the review of {case.id} could not run "
                          f"({type(exc).__name__}: {exc}); set aside for this session")
            self._set_aside_review(case.id)
            return False
        row = (outcome.get("results") or [{}])[0]
        result = row.get("outcome")
        if result == "interrupted":
            self._free_card()
            if self.stop_event.is_set():
                self.progress(f"smoke watch: stopped during the review of {case.id}; it stays owed")
            elif not self.guard.yielded \
                    and self.clock() - started >= self.review_timeout_seconds:
                self._record_timed_out_review(case)
            else:
                self.progress(f"smoke watch: yielded during the review of {case.id} — "
                              f"{self.guard.reason or 'other work arrived'}; "
                              "the card is free and the review stays owed")
            return False
        if result in ("error", "not-reviewable"):
            self._set_aside_review(case.id)
            return False
        self._drop_review_set_aside(case.id)
        return result in ("pass", "fail", "unparseable")



    # -- sleeping without sleeping through a stop
    def _nap(self, seconds: float) -> bool:
        """Sleep in poll-sized steps; True when a stop arrived meanwhile."""
        end = self.clock() + seconds
        while not self.stop_event.is_set():
            left = end - self.clock()
            if left <= 0:
                return False
            self.sleep(min(self.poll_seconds, left))
        return True

    def _owed_phrase(self, owed: list, reviews: list) -> str:
        """The owed work named in the accounting vocabulary (issue
        #811): the watch's work list counted by its parts, each under
        its own name — cases awaiting a run, failed verdicts up for
        their once-a-session re-run, reviews awaiting judgement,
        reviews that could not run and are owed another attempt — so
        the log's figures reconcile with the coverage read's counts
        instead of summing different questions into one "owed"."""
        doc = ledger_mod.load(self.ledger_file)
        awaiting = failed = 0
        for case in owed:
            state = coverage_mod.case_state(case, doc)
            if state == "fail":
                failed += 1
            elif state in coverage_mod.AWAITING_RUN:
                awaiting += 1
        judgement = could_not_run = 0
        for case in reviews:
            if coverage_mod.review_state(case, doc) == "could-not-run":
                could_not_run += 1
            else:
                judgement += 1
        parts = []
        if awaiting:
            parts.append(f"{awaiting} awaiting a run")
        if failed:
            parts.append(f"{failed} failed verdict{'s' if failed != 1 else ''}")
        if judgement:
            parts.append(f"{judgement} awaiting judgement")
        if could_not_run:
            parts.append(f"{could_not_run} review{'s' if could_not_run != 1 else ''} could not run")
        return ", ".join(parts)

    # -- the idle gate
    def _wait_for_idle_window(self, owed_phrase: str, *, post_yield: bool = False) -> bool:
        """True once ComfyUI has been continuously quiet for the gate's
        whole window; False when a stop arrived first. Quiet means: empty
        queue, and no foreign prompt appearing in history during the
        window.

        The window is the caller's to name (issue #2020): the startup
        gate proves the full idle window (`idle_seconds`); a post-yield
        re-entry confirms only that the foreign work has cleared, over
        the short confirmation (`confirm_seconds`). The mechanics are
        one — a foreign prompt landing in the queue or the history
        restarts either window — only the length and the wait's spoken
        cause differ."""
        baseline = self.guard._history_ids()
        baseline = set(baseline) if baseline is not None else set()
        idle_since: float | None = None
        last_note = ""
        while not self.stop_event.is_set():
            now = self.clock()
            state = self.guard._queue_ids()
            ids = self.guard._history_ids()
            busy_note = ""
            if state is None:
                busy_note = "ComfyUI is not answering"
            else:
                running, pending = state
                if running or pending:
                    busy_note = f"ComfyUI is busy ({len(running) + len(pending)} in the queue)"
            if ids is not None:
                fresh = {pid for pid in ids if pid not in baseline}
                if fresh:
                    baseline |= fresh  # seen now; the window restarts from here
                    busy_note = busy_note or "Other work just ran on ComfyUI"
            # The wait's cause rides on the waiting record (issue
            # #1039): these are the watch's own plain words for its
            # blocker, until now spoken only to its log — the studio's
            # watcher line says them, so a wait of hours names what
            # kept resetting the gate. A quiet poll (the window
            # counting down) names that posture instead (issue
            # #1057): nothing is blocking and the gate is simply
            # opening — said on the record, so the line can tell a
            # watcher counting down its quiet window (at start-up,
            # or after yielding to other work) from one stuck
            # waiting for a cause it cannot name. The post-yield
            # confirmation names itself as its own posture (issue
            # #2020): the watch is not counting down the startup
            # window, it is confirming the work it yielded to has
            # cleared — a reader of the line can tell the two apart.
            window = self.confirm_seconds if post_yield else self.idle_seconds
            quiet_reason = ("nothing is blocking — confirming the other "
                            "work has cleared" if post_yield else
                            "nothing is blocking — the quiet window is "
                            "counting down")
            self._set_activity(
                "waiting",
                reason=busy_note or quiet_reason)
            if busy_note:
                idle_since = None
                if busy_note != last_note:
                    if post_yield:
                        self.progress(f"smoke watch: waiting — {busy_note}; "
                                      f"the case resumes after a {int(window)} s "
                                      "confirmation of quiet")
                    else:
                        self.progress(f"smoke watch: waiting — {busy_note}; "
                                      f"a case starts after {int(window)} s of quiet")
                    last_note = busy_note
            else:
                if idle_since is None:
                    idle_since = now
                remaining = window - (now - idle_since)
                if remaining <= 0:
                    return True
                note = f"quiet, {int(remaining // 30)}"  # announce in 30 s steps, not every poll
                if note != last_note:
                    self.progress(f"smoke watch: quiet — resuming in {int(remaining + 0.999)} s "
                                  f"({owed_phrase})")
                    last_note = note
            if self._nap(self.poll_seconds):
                return False
        return False

    # -- the loop
    def run(self) -> dict:
        # The watch's log lines carry reviewer prose (a review's
        # explanation rides its outcome line, and this watch's own
        # could-not-run line quotes the error), so the console streams
        # are made encode-safe here as well as at the CLI entry: a
        # resident process started before the entry guard existed
        # never reloads its code, and the guard must not depend on how
        # the watch was launched (issue #809). The review phase guards
        # itself too (review.run_reviews).
        _encode_safe_streams()
        self.loaded_stamp = self._stamp()
        self.progress(f"smoke watch: started — cases run only after {int(self.idle_seconds)} s "
                      "of quiet, and other work always goes first")
        if self.loaded_stamp is None:
            self.progress("smoke watch: I cannot tell whether my code is current "
                          "(the running code did not come from a git checkout I can "
                          "read), so I cannot restart myself when DepthDriver is "
                          "updated — if this machine's checkout moves, restart the "
                          "watch by hand, or I will keep deriving cases with the "
                          "code I started with.")
        else:
            self.progress(f"smoke watch: my code is from checkout "
                          f"{self.loaded_stamp[:12]} — if that checkout moves, I "
                          "restart myself between cases rather than run stale code")
        if self._advance is not None and self.loaded_stamp is not None:
            self.progress("smoke watch: I fetch for myself at every cycle "
                          "boundary, so a merge to main reaches me without "
                          "a hand moving this checkout; a fetched move is "
                          "taken up once it has settled "
                          f"({int(self.settle_seconds)} s unchanged), and "
                          "only ever between cases")
        # The code record: told at startup, and retried at every
        # cycle boundary until it lands (issue #2218) — see _note_code.
        self._note_code()
        # The set-asides are on record from the start — empty at
        # startup — so a reader can tell "nothing set aside" apart
        # from a watch too old to record them at all (issue #1727).
        self._note_set_asides()
        self._note_blocked_set_asides()
        self._note_unrunnable_set_asides()
        self._note_timeout_set_asides()
        self._note_metered()
        stale = self._stale_start()
        if stale is not None:
            return stale
        ran = 0
        need_gate = True  # the startup gate: prove a full quiet window first
        # Only the process's first gate is the startup gate (issue
        # #2020): every later gate is a re-entry — after a yield, or
        # foreign work seen around a finished case or review — and
        # re-entry confirms over the short window instead of re-proving
        # the full one. A re-exec (the reload path below) starts a new
        # process, whose first gate is a startup gate again.
        startup_gate = True
        while not self.stop_event.is_set():
            # Blocked reviews whose code has changed come back first
            # (issue #812): the return is keyed to the checkout stamp,
            # and it is named in the log before anything else this
            # cycle — including the stale-code restart a moved HEAD
            # also earns, whose fresh process starts with clean sets
            # either way.
            self._return_review_set_asides()
            # The code record retries at the boundary until it lands
            # (issue #2218): a startup write denied leaves the lock
            # codeless, and the boundary — never mid-case — is where
            # the record is re-attempted.
            self._note_code()
            # The cycle boundary is the only place staleness is acted on:
            # a case (or review) in flight always finishes on the code it
            # started with, so a reload can never corrupt a run. The
            # boundary read fetches for itself first (issue #2022), so
            # the checkout a merge moved is this watch's own to take up.
            moved = self._boundary_moved()
            if moved is not None:
                self._note_reload(moved)
                break
            owed = self.owed_cases()
            # Reviews are the lowest-priority owed work: they are only
            # looked at when no generation is owed at all, so a sweep
            # generates everything first and reviews what is unreviewed
            # after — and generation that becomes owed mid-window takes
            # the card back at the re-read below.
            reviews = [] if owed else self.review_owed_cases()
            if reviews:
                self._announce_contract_returns(reviews)
            if not owed and not reviews:
                self._set_activity("waiting")
                if self.session_failed or self.session_review_failed \
                        or self.session_blocked or self.session_unrunnable \
                        or self.session_timed_out or self._documented \
                        or self._metered:
                    # Nothing is awaiting a run or a review — but the
                    # set-asides are named for what they are (issue
                    # #811): a failed verdict is not "still owed", and
                    # a review that could not run must not be folded
                    # into a claim that every case is covered. Neither
                    # must a documented failure held out of the drain
                    # (issue #2043): it is not covered, it is waiting
                    # on its issue.
                    parts = []
                    if self._documented:
                        held = len(self._documented)
                        parts.append(f"{held} documented failure{'s' if held != 1 else ''} "
                                     "deferred behind open issues")
                    if self.session_failed:
                        tried = len(self.session_failed)
                        parts.append(f"{tried} failed verdict{'s' if tried != 1 else ''} "
                                     "tried this session and set aside")
                    if self.session_blocked:
                        held = len(self.session_blocked)
                        parts.append(f"{held} blocked case{'s' if held != 1 else ''} "
                                     "set aside this session")
                    if self.session_unrunnable:
                        stuck = len(self.session_unrunnable)
                        parts.append(f"{stuck} case{'s' if stuck != 1 else ''} "
                                     "could not run this session and set aside")
                    if self.session_timed_out:
                        slow = len(self.session_timed_out)
                        parts.append(f"{slow} timed-out case{'s' if slow != 1 else ''} "
                                     "set aside this session")
                    if self._metered:
                        held = len(self._metered)
                        parts.append(f"{held} review{'s' if held != 1 else ''} "
                                     "held by the VL meter — not on the "
                                     "specimen list")
                    if self.session_review_failed:
                        blocked = len(self.session_review_failed)
                        parts.append(f"{blocked} review{'s' if blocked != 1 else ''} "
                                     "could not run this session and set aside")
                    self.progress("smoke watch: nothing is awaiting a run or a review, but "
                                  + "; ".join(parts)
                                  + " — they wait for a change (or a restart); "
                                    "checking again later")
                else:
                    self.progress("smoke watch: nothing owed — every case is covered, declared "
                                  "skipped, or already fresh; checking again later")
                if self._nap(self.recheck_seconds):
                    break
                continue
            if need_gate:
                self._set_activity("waiting")
                if not self._wait_for_idle_window(self._owed_phrase(owed, reviews),
                                                  post_yield=not startup_gate):
                    break
                need_gate = False
                startup_gate = False
                if self.stop_event.is_set():
                    break
                # The window can take a long while; a checkout pull that
                # landed during it must not buy one more stale-code case
                # — and the boundary read fetches again here, so a merge
                # that landed during the window is seen before the case
                # it would have staled (issue #2022).
                moved = self._boundary_moved()
                if moved is not None:
                    self._note_reload(moved)
                    break
                owed = self.owed_cases()  # the window took a while; re-read the ledger
                reviews = [] if owed else self.review_owed_cases()
                if reviews:
                    self._announce_contract_returns(reviews)
                if not owed and not reviews:
                    continue
            if not owed:
                if self._run_one_review(reviews[0]):
                    ran += 1
                if self.stop_event.is_set():
                    break
                if self.guard.yielded:
                    # Foreign work was seen around the review: the next
                    # item waits for a fresh quiet window.
                    need_gate = True
                continue
            case = owed[0]
            self.progress(f"smoke watch: running {case.id} — {case.label} "
                          f"({self._owed_phrase(owed, [])})")
            self._set_activity("running", case)
            self.guard.begin_case()
            try:
                outcome = runner_mod.run_cases([case], client=self.tracked,
                                               ledger_file=self.ledger_file, wait_s=0,
                                               progress=self.progress,
                                               scratch_base=self.scratch_base,
                                               cancelled=self.guard.cancelled)
            except Exception as exc:
                # A case whose setup itself failed (a scratch game that
                # would not build, a store that would not open) must not
                # kill the watch: report it, re-gate, and move on. The
                # case recorded nothing, so it stays owed — but not at
                # the head forever (issue #1981): could-not-run
                # outcomes count toward the bound the blocked path
                # uses, and at the bound the case is set aside for the
                # session, named in the log and recorded in the lock,
                # so one case whose run raises cannot starve every
                # case behind it. A run of them across different cases
                # is the sweep's own setup failing, and is named as
                # such when it forms.
                error = f"{type(exc).__name__}: {exc}"
                self.progress(f"smoke watch: {case.id} could not run "
                              f"({error}); the watch goes on")
                attempts = self._unrunnable_attempts.get(case.id, 0) + 1
                self._unrunnable_attempts[case.id] = attempts
                self._unrunnable_errors[case.id] = error
                self._cnr_streak.append(case.id)
                if (len(self._cnr_streak) >= BLOCKED_SET_ASIDE_AFTER
                        and len(set(self._cnr_streak)) > 1
                        and not self._cnr_streak_named):
                    self._cnr_streak_named = True
                    distinct = list(dict.fromkeys(self._cnr_streak))
                    self.progress(
                        "smoke watch: " + ", ".join(distinct) + " could not "
                        "run one after another — a run across different "
                        "cases like that is the sweep's own setup failing, "
                        "not the cases; each case is counted toward its "
                        "own set-aside, and the watch goes on")
                if attempts >= BLOCKED_SET_ASIDE_AFTER:
                    self._set_aside_unrunnable(case)
                need_gate = True
                continue
            ran += 1
            # The runner completed a sweep: the run of consecutive
            # could-not-run outcomes is over, whatever this case's
            # verdict is (issue #1981).
            self._cnr_streak.clear()
            self._cnr_streak_named = False
            rows = outcome["results"]
            row = rows[0] if rows else {}
            verdict = row.get("verdict")
            # A case that ran at all stood in the owed list for this
            # attempt, so a blocked set-aside it carried is spent —
            # it never had one, or its fingerprint changed and
            # owed_cases returned it (issue #1979). The blocked
            # branch below forms a fresh one when this attempt
            # earns it.
            if case.id in self.session_blocked:
                self.session_blocked.pop(case.id)
                self._blocked_setup.discard(case.id)
            if verdict != "blocked":
                # A run that reached any other verdict ends the
                # case's run of consecutive blocks.
                self._blocked_attempts.pop(case.id, None)
            # The same spent-pop for the unrunnable and timeout
            # set-asides (issues #1981, #1982): a case that ran at
            # all stood in the owed list for this attempt, so a
            # set-aside it carried is spent — and a completed run
            # ends its run of consecutive could-not-run outcomes.
            if case.id in self.session_unrunnable:
                self.session_unrunnable.pop(case.id)
                self._unrunnable_errors.pop(case.id, None)
            self._unrunnable_attempts.pop(case.id, None)
            if case.id in self.session_timed_out:
                self.session_timed_out.pop(case.id)
            if verdict != "timeout":
                # A run that reached any other verdict ends the
                # case's run of consecutive timeouts.
                self._timeout_attempts.pop(case.id, None)
            if verdict == "fail":
                # Set aside for the rest of this session (see __init__):
                # the ledger keeps it owed, the watch moves on.
                self.session_failed.add(case.id)
            else:
                # A case that ran to a verdict is not a waiting failure
                # any more (it may have been set aside in an earlier cycle
                # and come back stale, then passed).
                self.session_failed.discard(case.id)
            # The set-asides changed (or lifted): the record the studio
            # reads follows them (issue #1727).
            self._note_set_asides()
            self._note_blocked_set_asides()
            self._note_unrunnable_set_asides()
            self._note_timeout_set_asides()
            if verdict == "interrupted":
                self._free_card()
                if self.stop_event.is_set():
                    self.progress(f"smoke watch: stopped during {case.id}; it stays owed")
                    break
                self.progress(f"smoke watch: yielded during {case.id} — "
                              f"{self.guard.reason or 'other work arrived'}; "
                              "the card is free and the case stays owed")
                need_gate = True
            elif verdict == "blocked":
                problems = row.get("problems") or []
                reason = str(problems[0]) if problems else ""
                kind = _blocked_class(reason)
                if kind == "setup":
                    # The environment cannot run this case and cannot
                    # change under this session: set it aside on its
                    # first block (issue #1979). It never reached the
                    # queue, so no re-gate — the next owed case starts
                    # under the gate this cycle already passed.
                    self._set_aside_blocked(case, reason, setup=True)
                elif kind == "busy":
                    # The transient contention the blocked verdict was
                    # designed for: re-gate and retry, until the blocks
                    # run consecutively to the bound — then the case is
                    # set aside like a setup block, and the cases
                    # behind it stop waiting on the queue's weather.
                    attempts = self._blocked_attempts.get(case.id, 0) + 1
                    self._blocked_attempts[case.id] = attempts
                    if attempts >= BLOCKED_SET_ASIDE_AFTER:
                        self._set_aside_blocked(case, reason, setup=False)
                    else:
                        self.progress(f"smoke watch: the queue filled before "
                                      f"{case.id} could start; back to waiting for quiet")
                    need_gate = True
                else:
                    # The server went away: no case's fault, nothing
                    # counted and nothing set aside — the server may
                    # come back, and every case should still be owed
                    # when it does. Re-gate and retry, as before.
                    self.progress(f"smoke watch: {case.id} could not start — "
                                  f"{reason}; back to waiting for quiet")
                    need_gate = True
            elif verdict == "timeout":
                # A recorded timeout is a verdict, and the case stays
                # owed at the head of the schedule — so a case that
                # deterministically times out would re-run
                # back-to-back forever (issue #1982). Consecutive
                # timeouts count toward the bound the blocked path
                # uses; at the bound the case is set aside and the
                # watch moves on. Below the bound the timeout costs
                # the case nothing: a single slow run keeps its
                # retry, and may pass.
                attempts = self._timeout_attempts.get(case.id, 0) + 1
                self._timeout_attempts[case.id] = attempts
                if attempts >= BLOCKED_SET_ASIDE_AFTER:
                    self._set_aside_timed_out(case)
            elif self.guard.yielded:
                # The case finished, but foreign work was seen around it:
                # the next case waits for a fresh quiet window.
                need_gate = True
        if self._reload_to is not None:
            # Not "stopped": the caller re-execs, and the new process's
            # own startup lines continue the log from here.
            return {"ran": ran, "reload": True,
                    "from": self.loaded_stamp, "to": self._reload_to}
        self.progress("smoke watch: stopped")
        return {"ran": ran}

    def _free_card(self) -> None:
        fn = getattr(self.tracked, "free", None)
        if fn is not None:
            try:
                fn()
            except Exception:
                pass  # handing over is a courtesy; a dead server is already free
