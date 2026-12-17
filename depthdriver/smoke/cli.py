"""``dd smoke``: run the live generation smoke cases, or print their coverage.

A local tool, not a CI job — run it when the studio and the card are idle.
See docs/SMOKE.md for the design. Exit codes: 0 = everything selected passed
(or ran unjudged), 1 = a case failed, was blocked by a busy queue, or was
flagged by its VL review, 2 = usage trouble or ComfyUI unreachable.
"""
from __future__ import annotations

import sys

from . import cases as cases_mod
from . import coverage as coverage_mod
from . import ledger as ledger_mod
from . import schedule as schedule_mod
from . import vram as vram_mod

# The default selection: work that is owed. A fresh pass with its prompt
# on record is left alone. An interrupted or timed-out case proved
# nothing, so it is owed again, like a failure that was never the case's
# fault. A case whose last run recorded no prompt is owed a redo (state
# "no-prompt") — the scheduler puts those at the back of the queue,
# behind never-run cases.
OWED = ("never", "stale", "fail", "interrupted", "timeout", "no-prompt")


def _encode_safe_streams() -> None:
    """Make the console streams proof against text they cannot encode.

    The smoke tool prints model prose — VL review explanations above
    all, but also flag notes and checker problems — and model prose
    leaves any given console encoding sooner or later (an arrow, a
    curly quote). On the reference PC the console is cp1252, and a
    progress print raising UnicodeEncodeError there killed a finished
    run's job after every review had been recorded: the exit state
    lied about the runs. With errors backslash-replaced at the stream
    level, an unencodable character prints as its escape and no print
    in this tool — the CLI's own lines, the runner's, the review
    phase's, the watcher's — can sink a run. Streams that cannot be
    reconfigured (a test double, an already-wrapped stream) are left
    as they are. The review phase (review.run_reviews) and the watch
    (watch.Watcher.run) apply this guard themselves as well: the
    entry-point call alone left both at the mercy of how the process
    was launched, and a resident watch started before the guard
    existed never reloads its code (issue #809)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass


def select(all_cases: list, doc: dict, *, names=(), all_: bool = False,
           missing: bool = False, stale: bool = False, force: bool = False) -> list | None:
    """Which cases a run takes, from the flags. Returns None for an unknown
    name (the caller reports it). Skipped cases ride along only when named
    or when everything is taken — the runner reports them without running."""
    if names:
        picked = []
        for name in names:
            case = cases_mod.case_by_id(all_cases, name)
            if case is None:
                return None
            if case not in picked:
                picked.append(case)
        return picked
    if all_ or force:
        return list(all_cases)
    wanted = set()
    if missing:
        wanted.add("never")
    if stale:
        wanted.add("stale")
    if not wanted:
        wanted = set(OWED)
    return [c for c in all_cases if coverage_mod.case_state(c, doc) in wanted]


def _cmd_watch(a) -> int:
    """`dd smoke --watch`: the resident idle-time mode (watch.py). Runs until
    SIGINT/SIGTERM; the stop interrupts the case in flight the same way a
    yield does, and the lock beside the ledger keeps it single-instance —
    a start that finds the lock held waits it out over the startup
    window, saying the wait on the log, before it refuses (issue #2251).
    When the watcher finds its own code stale (the checkout moved under
    it), it stops between cases and this entry point re-execs the same
    command so the watch continues on current code. A watch that STARTS
    on a checkout behind current main refuses instead (issue #833): the
    remote probe is wired here, and so is the lock's code record, so
    the Smoke page can name the code this watch is running. The
    self-fetch's advance probe is wired here too (issue #2022): the
    running watch fetches at its cycle boundaries and fast-forwards
    its own checkout once a fetched move has settled, so no hand has
    to move the checkout for the re-exec to find new code."""
    import signal

    from depthdriver.comfy.client import Client
    from depthdriver.config.host import load_host

    from . import watch as watch_mod

    lock = watch_mod.WatchLock(watch_mod.lock_path(),
                               wait_seconds=a.idle_seconds)
    refusal = lock.acquire()
    if refusal:
        print(f"smoke watch: {refusal}")
        return 2
    host = load_host()
    client = Client.from_host(host, None)
    watcher = watch_mod.Watcher(client, idle_seconds=a.idle_seconds,
                                confirm_seconds=a.confirm_seconds,
                                settle_seconds=a.settle_seconds,
                                review_timeout_seconds=a.review_timeout_seconds,
                                activity=lock.note_activity,
                                advance=watch_mod.checkout_advance,
                                remote_stamp=watch_mod.checkout_remote_head,
                                code_note=lock.note_code,
                                set_asides_note=lock.note_set_asides,
                                blocked_set_asides_note=lock.note_blocked_set_asides,
                                unrunnable_set_asides_note=lock.note_unrunnable_set_asides,
                                timeout_set_asides_note=lock.note_timeout_set_asides,
                                metered_note=lock.note_metered)
    if client.queue_depth() is None:
        print("smoke watch: ComfyUI is not answering yet — the watch waits for it "
              "(the URL comes from the host file, or DD_COMFY_URL)")

    def _stop(signum, frame):  # noqa: ARG001 — the signal shape
        watcher.stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _stop)
        except (ValueError, OSError):
            pass  # not the main thread, or the platform has no such signal
    try:
        outcome = watcher.run()
    finally:
        lock.release()
    if outcome.get("stale"):
        # The watch refused its start: the checkout it loaded from is
        # behind current main, and it ran nothing. A refusal exit, like
        # the lock's above — a launcher that retries sees the same
        # refusal until the checkout moves, and the watch's own log
        # line carries the remedy in plain words.
        print("smoke watch: not starting on stale code "
              f"(checkout {str(outcome.get('from'))[:12]}; current main "
              f"{str(outcome.get('to'))[:12]}) — move the checkout to "
              "current main and restart the watch")
        return 2
    if outcome.get("reload"):
        # The watcher found its own code stale and stopped between
        # cases; the lock is already released, so the replacement
        # process re-acquires it as its own. This never returns.
        print("smoke watch: restarting into the current code now "
              f"(checkout {str(outcome.get('from'))[:12]} → "
              f"{str(outcome.get('to'))[:12]})")
        watch_mod.reexec()
    return 0


def cmd_smoke(a) -> int:
    _encode_safe_streams()
    if a.cases[:1] == ["kept-run"]:
        # `dd smoke kept-run <case>` (issue #2037): the subcommand form
        # of --kept-run, so the read is spelled the way the issue names it.
        if len(a.cases) != 2:
            print("usage: dd smoke kept-run <case>")
            return 2
        a.kept_run = a.cases[1]
        a.cases = []
    if not a.generations and (a.route or a.subject or a.since or a.until):
        # The four report flags are read only by the generation
        # accounting branch; anywhere else they were silently ignored
        # (issue #1758). Refuse them where they mean nothing.
        print("--route, --subject, --since and --until only mean anything "
              "with --generations; without it they would be ignored.")
        return 2
    all_cases = cases_mod.derive_cases()
    doc = ledger_mod.load()
    if a.coverage:
        skip_reasons = {c.id: c.skip for c in all_cases if c.skip}
        from . import notes as notes_mod

        try:
            notes_doc = notes_mod.load()
        except ValueError:
            notes_doc = {}
        print(coverage_mod.render_text(coverage_mod.coverage(doc, notes_doc), skip_reasons))
        return 0
    if a.generations:
        from . import genacct

        try:
            rep = genacct.report(doc["generations"], route=a.route, subject=a.subject,
                                 since=a.since, until=a.until)
        except ValueError as exc:
            # A bad or reversed date (issue #1758): the refusal in
            # plain words, not a traceback.
            print(f"smoke: {exc}")
            return 2
        print(genacct.render(rep))
        return 0
    if a.why:
        from . import why as why_mod

        text, ok = why_mod.explain(a.why, doc, all_cases)
        print(text)
        return 0 if ok else 2
    if getattr(a, "kept_run", None):
        from . import keptrun as keptrun_mod

        matches = cases_mod.case_name_matches(all_cases, a.kept_run)
        if len(matches) > 1:
            ids = ", ".join(c.id for c in matches)
            print(f"'{a.kept_run}' matches more than one case: {ids}. Name the full id of the one you mean.")
            return 2
        text, ok = keptrun_mod.explain(a.kept_run, doc, all_cases)
        print(text)
        return 0 if ok else 2
    if a.vram:
        from depthdriver.core import catalog as catalog_mod

        print(vram_mod.render_text(vram_mod.rows(catalog_mod.workflows(), doc)))
        return 0
    if a.watch:
        return _cmd_watch(a)
    if a.review and a.no_review:
        print("--review and --no-review contradict each other; give at most one.")
        return 2
    if a.review:
        return _cmd_review_only(a, all_cases, doc)
    for name in a.cases:
        matches = cases_mod.case_name_matches(all_cases, name)
        if len(matches) > 1:
            # A bare name two cases share (issue #1759): run none and
            # name the full ids — a silent pick would run one case and
            # report it as the answer to a name that meant two.
            ids = ", ".join(c.id for c in matches)
            print(f"'{name}' matches more than one case: {ids}. Name the full id of the one you mean.")
            return 2
    picked = select(all_cases, doc, names=a.cases, all_=a.all,
                    missing=a.missing, stale=a.stale, force=a.force)
    if picked is None:
        known = ", ".join(c.id for c in all_cases)
        print(f"No smoke case matches. Cases are: {known}")
        return 2
    if a.cpu:
        picked = [c for c in picked if not cases_mod.needs_server(c)]
        if not picked:
            print("No CPU-only cases in that selection — every case it names "
                  "exercises a workflow or loads a model.")
            return 0
    runnable = [c for c in picked if not c.skip]
    if not runnable:
        for case in picked:
            print(f"skip {case.id} — {case.skip}")
        print("Nothing to run.")
        return 0
    from depthdriver.comfy.client import Client
    from depthdriver.config.host import load_host

    host = load_host()
    client = Client.from_host(host, None)
    # The server is probed only when a picked case needs it (issue
    # #1756): op and command cases run in-process, and an action case
    # that exercises no workflow and loads no model runs on the CPU
    # alone — gating those behind the GPU machine meant the cheapest
    # third of the suite could not run at all without it, and CI never
    # ran it. `server_ok` records whether the server answered, for the
    # review follow-up below.
    server_ok = False
    if any(cases_mod.needs_server(c) for c in runnable):
        depth = client.queue_depth()
        if depth is None:
            print("ComfyUI did not answer — is it running? (The URL comes from the host file, or DD_COMFY_URL.)")
            return 2
        server_ok = True
        if a.no_wait and depth > 0:
            print(f"ComfyUI is busy ({depth} in the queue) and --no-wait was given; nothing was run.")
            return 2
    from . import runner

    try:
        outcome = runner.run_cases(picked, client=client, wait_s=0 if a.no_wait else a.wait)
    except runner.SmokeError as exc:
        print(f"smoke: {exc}")
        return 2
    rows = outcome["results"]
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    parts = ", ".join(f"{n} {v}" for v, n in sorted(counts.items()))
    print(f"\nSmoke run finished: {parts}.")
    print(schedule_mod.describe_changes(outcome["changes"], outcome["changes_unscheduled"],
                                        sum(1 for r in rows if r["verdict"] not in ("skipped",))))
    print(f"Ledger: {ledger_mod.ledger_path()}")
    code = 1 if counts.get("fail") or counts.get("blocked") else 0
    if not a.no_review:
        # The follow-up: the runs this invocation just made get their VL
        # review now, while the card is already warm. --no-review skips
        # it; the reviews stay owed for a later run or the watch.
        from . import review as review_mod
        from . import verdicts as verdicts_mod

        just_ran = [c for c in picked
                    if any(r["case"] == c.id and r["verdict"] in verdicts_mod.JUDGED for r in rows)]
        owed = [c for c in just_ran if review_mod.review_owed(c, ledger_mod.load())]
        if owed and not server_ok and client.queue_depth() is None:
            # The run needed no server, and the review model lives on
            # it: with ComfyUI silent the reviews stay owed for a later
            # run or the watch — the run's own verdicts stand.
            print(f"\nVL review follow-up: {len(owed)} result(s) are owed a review, "
                  "but ComfyUI did not answer; the reviews stay owed.")
            owed = []
        if owed:
            print(f"\nVL review follow-up: {len(owed)} result(s) to review.")
            review_code = _review_phase(owed, client)
            code = code or review_code
    return code


def _review_phase(cases: list, client, *, force: bool = False) -> int:
    """Run the VL review step over cases and print its summary. The exit
    code carries a flagged review the way it carries a failed case: a
    No from the reviewer is a finding the operator should see."""
    from . import review as review_mod
    from . import runner as runner_mod

    try:
        outcome = review_mod.run_reviews(cases, client=client, force=force)
    except runner_mod.SmokeError as exc:
        print(f"smoke: {exc}")
        return 2
    counts: dict[str, int] = {}
    for row in outcome["results"]:
        counts[row["outcome"]] = counts.get(row["outcome"], 0) + 1
    parts = ", ".join(f"{n} {v}" for v, n in sorted(counts.items()))
    print(f"VL review finished: {parts}.")
    return 1 if counts.get("fail") else 0


def _cmd_review_only(a, all_cases: list, doc: dict) -> int:
    """`dd smoke --review`: run only the VL review step, over every
    result that is owed one (or the named cases)."""
    from depthdriver.comfy.client import Client
    from depthdriver.config.host import load_host

    from . import review as review_mod

    if a.cases:
        picked = []
        for name in a.cases:
            matches = cases_mod.case_name_matches(all_cases, name)
            if len(matches) > 1:
                ids = ", ".join(c.id for c in matches)
                print(f"'{name}' matches more than one case: {ids}. Name the full id of the one you mean.")
                return 2
            case = cases_mod.case_by_id(all_cases, name)
            if case is None:
                known = ", ".join(c.id for c in all_cases)
                print(f"No smoke case matches. Cases are: {known}")
                return 2
            if case not in picked:
                picked.append(case)
    else:
        picked = review_mod.owed_cases(doc, all_cases, force=a.force)
    if not picked:
        print("No results are waiting for a VL review.")
        return 0
    host = load_host()
    client = Client.from_host(host, None)
    depth = client.queue_depth()
    if depth is None:
        print("ComfyUI did not answer — is it running? (The URL comes from the host file, or DD_COMFY_URL.)")
        return 2
    if a.no_wait and depth > 0:
        print(f"ComfyUI is busy ({depth} in the queue) and --no-wait was given; nothing was reviewed.")
        return 2
    return _review_phase(picked, client, force=a.force)


def add_parser(sub) -> None:
    s = sub.add_parser("smoke", help="live generation smoke: run the rigging checks against ComfyUI, or print coverage")
    s.add_argument("cases", nargs="*", help="case names (a workflow id or an action name); default: the missing, stale and failed cases")
    s.add_argument("--all", action="store_true", help="run every case, fresh passes included")
    s.add_argument("--cpu", action="store_true", help="run only the cases that need no ComfyUI: the op and command cases, and the action cases that exercise no workflow and load no model (issue #1756)")
    s.add_argument("--missing", action="store_true", help="run only cases that have never run")
    s.add_argument("--stale", action="store_true", help="run only cases whose workflow or definition changed since their last run")
    s.add_argument("--force", action="store_true", help="re-run even fresh passes")
    s.add_argument("--coverage", action="store_true", help="print the coverage report and run nothing")
    s.add_argument("--generations", action="store_true", help="print the generation accounting report (issue #1111): every recorded generation attempt read back as success rates per route and subject, and run nothing")
    s.add_argument("--route", metavar="ID", help="with --generations: only this route's attempts (a workflow or driver id)")
    s.add_argument("--subject", metavar="ID", help="with --generations: only this subject's attempts")
    s.add_argument("--since", metavar="WHEN", help="with --generations: only attempts at or after this ISO date or datetime")
    s.add_argument("--until", metavar="WHEN", help="with --generations: only attempts at or before this ISO date or datetime")
    s.add_argument("--why", metavar="CASE", help="for one case, explain which part of what it tests changed since its recorded run (or that nothing did), and run nothing")
    s.add_argument("--kept-run", metavar="CASE", help="for one case, assemble its kept runs in one read — packet, outputs, card and graph, locations resolved from the store, missing artefacts named as gaps (also spelled: dd smoke kept-run CASE); run nothing")
    s.add_argument("--vram", action="store_true", help="print the catalog's VRAM peaks next to what this machine's smoke runs measured, and run nothing")
    s.add_argument("--wait", type=float, default=900, help="seconds to wait for a busy ComfyUI queue before skipping a case (default 900)")
    s.add_argument("--no-wait", action="store_true", help="refuse to run while the ComfyUI queue is busy")
    s.add_argument("--watch", action="store_true", help="stay resident: work through the owed cases whenever ComfyUI is idle, yield to other work, and resume after a quiet window (Ctrl-C stops)")
    s.add_argument("--idle-seconds", type=float, default=150, help="with --watch: seconds of continuous quiet ComfyUI needs before the watch's first case starts — the startup gate; also how long a start waits for a watch already holding the lock before refusing (default 150)")
    s.add_argument("--confirm-seconds", type=float, default=15, help="with --watch: seconds of continuous quiet that confirm the other work has cleared before a yielded case resumes — the post-yield re-entry (default 15)")
    s.add_argument("--settle-seconds", type=float, default=60, help="with --watch: seconds a fetched move of current main must stand unchanged before the watch moves its own checkout to it and restarts — the merge-burst debounce for the watch's self-fetch (default 60)")
    s.add_argument("--review-timeout-seconds", type=float, default=1920, help="with --watch: seconds one VL review may run before the watch calls it timed out, cancels the wait it is in, records the timeout on the case and sets the case aside for the session (issue #2018; the default is the review phase's own arithmetic — two asks, two attempts each, the asker's 480 s wait: 2 × 2 × 480)")
    s.add_argument("--review", action="store_true", help="run only the VL review follow-up: send unreviewed picture results to the review model, record its answers on the entries and flag the failures (named cases, or every result owed a review; with --force, re-review results that already carry one)")
    s.add_argument("--no-review", action="store_true", help="skip the VL review follow-up that normally reviews what a run just generated; the reviews stay owed")
    s.set_defaults(fn=cmd_smoke)
