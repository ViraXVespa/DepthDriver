#!/usr/bin/env python3
"""The PR-path checks, exactly as CI runs them on a pull request.

    python tools/check_pr.py [--base REF] [--full] [--e2e]
                             [--only {all,units,guards}] [--shard INDEX/COUNT]

--base REF  diff base for the affected tests (default: merge-base with origin/main)
--full      run the whole unit suite instead of the affected tests (CI's
            form on every PR head since issue #2843)
--e2e       also run the three e2e suites locally, when this change needs them
--only      run only the unit phase (units) or only the guards + wheel smoke
            (guards) instead of everything (all, the default). CI runs the
            two halves as parallel jobs; a local run without the flag is
            unchanged.
--shard     run one deterministic slice of the unit phase, INDEX/COUNT with
            INDEX from 0 (CI: --shard 0/4 .. 3/4 as a matrix). The slices
            partition the selected modules: every selected module lands in
            exactly one slice, and the union of the slices is the unsharded
            selection. A module named in SPLIT_MODULES is dealt by class
            instead of whole — its classes land across the slices as
            module.Class units — so no single module sets a slice's floor.
            The always-run cross-cutting set is pinned to slice
            0, whole and exactly once — see shard_partition.
--emit-shard-weights
            after the unit phase, fold this run's measured module times
            into the shard-balancing table (tools/shard_weights.json,
            see _module_weight) and write it back. The re-earning act
            for the table: run it on a full-suite run.

The unit phase runs one module at a time and prints, for every module,
its test count and duration, next to the run's selected-vs-full module
counts — the measurement log issue #859's finding 3 (and the pricing
requirement on it) asks for, so the affected selection's price, and the
full suite's on main, are read off the log instead of estimated. The
phase's output form is issue #2619's: a module's captured output is
never streamed — the per-test passing narration is not the record —
and a red phase prints its bounded failure account (each failing
test's header and deciding lines) before the per-module lines, with
the closing summary naming the failing tests and their assertions,
so a red log read from its head yields what failed.

Runs the affected unit tests plus the always-run cross-cutting set
(tools/affected_tests.py ALWAYS_RUN: the tests whose verdict depends on the
tree as a whole, which the import-based selection cannot be trusted to
pick), or the full suite with --full, plus the fast
cross-cutting guards: release check, generated lists,
hardware profiles, the VRAM-figure guard, the docs guards (workflow notes,
model license rows, starter-type counts, the workflow title table, the
telemetry event list), the generated CLI table and the
generated MCP tool inventory, the studio app bundle's carriage when the
change touches the app (tools/app_bundle_check.py on the PR path: app
sources land alone and the bundle follows as its own carry, judged
byte-exact; tools/build_app.py --check unscoped), dd check on the
fake game and a fresh dd
init, the mesh set's manifest contract (tools/meshset_check.py), the
Python-floor scan (tools/floor_check.py: no syntax or stdlib call newer
than pyproject.toml's declared floor, issue #1687), the front-door
claims guard (tools/front_door_check.py: the public claims on the
README and the feature tour against their registered proof statuses,
issue #1207), the baseline pawl (tools/baseline_pawl.py: no
size-baseline entry re-saves upward without its record in the
growth ledger, issue #1730), and the
wheel build + install smoke. Every step runs even when
an earlier step fails: the run tallies every failure and reports them
together at the end, exiting non-zero if any step failed (issue #997),
so one run names every broken step instead of only the first. The one
exception is a chain of order-dependent steps — the fresh-init chain
among the guards, and each e2e chain: a chain stops at its own first
failure and its remaining steps are reported as skipped, because they
would only fail again on the state the failed step was to create.

On the PR path in CI (--base given, --full not) the guards are scoped to
the change (issue #894): each guard runs exactly when the change touches
its inputs (tools/affected_tests.py GUARD_INPUTS), because a generated
surface's freshness depends only on its inputs — running them all on
every PR made any merge to main stale every open branch. The release
check still always runs (its scope is the PR's own files). A push to
main (--full) and a local run without --base run every guard, as before.
A PR on its landing head (issue #2317) is passed --full by CI, so it
runs every guard and the whole unit suite: the head already contains
the base tip, and the tree judged is the tree that would land.

The e2e suites are opt-in locally: they run here only with --e2e, as the
last steps, and only when the change needs them (the studio or the e2e run
itself changed). plan_e2e plans the three suites as independent chains;
they run in order by default, or concurrently with --e2e-parallel (they
are separate processes with separate game copies, ports and screenshot
directories, so a concurrent wall is the longer suite, not the sum).
Without --e2e they never run locally; when the change
needs them the script says so in plain words at the end instead of staying
silent. CI's own gate is unchanged (tools/affected_tests.py --e2e-needed
is the same gate CI uses): CI runs the e2e jobs on a PR exactly when this
script says they are needed.

Timing accounting (issue #2036): every run appends exactly one timing
row to a durable log — one JSON object per line with named fields
(start, end, duration_s, mode, verdict, pid) — so local gate cost is a
read, not an archaeology dig. The log lives at
<scratch_root>/check-pr-timing.jsonl (see timing_log_path), overridable
with $DD_CHECK_PR_TIMING_LOG. The row is written by a TimingRecorder
(tools/check_pr_timing.py) installed as soon as the arguments parse:
it writes on normal exit
(verdict pass/fail/error), from an atexit fallback if the run dies by
exception (verdict incomplete), and from a signal handler when the run
is killed by SIGTERM/SIGINT/SIGHUP (verdict killed) — so foreground,
backgrounded and cap-killed runs each leave exactly one row. A run
killed by SIGKILL cannot write anything from inside the process; that
is the one case no in-process instrument can cover.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import affected_tests  # noqa: E402
import check_pr_timing  # noqa: E402
import venv_paths  # noqa: E402

TimingRecorder = check_pr_timing.TimingRecorder

VENV = sys.executable


def run(cmd: list[str], *, env: dict[str, str] | None = None) -> int:
    print("+ " + " ".join(str(c) for c in cmd), flush=True)
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(cmd, cwd=REPO, env=full_env).returncode


def scratch_root() -> Path:
    """Where check_pr's scratch lives: TMPDIR when the run sets it,
    else a folder under the user's home (issue #1741)."""
    return Path(os.environ.get("TMPDIR") or Path.home() / ".cache" / "depthdriver")


TIMING_LOG_ENV = "DD_CHECK_PR_TIMING_LOG"


def timing_log_path() -> Path:
    """The durable timing log's path (issue #2036): one JSON row per
    check_pr run, appended, never rewritten. $DD_CHECK_PR_TIMING_LOG
    names another file when set (tests, one-off reads); otherwise the
    log sits beside check_pr's scratch root — under the user's home by
    default, so it survives the run and the checkout that made it."""
    override = os.environ.get(TIMING_LOG_ENV)
    if override:
        return Path(override)
    return scratch_root() / "check-pr-timing.jsonl"


def timing_mode(args: argparse.Namespace) -> str:
    """The run's mode, as the timing row names it: the selection the
    run paid for, with its modifiers — e.g. "affected", "full",
    "only-guards", "affected+e2e", "affected+shard-0/4"."""
    if args.full:
        mode = "full"
    elif args.only != "all":
        mode = f"only-{args.only}"
    else:
        mode = "affected"
    if getattr(args, "e2e", False):
        mode += "+e2e"
    if getattr(args, "shard", None) is not None:
        index, count = args.shard
        mode += f"+shard-{index}/{count}"
    return mode


def _smoke_output(cmd: list[str], *, cwd: Path | None = None) -> str:
    """Run one of the wheel smoke's commands and return its stdout. A
    non-zero exit prints the captured output and reads as an empty
    string. The content assertions (issue #1835) read output, not just
    exit codes: the commands they guard exit 0 over an empty list when
    the wheel ships none of the data they list."""
    proc = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=cwd)
    if proc.returncode:
        print("+ " + " ".join(str(c) for c in cmd), flush=True)
        print(proc.stdout, end="")
        print(proc.stderr, end="", file=sys.stderr)
        return ""
    return proc.stdout


def wheel_smoke(tmp: Path) -> int:
    """Build the wheel, install it in a fresh venv, and run the same smoke
    commands CI runs. A package the wheel does not ship fails here, not in CI."""
    if run([VENV, "-m", "pip", "install", "-q", "build"]):
        return 1
    wheel = tmp / "wheel"
    if run([VENV, "-m", "build", "--wheel", "--outdir", str(wheel)]):
        return 1
    venv = tmp / "venv"
    if run([VENV, "-m", "venv", str(venv)]):
        return 1
    pip = str(venv_paths.venv_bin(venv, "pip"))
    dd = str(venv_paths.venv_bin(venv, "dd"))
    whl = next(wheel.glob("*.whl"))
    if run([pip, "install", str(whl)]):
        return 1
    for cmd in ([dd, "check", "--game", "tests/fixtures/minigame"],
                [dd, "img", "--help"], [dd, "img", "find", "--help"],
                [dd, "clip", "--help"], [dd, "mesh", "--help"], [dd, "ops", "--help"],
                [dd, "ops", "list"], [dd, "ops", "presets"],
                [dd, "golden", "--list"],
                [dd, "run", "still", "--game", "tests/fixtures/minigame", "--type", "coin",
                 "--step", "art", "--workflow", "qwen-int8", "--dry-run"]):
        if run(cmd):
            return 1
    # The shipped-data assertions (issue #1835): the commands above exit
    # 0 over empty data, so these read the output. `dd golden --list` in
    # the loop already asserts the golden archive ships (it exits 2 when
    # no archive is installed); these assert the built-in glyph sets,
    # style packs and trial kit ship. The probe runs the installed
    # package's own interpreter from a scratch cwd, so the checkout's
    # folders cannot stand in for the wheel's.
    if "playstation" not in _smoke_output([dd, "glyphs", "list"]):
        print("wheel smoke: dd glyphs list names no built-in glyph set — "
              "the wheel ships none")
        return 1
    probe = ("from pathlib import Path\n"
             "from depthdriver import PKG_DIR\n"
             "from depthdriver.style import packs\n"
             "print('packs:', [p['id'] for p in packs.list_packs(Path('.'))['packs']])\n"
             "trial = PKG_DIR / 'godot' / 'trial'\n"
             "print('trial kit:', sorted(p.name for p in trial.iterdir()) "
             "if trial.is_dir() else 'missing')\n")
    out = _smoke_output([str(venv_paths.venv_bin(venv, "python")), "-c", probe], cwd=tmp)
    if "flat-finish" not in out or "trial.tscn" not in out:
        print("wheel smoke: the built-in style packs or the trial kit are "
              "missing from the wheel")
        return 1
    return 0


E2E_NOTICE = ("check_pr: e2e: needed for this change but not run — "
              "pass --e2e to run it locally, or CI will run it")


class UnitFailure(NamedTuple):
    """One failing unit module's account (issue #2619): the module,
    its failing tests as (test id, deciding line) pairs — what the
    closing summary names — and the bounded account lines the phase
    prints at its head."""
    module: str
    tests: list[tuple[str, str]]
    account: list[str]


# A failure block whose body fits this many lines stands whole in the
# account; a longer block keeps its head and its deciding tail (the
# last frame and the exception line) with the elided count named —
# issue #2619's stated bound, per failing test.
ACCOUNT_BODY_WHOLE = 12


def _failure_blocks(text: str) -> list[list[str]]:
    """Split a unittest run's stderr into its failure blocks: each
    begins with a `FAIL: `/`ERROR: ` header and runs to the next block
    or the run's trailer. The per-test narration lines unittest -v
    interleaves (`test_x (module.Class) ... FAIL`) do not start with
    the header prefix and never open a block."""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if line.startswith(("FAIL: ", "ERROR: ")):
            if current:
                blocks.append(current)
            current = [line]
        elif current is not None:
            if line.startswith("=====") or line.startswith("Ran "):
                blocks.append(current)
                current = None
            else:
                current.append(line)
    if current:
        blocks.append(current)
    return blocks


def _account_block(block: list[str]) -> tuple[str, str, list[str]]:
    """One failure block in the account's bounded form: returns the
    test id, its deciding line (the block's last line — the exception
    and its assertion), and the account lines: the header, then the
    body whole when it fits the bound, else the body's head and
    deciding tail with the elision named between them."""
    header = block[0]
    test_id = header.split(": ", 1)[1] if ": " in header else header
    body = [ln for ln in block[1:] if set(ln) != {"-"}]
    while body and not body[-1].strip():
        body.pop()
    deciding = body[-1].strip() if body else ""
    if len(body) <= ACCOUNT_BODY_WHOLE:
        return test_id, deciding, [header, *body]
    frame_at = max(i for i, ln in enumerate(body)
                   if ln.startswith("  File "))
    tail = body[frame_at:]
    elided = frame_at - 1
    if len(tail) > 10:
        # A long deciding tail (a multi-line assertion diff): keep the
        # frame and the exception's own tail, elide its middle too, so
        # the block's cap holds in every shape.
        elided += len(tail) - 5
        tail = [*tail[:2], *tail[-3:]]
    lines = [header, body[0], *tail,
             f"    (\u2026 {elided} lines of this traceback elided \u2014 "
             f"the deciding lines stand above)"]
    return test_id, deciding, lines


# The last unit phase's per-module results — (module, count line,
# elapsed seconds, return code) per module — kept for the
# --emit-shard-weights fold, which reads the phase's own measurements.
LAST_UNIT_RESULTS: list[tuple[str, str, float, int]] = []


def run_units(modules: list[str]) -> list[UnitFailure]:
    """Run the unit phase one module at a time, timing each, and return
    the failing modules' accounts.

    Per-module runs are the measurement instrument issue #859's
    finding 3 (and Vira's pricing requirement on it) asked for: the
    job log carries every module's duration and test count next to
    the selected-vs-full counts main() prints, so the price of the
    selection — and of the full suite on main — is read off the log
    instead of estimated. A module's failure does not stop the phase
    (the #997 tally rule): the remaining modules still run, and the
    caller reports every failing module together at the end.

    The phase's output form is issue #2619's: a module's own output
    is captured, never streamed — unittest -v's per-test passing
    narration (and anything a passing test prints) is not the record.
    When the phase completes, a red phase prints its bounded failure
    account first — every failing test's header and deciding lines,
    parsed from the captured output — before the per-module
    measurement lines, so a red log read from its head yields what
    failed within its opening lines; the measurement lines follow,
    one per module, and the closing summary names the failing tests
    and their assertions (see _run_checks). A module that exits
    non-zero with no parseable failure block (an interpreter crash)
    contributes its output's tail to the account under its own
    header — the account never names nothing."""
    results: list[tuple[str, str, float, int]] = []
    failures: list[UnitFailure] = []
    for module in modules:
        started = time.monotonic()
        proc = subprocess.run([VENV, "-m", "unittest", module, "-v"],
                              cwd=REPO, capture_output=True, text=True)
        elapsed = time.monotonic() - started
        ran = re.search(r"Ran (\d+) tests?", proc.stderr or "")
        count = f"{ran.group(1)} tests, " if ran else ""
        results.append((module, count, elapsed, proc.returncode))
        if proc.returncode != 0:
            tests: list[tuple[str, str]] = []
            account: list[str] = []
            for block in _failure_blocks(proc.stderr or ""):
                test_id, deciding, lines = _account_block(block)
                tests.append((test_id, deciding))
                account.extend(lines)
            if not account:
                tail = (proc.stderr or proc.stdout or "").splitlines()[-10:]
                account = [f"== {module}: exited {proc.returncode} without "
                           f"a failure block \u2014 its output's tail:", *tail]
                tests.append((module, tail[-1].strip() if tail
                              else f"exit {proc.returncode}"))
            failures.append(UnitFailure(module, tests, account))
    if failures:
        print("check_pr: unit failure account \u2014 the failing tests and "
              "their deciding lines, before the phase's measurement lines "
              "(issue #2619):", flush=True)
        for failure in failures:
            for line in failure.account:
                print(line, flush=True)
    for module, count, elapsed, rc in results:
        verdict = "ok" if rc == 0 else "FAILED"
        print(f"check_pr: module {module} \u2014 {count}{elapsed:.2f}s \u2014 {verdict}",
              flush=True)
    LAST_UNIT_RESULTS.clear()
    LAST_UNIT_RESULTS.extend(results)
    return failures


SHARD_WEIGHTS_PATH = Path(__file__).with_name("shard_weights.json")

_measured_weights_cache: dict[str, float] | None = None


def _measured_weights() -> dict[str, float]:
    """The shard-balancing table: each unit module's measured run time.

    tools/shard_weights.json, committed data — module name to median
    seconds across sampled full-suite boards (issue #2843: harvested
    from the shard jobs' own per-module lines, the measurement log
    the unit phase prints; re-earned by --emit-shard-weights). An unreadable
    or missing table reads as empty and _module_weight falls back to
    file size: a degraded balance, never a wrong partition — the
    partition's union law does not depend on the weights."""
    global _measured_weights_cache
    if _measured_weights_cache is None:
        try:
            raw = json.loads(SHARD_WEIGHTS_PATH.read_text(encoding="utf-8"))
            _measured_weights_cache = {str(k): float(v) for k, v in raw.items()}
        except (OSError, ValueError, AttributeError):
            _measured_weights_cache = {}
    return _measured_weights_cache


def _module_weight(module: str) -> int:
    """A module's shard-balancing weight: its measured run time, in
    centiseconds, from the committed table (see _measured_weights).

    File size, the proxy this replaced, misjudged the suite by 2x
    end to end (issue #2843): the measured partition deals the suite
    level where the size partition left its slowest shard at more
    than double its lightest. A module the table does not name takes
    the table's median — a neutral prior until its first measured
    run enters the table. The table is committed data, so the
    partition stays a pure function of the tree and two runs of the
    same checkout always agree on it."""
    table = _measured_weights()
    if table:
        seconds = table.get(module)
        if seconds is None:
            seconds = statistics.median(table.values())
        return max(1, round(seconds * 100))
    path = REPO / "tests" / "unit" / (module.rpartition(".")[2] + ".py")
    try:
        return path.stat().st_size
    except OSError:
        return 0


# Modules dealt to the shards by class, not whole (issue #2847).
# The smoke module alone set the board's floor after the #2843
# re-balance (738s of a [458, 738, 458, 458]s partition): no placement
# of one module cures a floor the module itself is, so the partition
# deals its classes as module.Class units and the module's cost
# spreads over every shard. A split module's classes keep their
# verdicts whole — the split is placement only: each class still runs
# as one unittest target, judging what it judges today, and the union
# of the class units is the module's own load (see _split_classes).
SPLIT_MODULES = {"tests.unit.test_smoke"}

_split_classes_cache: dict[str, list[str]] | None = None


def _split_classes(module: str) -> list[str]:
    """A split module's class units' class names, sorted.

    Enumerated by the unittest loader from the module's own load —
    the class segment of every test ID the module load carries — so
    the units are exactly the classes the unsharded run runs: a class
    carrying no tests in the module (an imported base) forms no unit,
    and the union of the units' loads is the module's load, test for
    test. A pure function of the tree: the same checkout enumerates
    the same classes on every machine."""
    global _split_classes_cache
    if _split_classes_cache is None:
        _split_classes_cache = {}
    if module not in _split_classes_cache:
        import importlib
        import unittest

        # The tools' own path setup names tools/, not the repo root
        # the test modules live under (ci_shard_verdict.py imports
        # this function with only tools/ on its path) — put the root
        # on the path before importing the module.
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))

        def ids(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    yield from ids(item)
                else:
                    yield item.id()

        loaded = importlib.import_module(module)
        suite = unittest.TestLoader().loadTestsFromModule(loaded)
        names = {tid.split(".")[3] for tid in ids(suite)}
        _split_classes_cache[module] = sorted(names)
    return _split_classes_cache[module]


def _unit_weight(unit: str) -> int:
    """A partition unit's shard-balancing weight, in centiseconds.

    A unit is a module, or a split module's class (module.Class).
    The class's own measured table entry governs when it stands;
    a class the table does not name takes its module's measured
    weight divided by the module's class count — the module's cost
    is its classes' sum, so the share is the neutral prior — and
    anything else falls to _module_weight's standing rules."""
    table = _measured_weights()
    if unit in table:
        return max(1, round(table[unit] * 100))
    parent = unit.rpartition(".")[0]
    if parent in SPLIT_MODULES and parent in table:
        return max(1, round(table[parent] * 100) // len(_split_classes(parent)))
    return _module_weight(unit)


def emit_shard_weights(results: list[tuple[str, str, float, int]]) -> None:
    """Fold one unit phase's measured module times into the table.

    Each module this run measured takes the median of its standing
    table value and this run's time (a module new to the table takes
    this run's time outright), so one run's noise moves a weight by
    half at most and repeated re-earnings converge on the median.
    Modules the run did not measure keep their standing values.
    A sharded run measures a split module's classes one by one, so
    their times fold under the class keys (module.Class) the
    partition reads; the module's own key keeps the unsharded runs'
    measurements, which no sharded partition reads for a split
    module."""
    table = dict(_measured_weights())
    for module, _count, elapsed, _rc in results:
        if module in table:
            table[module] = round(statistics.median([table[module], elapsed]), 2)
        else:
            table[module] = round(elapsed, 2)
    SHARD_WEIGHTS_PATH.write_text(
        json.dumps(table, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"check_pr: shard weights re-earned — {len(results)} module times "
          f"folded into {SHARD_WEIGHTS_PATH.name} ({len(table)} modules)")


def shard_partition(modules: set[str], pinned: set[str], count: int) -> list[list[str]]:
    """Partition the selected unit modules into `count` deterministic shards.

    The always-run cross-cutting set (tools/affected_tests.py ALWAYS_RUN)
    is pinned to shard 0, whole and exactly once: those tests judge the
    tree as a whole, the set is deliberately small, and duplicating it
    across every shard would pay its cost `count` times for no extra
    coverage, while splitting it would scatter one coherent verdict.
    The pin holds under both run shapes — the affected selection, and
    the full suite a landing head runs (issue #2317) — the set stands
    whole in shard 0 either way.
    A selected module named in SPLIT_MODULES (and not pinned) is dealt
    by class instead of whole: its classes enter the deal as
    module.Class units, each a unittest target of its own (issue
    #2847). The union law is stated over tests, not names: the shards'
    units run exactly the selection's tests, each exactly once — a
    split module's class units partition its own load (see
    _split_classes), and every other module stands whole in one shard.
    Shard 0's balancing weight includes the pinned set, so the remaining
    units are dealt away from it. The rest are dealt heaviest-first
    (weight: measured run time — see _unit_weight) into the currently
    lightest shard, ties broken by shard index and then unit name —
    a pure function of the inputs, the table and the tree, so
    the partition is identical on every machine and every run.
    """
    shards: list[list[str]] = [[] for _ in range(count)]
    weights = [0] * count
    pinned_here = sorted(set(pinned) & set(modules))
    for module in pinned_here:
        shards[0].append(module)
        weights[0] += _module_weight(module)
    units: list[str] = []
    for module in sorted(set(modules) - set(pinned_here)):
        if module in SPLIT_MODULES:
            units.extend(f"{module}.{name}" for name in _split_classes(module))
        else:
            units.append(module)
    rest = sorted(units, key=lambda u: (-_unit_weight(u), u))
    for unit in rest:
        target = min(range(count), key=lambda i: (weights[i], i))
        shards[target].append(unit)
        weights[target] += _unit_weight(unit)
    return [sorted(shard) for shard in shards]


def _shard_spec(spec: str) -> tuple[int, int]:
    """Parse a --shard INDEX/COUNT value for argparse."""
    try:
        index_s, count_s = spec.split("/")
        index, count = int(index_s), int(count_s)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"shard must be INDEX/COUNT (e.g. 0/4), got {spec!r}") from None
    if count < 1 or not 0 <= index < count:
        raise argparse.ArgumentTypeError(
            f"shard INDEX must satisfy 0 <= INDEX < COUNT, got {spec!r}")
    return index, count


def plan_e2e(files: list[str], want_e2e: bool, starter: Path, host: Path
             ) -> tuple[list[list[tuple[str, list[str], dict[str, str] | None]]], str | None]:
    """The local e2e step chains for this change, and a notice to print instead.

    E2e runs locally only when it is both needed (the studio or the e2e run
    itself changed) and asked for (--e2e). Needed but not asked for is never
    a silent skip: the caller prints the returned notice. Not needed means
    no chains and no notice, whatever was asked for.

    The steps come back as three independent chains: the fake-game suite
    on its own, the starter chain (dd init, then the starter suite — the
    suite needs the init, so those two stay in order), and the served-demo
    click-through on its own (it builds and serves its own demo
    population, so nothing orders it against the other two). The caller
    runs them serially in this order by default, or concurrently with
    --e2e-parallel (run_step_chains): the suites are separate
    processes with separate temp game copies, ephemeral server ports and
    screenshot directories, so running them side by side changes nothing
    any one observes, and the wall becomes the longer chain, not the
    sum — on a machine that can host two Chromium suites at once (the
    shared worker VM cannot; see PR #863's measurements). Inside one
    suite there is no such split: its four scenarios share one server,
    one browser and one mutable game copy, and later scenarios read state
    the earlier ones created — see issue #860 for that assessment."""
    if not affected_tests.e2e_needed(files):
        return [], None
    if not want_e2e:
        return [], E2E_NOTICE
    minigame: list[tuple[str, list[str], dict[str, str] | None]] = [
        ("e2e, practice mode, fake game",
         [VENV, "tests/e2e/e2e.py", "--shots", "e2e-shots/minigame"], None),
    ]
    starter_chain: list[tuple[str, list[str], dict[str, str] | None]] = [
        ("e2e starter game, from a fresh dd init",
         [VENV, "dd.py", "init", str(starter), "--name", "Starter"],
         {"DD_HOST_FILE": str(host)}),
        ("e2e, practice mode, starter types",
         [VENV, "tests/e2e/e2e.py", "--game", str(starter), "--shots", "e2e-shots/starter"], None),
    ]
    demo: list[tuple[str, list[str], dict[str, str] | None]] = [
        ("e2e, served demo click-through",
         [VENV, "tests/e2e/pages_demo.py", "--shots", "e2e-shots/demo"], None),
    ]
    return [minigame, starter_chain, demo], None


def _run_step_chains(chains: list[list[tuple[str, list[str], dict[str, str] | None]]]) -> list[str]:
    """Run step chains concurrently; steps within a chain run in order.

    Returns the failing steps' names — the first failure of each chain
    that failed — in the chains' original order (empty when everything
    passed). A chain stops at its own first failure (later steps in
    that chain do not run: they build on the state the failed step was
    to create); the other chains run to completion, so the result names
    every chain's outcome, not just the fastest one's."""
    import threading
    results: dict[tuple[int, int], int] = {}

    def work(chain_index: int, chain: list[tuple[str, list[str], dict[str, str] | None]]) -> None:
        for step_index, (name, cmd, env) in enumerate(chain):
            print(f"== {name}", flush=True)
            rc = run(cmd, env=env)
            results[(chain_index, step_index)] = rc
            if rc:
                break

    threads = [threading.Thread(target=work, args=(i, chain))
               for i, chain in enumerate(chains) if chain]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return [name
            for chain_index, chain in enumerate(chains)
            for step_index, (name, _cmd, _env) in enumerate(chain)
            if results.get((chain_index, step_index))]


def run_step_chains(chains: list[list[tuple[str, list[str], dict[str, str] | None]]]) -> str | None:
    """The first failing step's name across the chains, or None when
    everything passed. Kept for callers that only need the headline;
    run_step_chains_all returns every failing chain's first failure."""
    failures = _run_step_chains(chains)
    return failures[0] if failures else None


def run_step_chains_all(chains: list[list[tuple[str, list[str], dict[str, str] | None]]]) -> list[str]:
    """Every failing chain's first failing step, in the chains' original
    order (empty when everything passed) — the tally form check_pr's
    summary reports (issue #997)."""
    return _run_step_chains(chains)


def guard_steps(files: list[str], tmp_path: Path, scoped: bool = False
                ) -> list[tuple[str, list[str], dict[str, str] | None]]:
    """The cross-cutting guards, in run order: SHORTEST FIRST
    (issue #867, Vira's rule), so a cheap failure surfaces before the long
    steps are paid for. Durations are the phase timings measured on CI run
    48464440096 (the #859 audit's sample): roadmap 0.03s, VRAM 0.2s, MCP
    doc 0.3s, CLI doc 0.5s, showcase 0.5s, docs copies 0.6s, hardware
    profiles 0.6s, generated game list 0.6s, dd check on the fake game
    0.7s, the mesh-set manifest check ~1s (the interpreter and the
    corroborate imports dominate; the validation itself is
    milliseconds), the workflow drift check ~2s (a full
    `gameright setup ci` generation dominates), the fresh-init
    chain 0.8-0.9s per step, the verb
    registration check ~6s (measured locally; building a live studio
    Api over the fixture game dominates), release check 8.4s. The
    fresh-init chain's three steps are order-dependent (init, then check,
    then build-list) and keep their order as one block. The SPA bundle
    guard goes last: unscoped it is the longest guard of all (a full
    npm ci + tsc + vite build; 1m44s wall measured on the shared
    worker VM 2026-12-09, npm ci alone 36s of it); on the PR path the
    carriage judge pays that build only for a bundle carry, and reads
    every other app change's shape without building (issue #2107); the
    wheel smoke (15s on CI) runs after the guards in main() - the one
    inversion, disclosed on PR #863: the wheel is a packaging smoke, not
    a tree check, and it is the guards job's final word either way.

    With scoped=True (the PR path in CI: --base given, --full not), a
    guard runs only when the change touches its inputs
    (tools/affected_tests.py GUARD_INPUTS, issue #894): a generated
    surface's freshness depends only on its inputs, so a change that
    touches none of them cannot stale it, and another branch's landing
    cannot redden this one through it. The release check always runs —
    its scope is the PR's own files. Unscoped (a push to main, a local
    run without --base) every guard runs, as before.

    The floor scan (tools/floor_check.py, issue #1687) measured ~9s on
    the shared worker VM — parsing every .py file with the floor's
    grammar dominates — so it sits with the slow end, before the
    release check. The front-door claims guard (tools/front_door_check.py,
    issue #1207) sits beside it: its text scan is instant, but the
    smoke-case derivation its figures check against renders the cases'
    fixture material once and costs about the same (~10s locally).
    The fingerprint-records check (tools/fingerprint_records.py,
    issue #2212) is a diff read over the records directory — the
    sub-second class — and sits with the baseline pawl, its
    subject's neighbour. The layer guard (tools/layer_check.py,
    issue #1795) parses the same whole package as the floor scan
    and judges its imports against the layer table the code map
    carries, so it sits with the slow end too. The declared-deps
    guard (tools/declared_extras.py --completeness, issue #2946)
    parses the same package's imports against pyproject.toml's
    declaration — prove's half of the conditional-deps ruling, the
    declaration's completeness judged statically — and sits beside
    them (~4s measured locally)."""
    tagged: list[tuple[str, str, list[str], dict[str, str] | None]] = [
        ("roadmap", "roadmap is current (GameRight check on design/roadmap.yaml)",
         [VENV, "tools/roadmap_check.py"], None),
        ("vram", "VRAM figures agree with the catalog", [VENV, "tools/vram_check.py"], None),
        ("mcp_doc", "MCP doc inventory matches the registry", [VENV, "tools/mcp_doc.py"], None),
        ("cli_doc", "CLI reference matches the parser", [VENV, "tools/cli_doc.py"], None),
        ("index_doc", "what-it-does index matches its sources", [VENV, "tools/index_doc.py"], None),
        ("showcase", "showcase page is current", [VENV, "tools/build_showcase.py"], None),
        ("docs", "docs copies agree with their sources", [VENV, "tools/docs_check.py"], None),
        ("profiles", "hardware profiles are valid", [VENV, "dd.py", "profiles", "--check"], None),
        ("game_list", "generated game list is current",
         [VENV, "dd.py", "build-list", "--game", "tests/fixtures/minigame", "--check"], None),
        ("dd_check", "dd check on the fake game",
         [VENV, "dd.py", "check", "--game", "tests/fixtures/minigame"], None),
        ("meshset", "mesh set manifest holds its contract",
         [VENV, "tools/meshset_check.py"], None),
    ]
    host = tmp_path / "host.toml"
    newgame = tmp_path / "newgame"
    tagged.append(("fresh_init", "dd check on a fresh dd init",
                   [VENV, "dd.py", "init", str(newgame), "--name", "CI Game"],
                   {"DD_HOST_FILE": str(host)}))
    tagged.append(("fresh_init", "dd check on the fresh game",
                   [VENV, "dd.py", "check", "--game", str(newgame)], None))
    tagged.append(("fresh_init", "build-list on the fresh game",
                   [VENV, "dd.py", "build-list", "--game", str(newgame), "--check"], None))
    tagged.append(("verb_registration",
                   "verb registrations agree across CLI, MCP and studio",
                   [VENV, "tools/verb_registration.py"], None))
    tagged.append(("fingerprint_records",
                   "fingerprint records carry no standing number in flight",
                   [VENV, "tools/fingerprint_records.py", "check"], None))
    tagged.append(("baseline_pawl",
                   "baseline pawl: no upward re-save without its record",
                   [VENV, "tools/baseline_pawl.py"], None))
    tagged.append(("baselines_gr",
                   "GameRight baselines: no upward re-save without its "
                   "raise record on the entry",
                   [VENV, "tools/baseline_gr_check.py"], None))
    tagged.append(("floor",
                   "Python floor: no syntax or stdlib call newer than the floor",
                   [VENV, "tools/floor_check.py"], None))
    tagged.append(("layers",
                   "import layers face the right way (shrink-only baseline)",
                   [VENV, "tools/layer_check.py"], None))
    tagged.append(("declared_deps",
                   "declared deps: every conditional import carries a declared dep",
                   [VENV, "tools/declared_extras.py", "--completeness"], None))
    tagged.append(("front_door",
                   "front-door claims match their registered proof status",
                   [VENV, "tools/front_door_check.py"], None))
    tagged.append(("release", "release check", [VENV, "tools/release_check.py"], None))
    if affected_tests.guard_needed("app_bundle", files):
        # The SPA bundle guard (SPA design §3.2): the committed bundle
        # must be what the committed source builds. Only for changes that
        # touch the app — Node is a VM-side build tool, and unrelated PRs
        # never pay for it. (This guard has always been input-scoped;
        # it is the model the others now follow on the PR path.)
        # The bundle rides with its sources (the carriage rule of
        # issue #2107 is retired, issue #2517): on the PR path the
        # verify runs the build on any change that touches the app,
        # and the carried bundle must be exactly what the change's
        # sources build. Unscoped (a push to main, a local run) the
        # read is the tree whole, as before: the committed bundle
        # against the build of the committed source.
        if scoped:
            tagged.append(("app_bundle", "studio app bundle is current",
                           [VENV, "tools/app_bundle_check.py"], None))
        else:
            tagged.append(("app_bundle", "studio app bundle is current",
                           [VENV, "tools/build_app.py", "--check"], None))
    if scoped:
        needed = affected_tests.needed_guards(files)
        tagged = [step for step in tagged if step[0] in needed]
    return [(name, cmd, env) for _guard, name, cmd, env in tagged]


# The fresh-init chain's step names (guard_steps keeps the three
# together as one order-dependent block): each step builds on the game
# the step before it made, so the chain tallies as a chain — see
# run_steps.
FRESH_INIT_CHAIN = ("dd check on a fresh dd init",
                    "dd check on the fresh game",
                    "build-list on the fresh game")


def run_steps(steps: list[tuple[str, list[str], dict[str, str] | None]]
              ) -> tuple[list[str], list[str]]:
    """Run steps in order, tallying failures instead of stopping at
    the first (issue #997): every step runs, each failure is named as
    it happens and collected, and the caller reports them together at
    the end. Returns (failures, skipped).

    The fresh-init chain is the one dependency inside the step list:
    when one of its steps fails, the chain's later steps are skipped
    (returned in `skipped`, not counted as failures) — they would only
    fail again on the missing game the failed step was to create.
    Every other step is independent and always runs."""
    failures: list[str] = []
    skipped: list[str] = []
    chain_failed = False
    for name, cmd, env in steps:
        if name in FRESH_INIT_CHAIN and chain_failed:
            skipped.append(name)
            print(f"== {name}: skipped — an earlier step in the fresh-init "
                  f"chain failed", flush=True)
            continue
        print(f"== {name}", flush=True)
        if run(cmd, env=env):
            failures.append(name)
            print(f"check_pr: FAILED at: {name}", flush=True)
            if name in FRESH_INIT_CHAIN:
                chain_failed = True
    return failures, skipped


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PR-path checks, as CI runs them.")
    ap.add_argument("--base", default=None, help="diff base (default: merge-base with origin/main)")
    ap.add_argument("--full", action="store_true", help="run the whole unit suite, not the affected tests")
    ap.add_argument("--e2e", action="store_true",
                    help="also run the e2e suites locally, when this change needs them")
    ap.add_argument("--e2e-parallel", action="store_true",
                    help="with --e2e, run the three suites concurrently instead of in "
                         "order (they are independent processes; see plan_e2e). Measured "
                         "caution: two Chromium suites at once OOM-crashed on the shared "
                         "1.5-CPU worker VM (PR #863) - use it on a machine with room.")
    ap.add_argument("--only", choices=("all", "units", "guards"), default="all",
                    help="run only the unit phase or only the guards + wheel smoke "
                         "(CI's parallel split; default: everything, as a local run has always done)")
    ap.add_argument("--shard", type=_shard_spec, default=None, metavar="INDEX/COUNT",
                    help="run one deterministic slice of the unit phase, INDEX from 0 "
                         "(CI's unit matrix; the slices partition the selected modules)")
    ap.add_argument("--emit-shard-weights", action="store_true",
                    help="after the unit phase, fold this run's measured module "
                         "times into tools/shard_weights.json (the table's "
                         "re-earning act; see _module_weight)")
    args = ap.parse_args(argv)
    if args.e2e and args.only != "all":
        ap.error("--e2e runs as part of the full run; it cannot combine with --only units/guards")
    if args.e2e_parallel and not args.e2e:
        ap.error("--e2e-parallel only changes how --e2e runs; pass --e2e too")
    # Timing accounting (issue #2036): the recorder arms here — after
    # the arguments parse, so a usage error or --help (not a run)
    # writes no row, and before any work, so every later exit path
    # (return, exception, kill signal) leaves exactly one row.
    recorder = TimingRecorder(timing_log_path(), timing_mode(args))
    recorder.install()
    try:
        rc = _run_checks(args)
    except Exception:
        recorder.write("error")
        raise
    recorder.write("pass" if rc == 0 else "fail" if rc == 1 else "error")
    return rc


def _run_checks(args: argparse.Namespace) -> int:
    try:
        files = affected_tests.changed_files(args.base)
    except RuntimeError as exc:
        print(f"check_pr: {exc}", file=sys.stderr)
        return 2
    modules = affected_tests.all_test_modules() if args.full else affected_tests.pr_modules(files)
    label = "full suite" if args.full else "affected + always-run cross-cutting"
    # The selection's size against the whole suite, in every run's log:
    # half of the measurement issue #859's finding 3 requires (the
    # other half is run_units' per-module durations).
    print(f"check_pr: unit selection: {len(modules)} of "
          f"{len(affected_tests.all_test_modules())} modules ({label})", flush=True)
    unit_modules: list[str] | None = None
    if modules:
        if args.shard is not None:
            index, count = args.shard
            selected = shard_partition(modules, affected_tests.ALWAYS_RUN, count)[index]
            print(f"check_pr: shard {index}/{count} - {len(selected)} unit entries "
                  f"from {len(modules)} modules ({label}); the {count} shards partition "
                  f"the selection, always-run cross-cutting set pinned to shard 0", flush=True)
            if selected:
                unit_modules = selected
            else:
                print("check_pr: this shard holds no unit modules; skipping the unit step")
        else:
            unit_modules = sorted(modules)
    else:
        print("check_pr: no unit tests touch this change; skipping the unit step")
    failures: list[str] = []
    unit_detail: dict[str, list[tuple[str, str]]] = {}
    chain_skipped: list[str] = []
    e2e_notice = None
    # The scratch lives under the user's home by default (issue #1741):
    # /tmp on a shared VM is a small tmpfs every desk contends for, and
    # a default that defeats the house rule for every run that forgets
    # TMPDIR lands its failure on other desks' work. The run's directory
    # is pid-stamped and printed, so a killed run's orphan is
    # attributable, not a guess.
    root = scratch_root()
    root.mkdir(parents=True, exist_ok=True)
    print(f"check_pr: scratch at {root} (this run: dd-check-pr-{os.getpid()}-*)")
    with tempfile.TemporaryDirectory(prefix=f"dd-check-pr-{os.getpid()}-", dir=root) as tmp:
        tmp_path = Path(tmp)
        # Phase order is shortest-first (#867): the guards (~30s in all)
        # and the wheel smoke (15s) run before the unit phase (minutes),
        # so in a combined local run the cheap verdicts print first. In
        # CI the phases are separate parallel jobs and the order here
        # costs nothing. The e2e chains stay last: they are the longest
        # phase and the only opt-in one. The order is about reading, not
        # gating: since issue #997 every phase runs even when an earlier
        # one failed, and all failures tally into the one summary at
        # the end.
        steps: list[tuple[str, list[str], dict[str, str] | None]] = []
        # The PR path in CI passes --base (and not --full): its guards are
        # scoped to the surfaces this change touches (issue #894). A push
        # to main passes --full and a local run without --base keeps the
        # unscoped behaviour — every guard runs.
        scoped = args.base is not None and not args.full
        if args.only in ("all", "guards"):
            steps.extend(guard_steps(files, tmp_path, scoped=scoped))
            if scoped:
                ran = {name for name, _cmd, _env in steps}
                untouched = [name for name, _cmd, _env in
                             guard_steps(files, tmp_path) if name not in ran]
                print(f"check_pr: guards scoped to this change (issue #894); "
                      f"skipped as untouched: {', '.join(untouched) or 'none'}",
                      flush=True)
        guard_failures, chain_skipped = run_steps(steps)
        failures.extend(guard_failures)
        if args.only in ("all", "guards"):
            if scoped and not affected_tests.guard_needed("wheel", files):
                print("== wheel build + install smoke: skipped — this change "
                      "touches no package input (issue #894)", flush=True)
            else:
                print("== wheel build + install smoke", flush=True)
                if wheel_smoke(tmp_path):
                    failures.append("wheel build + install smoke")
                    print("check_pr: FAILED at: wheel build + install smoke",
                          flush=True)
        if args.only in ("all", "units") and unit_modules is not None:
            print(f"== unit tests ({label})", flush=True)
            for failure in run_units(unit_modules):
                step = f"unit tests ({label}): {failure.module}"
                failures.append(step)
                unit_detail[step] = failure.tests
                print(f"check_pr: FAILED at: {step}", flush=True)
            if args.emit_shard_weights:
                emit_shard_weights(LAST_UNIT_RESULTS)
        if args.only == "all":
            e2e_chains, e2e_notice = plan_e2e(files, args.e2e,
                                              tmp_path / "starter", tmp_path / "starter-host.toml")
            if not args.e2e_parallel:
                # The default stays the serial order the suites have
                # always run in: the chains flattened into one. The
                # concurrent run is one flag away (--e2e-parallel) on a
                # machine that can host two Chromium suites at once.
                e2e_chains = [[step for chain in e2e_chains for step in chain]]
            failures.extend(run_step_chains_all(e2e_chains))
    if failures:
        print(f"check_pr: FAILED — {len(failures)} step(s) failed:")
        for name in failures:
            print(f"  - {name}")
            # A unit step's summary line names its failing tests and
            # their assertions, not only the module (issue #2619).
            for test_id, deciding in unit_detail.get(name, []):
                print(f"      {test_id} \u2014 {deciding}")
        if chain_skipped:
            print("check_pr: skipped because an earlier step in their chain "
                  f"failed: {', '.join(chain_skipped)}")
        if e2e_notice:
            print(e2e_notice)
        return 1
    if args.only != "all":
        print(f"check_pr: OK - {args.only} only")
        return 0
    needed = affected_tests.e2e_needed(files)
    print(f"check_pr: OK \u2014 e2e needed on this change: {'yes' if needed else 'no'}")
    if e2e_notice:
        print(e2e_notice)
    return 0


if __name__ == "__main__":
    sys.exit(main())
