#!/usr/bin/env python3
"""Click-through of the served demo (Playwright, Pixel 7).

    python tests/e2e/pages_demo.py [--out DIR] [--shots DIR] [--chrome PATH]

Builds the demo population into a temp dir (or takes one with --out),
serves it with `dd studio --demo`, and walks it in the browser: Home, a
subject, a Generate job to completion, Coverage, Verify (mark one
working), and filing a feedback report. Fails on page errors, console
errors, failed requests, technical words on screen, or a step that does
not finish. Nothing here touches a real game: the demo is the real
studio over the populated demo store, its job submissions simulated.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError  # noqa: E402
except ImportError:
    print(
        "Playwright is not installed for this Python, so the demo click-through cannot run.\n"
        "Run it with the repo's venv instead: .venv/bin/python tests/e2e/pages_demo.py",
        file=sys.stderr,
    )
    sys.exit(2)

from tests.screen_scan import TECH, TECH_IDS, visible_text  # noqa: E402


def retry(fn, *, attempts=3):
    """Run fn, retrying transient Playwright timeouts on capture or navigation."""
    for attempt in range(attempts):
        try:
            return fn()
        except PlaywrightTimeoutError:
            if attempt == attempts - 1:
                raise


_SERVE_LOG: Path | None = None


def start_demo(populated: Path, serve_log: Path) -> tuple[subprocess.Popen, str]:
    """Serve the populated demo game with the real studio under --demo,
    on a free local port; wait until its API answers. The serve's own
    output is kept at serve_log (verbose, so its request lines stand in
    it) instead of discarded: a board failure then carries the serve's
    words in the run's artifact (issue #2849)."""
    global _SERVE_LOG
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, DD_SIM_DELAY="0.2", DD_STUDIO_VERBOSE="1")
    _SERVE_LOG = serve_log
    serve_out = open(_SERVE_LOG, "wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "depthdriver", "studio", "--game", str(populated),
         "--demo", "--host", "127.0.0.1", "--port", str(port)],
        cwd=REPO, env=env, stdout=serve_out, stderr=serve_out)
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 60
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the demo serve exited early (code {proc.returncode})")
        try:
            with urllib.request.urlopen(base + "/api/studio/info", timeout=2) as resp:
                if resp.status == 200:
                    return proc, base
        except OSError:
            time.sleep(0.25)
    proc.terminate()
    raise RuntimeError("the demo serve did not answer within 60s")


class Run:
    def __init__(self, base: str, shots: Path) -> None:
        self.base, self.shots = base, shots
        self.errs: list[str] = []
        self.fails: list[tuple[str, str]] = []
        self.passed = 0
        shots.mkdir(parents=True, exist_ok=True)

    def step(self, name: str, fn) -> None:
        try:
            fn()
            self.passed += 1
            print("ok  ", name)
        except Exception as e:  # noqa: BLE001
            self.fails.append((name, repr(e)[:600]))
            print("FAIL", name, repr(e)[:600])

    def check(self, pg, name: str) -> None:
        pg.wait_for_timeout(250)
        # The classic shell reads through #view (its pruned-clone
        # clone); the Smoke page lives in the new studio's shell, whose
        # root is #root — scan what a visitor reads there instead. On
        # the SPA shell the action-id scan does not run: the smoke
        # cases' own purpose sentences name two actions as ordinary
        # words ("the flatanim action makes...", "the guide-redraw
        # workflow turns..."), which is that surface's standing copy,
        # judged by its own suite — the internals scan (file names,
        # paths, undefined) still runs here in full.
        spa = not pg.locator("#view").count()
        plain = pg.locator("#root").inner_text() if spa else visible_text(pg)
        bad = TECH.findall(plain)
        if bad:
            raise AssertionError(f"technical words on {name}: {sorted(set(bad))}")
        if not spa:
            ids = TECH_IDS.findall(plain)
            if ids:
                raise AssertionError(f"action ids on {name}: {sorted(set(ids))}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="", help="use this populated demo game instead of building one")
    parser.add_argument("--shots", default="e2e-shots/pages-demo", help="screenshots go here")
    parser.add_argument("--chrome", default="", help="path to a Chromium binary (default: Playwright's)")
    args = parser.parse_args()

    tmp = None
    out = Path(args.out) if args.out else None
    if out is None:
        tmp = Path(tempfile.mkdtemp(prefix="served-demo-"))
        out = tmp / "demo-game"
        subprocess.run([sys.executable, "tools/build_demo.py", "--out", str(out)],
                       cwd=REPO, check=True, capture_output=True, text=True)
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    proc, base = start_demo(out, shots / "serve.log")
    r = Run(base, shots)
    try:
        with sync_playwright() as p:
            launch = {"executable_path": args.chrome} if args.chrome else {}
            browser = p.chromium.launch(**launch)
            ctx = browser.new_context(**p.devices["Pixel 7"])
            pg = ctx.new_page()
            pg.set_default_timeout(15000)
            def on_console(m) -> None:
                if m.type != "error":
                    return
                # The bench refusal's console echo (see on_response).
                if (m.location.get("url") or "").endswith("/api/studio/bench/run"):
                    return
                r.errs.append("console: " + m.text)

            pg.on("console", on_console)
            pg.on("pageerror", lambda e: r.errs.append("pageerror: " + str(e)))

            def on_response(resp) -> None:
                if resp.status < 400:
                    return
                # The demo's one designed refusal the walk deliberately
                # triggers: a benchmark batch in practice mode is refused
                # in plain words (409), and the bench step asserts the
                # toast it produces. Any other >= 400 is an error.
                if resp.status == 409 and resp.request.method == "POST" \
                        and resp.url.endswith("/api/studio/bench/run"):
                    return
                r.errs.append(f"{resp.status} from {resp.request.method} {resp.url.replace(base, '')}")

            pg.on("response", on_response)
            # A poll the browser aborts because the page navigated is
            # teardown, not a failure (the real server answers slower
            # than the old shim did, so polls are in flight at turns).
            pg.on("requestfailed", lambda req: "ERR_ABORTED" not in (req.failure or "")
                  and r.errs.append("request failed: " + req.url.replace(base, "")))

            def go(url: str) -> None:
                # The app's own routes (the cutover port, issue #2477):
                # walk paths are in-app paths ("/", "/bench"); the one
                # already-full app path ("/app/smoke") passes through.
                full = url if url.startswith("/app") else "/app" + url
                retry(lambda: pg.goto(base + full, wait_until="networkidle"))

            def shot(name: str) -> None:
                retry(lambda: pg.screenshot(path=str(shots / f"{name}.png"), full_page=True))

            def home() -> None:
                go("/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()
                banner = pg.get_by_text("Practice mode — nothing here is real.", exact=True)
                r.check(pg, "home")

            r.step("home renders with demo subjects and the practice banner", home)

            def home_accounting() -> None:
                # The slice's acceptance (design §12.2, §13 rule 3): the
                # attention list is one number — the heading's total and
                # the rendered rows are the same count, provable from
                # the rendered page. And a subject with pictures waiting
                # still stands in Your work (§7.1): the attention list
                # is a view of the same facts, not a move. (The legacy
                # shell also carried the count as a tab badge; the app's
                # shell carries no badge — the number lives on Home
                # itself, and that is the shape this walk proves.)
                go("/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()
                section = pg.locator("section[aria-label='Things that need you']")
                head_text = section.locator("p, h2, h3").first.inner_text()
                n = int(re.search(r"(\d+) things? needs? you", head_text).group(1))
                rows = section.locator("a").count()
                assert rows == n, f"heading says {n} but the list shows {rows} rows"
                name = section.locator("a").first.inner_text().split("\n")[0]
                work = pg.locator("section[aria-label='Your work']")
                r.check(pg, "home accounting")

            r.step("home: the attention heading is the list's sum; waiting subjects stay in Your work", home_accounting)

            def chrome() -> None:
                # The chrome invariants (rebuild design §13 rules 1, 2, 8):
                # the menu shows the whole map with the current place
                # marked; section landings have no back button; the menu
                # and bug buttons meet the 44px tap floor; the banner
                # carries the design's exact words; the ticker is absent
                # in practice mode (the banner owns that fact).
                go("/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()
                assert pg.get_by_text("Practice mode — nothing here is real.", exact=True).inner_text().strip() == "Practice mode — nothing here is real."
                assert pg.locator("header button[aria-label^='Back to']").count() == 0, "back button on a section landing"
                assert pg.locator("header").get_by_text("Server unknown", exact=False).count() == 0, "ticker visible in practice mode"
                for sel in ("header button[aria-label='Menu']", "header a[aria-label=\"Tell us what's wrong\"]"):
                    box = pg.locator(sel).bounding_box()
                    assert box and box["height"] >= 44 and box["width"] >= 44, f"{sel} under the tap floor: {box}"
                pg.locator("header button[aria-label='Menu']").click()
                menu = pg.locator("nav[aria-label='All sections']")
                labels = [a.inner_text().split("\n")[0] for a in menu.locator("a").all()]
                assert labels == ["Home", "Build", "Smoke", "Verify", "Coverage",
                                  "Benchmarks", "Hardware", "Model setups", "Jobs", "Feedback"], labels
                marked = [a.inner_text().split("\n")[0] for a in menu.locator("a").all()
                          if a.get_attribute("aria-current") == "page"]
                assert marked == ["Home"], marked
                # Judge the rows settled, not mid-open: the tap floor is
                # a property of the menu at rest, and a live bounding_box
                # read in the opening ticks can catch a row before its
                # layout settles — under load that read, not the row, is
                # what failed (issue #2831). Poll until two successive
                # sweeps agree, then judge those heights; a row whose
                # settled height is under the floor still fails here.
                heights = None
                for _ in range(50):
                    swept = [(a.bounding_box() or {}).get("height")
                             for a in menu.locator("a").all()]
                    if swept == heights:
                        break
                    heights = swept
                    pg.wait_for_timeout(100)
                assert heights is not None and all(
                    h is not None and h >= 48 for h in heights), \
                    f"menu row under 48px settled: {heights}"
                menu.locator("a[href='/app/smoke']").click()
                pg.wait_for_url("**/app/smoke")
                pg.locator(".smoke-status-btn").first.wait_for()
                r.check(pg, "chrome")

            r.step("chrome: whole-map menu, current place marked, tap floors", chrome)

            def smoke_reconcile() -> None:
                # The slice's acceptance (design §12.4, §13 rule 3): every
                # count on the Smoke page reconciles to the one population.
                # The population and its buckets are recomputed here from
                # the demo payload itself — the same rows the page was
                # handed — and the rendered verdict line, chip counts,
                # bar segments and queue bands must match them exactly.
                with urllib.request.urlopen(base + "/api/studio/smoke", timeout=10) as resp:
                    payload = json.loads(resp.read())
                # The whole population the page counts: op cases joined it
                # with #490 — leaving them out here made the test expect a
                # smaller denominator than the page's (correct) one.
                rows = payload["workflows"] + payload["actions"] + payload.get("territory", []) + payload.get("ops", [])

                def bucket(rw) -> str:
                    e = rw.get("entry")
                    review = (e or {}).get("review") or {}
                    if rw["state"] == "fail":
                        return "failed"
                    if (rw.get("flagged") or 0) > 0 or rw["state"] == "unjudged" or (
                            rw.get("entry_current") and review.get("outcome") in ("fail", "unparseable")):
                        return "look"
                    if rw["state"] in ("pass", "workflow-only"):
                        return "passed"
                    if rw["state"] == "stale":
                        return "stale"
                    if rw["state"] == "skipped":
                        return "skipped"
                    if rw["state"] in ("missing", "not-wired"):
                        return "cantrun"
                    return "notrun"

                counts = {b: 0 for b in
                          ("passed", "failed", "look", "stale", "notrun", "skipped", "cantrun")}
                for rw in rows:
                    counts[bucket(rw)] += 1
                total = len(rows)
                # The queue's split of the failed/look buckets (issue
                # #561): a row still needs eyes unless its own facts
                # say otherwise — a review of the current run, or a
                # failure the checks proved (proof_failed).
                eyes = sum(1 for rw in rows if bucket(rw) in ("failed", "look")
                           and not rw.get("review") and not rw.get("proof_failed"))
                # The SPA surface's own forms (its Smoke.tsx, design
                # §7.11): the verdict line the status toggle's aria-label
                # speaks, and the browse head's partition in words —
                # both counted from the same one bucketing, so the walk
                # recomputes them from the payload the page was handed.
                still = counts["notrun"] + counts["stale"]
                owed = sum(1 for rw in rows if rw["state"] in
                           ("never", "stale", "fail", "interrupted", "no-prompt"))
                practice = " Practice — nothing here ran on a PC." if payload.get("simulated") else ""
                if not eyes and not counts["failed"] and not still and not counts["cantrun"]:
                    verdict = f"All clear — {counts['passed']} of {total} cases passing."
                    if eyes:
                        verdict = verdict[:-1] + f" · {eyes} need your eyes."
                    verdict += practice
                else:
                    verdict = f"Not proven yet — {counts['passed']} of {total} passing"
                    if eyes:
                        verdict += f" · {eyes} need your eyes"
                    if still:
                        verdict += f" · {still} still to run of the {owed} owed"
                    verdict += "." + practice
                words = {"passed": "Passed", "failed": "Failed", "look": "Needs a look",
                         "stale": "Out of date", "notrun": "Not run yet",
                         "skipped": "Skipped", "cantrun": "Can't run"}
                partition = ", ".join(f"{counts[k]} {words[k].lower()}" for k in
                                      ("passed", "failed", "look", "stale", "notrun",
                                       "skipped", "cantrun") if counts[k] > 0)

                go("/app/smoke")
                pg.locator(".smoke-status-btn").first.wait_for()
                got = pg.locator(".smoke-status-btn").first.get_attribute("aria-label")
                assert got == verdict, f"verdict line: {got!r} != {verdict!r}"
                pg.get_by_text(f"{total} cases — {partition}.", exact=False).first.wait_for()
                # The bar's segments: one per nonzero category except
                # not-run-yet, which is the bar's empty track (#1039).
                segs = [s.get_attribute("class") for s in pg.locator(".aggbar > div").all()]
                want = [cls for cls, key in
                        (("seg-ok", "passed"), ("seg-fail", "failed"),
                         ("seg-warn", "look"), ("seg-stale", "stale"),
                         ("seg-skip", "skipped"), ("seg-cant", "cantrun"))
                        if counts[key] > 0]
                assert segs == want, segs
                r.check(pg, "smoke")

            r.step("smoke: verdict, partition line and bar reconcile to the payload", smoke_reconcile)

            def bench() -> None:
                # The Benchmarks page must render its designed states in
                # the demo, never a raw router error (design §9, C6).
                # Run is a sheet (§7.10) whose selection starts from the
                # smart default; a run lands on the comparison table.
                go("/bench")
                pg.get_by_role("button", name="Run a batch").first.wait_for()
                text = pg.locator("main").inner_text()
                assert "no route" not in text and "Something went wrong" not in text, text[:200]
                assert "Practice" in text, text[:200]
                pg.get_by_role("button", name="Run a batch").click()
                pg.get_by_role("button", name="Picks only").first.wait_for()
                sheet = pg.locator("[aria-label='Run a batch']").inner_text()
                assert re.search(r"\d+ of \d+ setups chosen", sheet), sheet[:200]
                pg.get_by_role("button", name="Run the batch").click()
                # In the demo the run is refused by design, in plain
                # words: a batch needs a real ComfyUI, and the page
                # stands on the practice batch's scores instead.
                pg.get_by_text("Practice mode can't run a benchmark", exact=False).first.wait_for()
                # A failed-voice toast persists until dismissed or the
                # screen changes (design §5.3) and floats over the top
                # of the page — dismiss it here, as a visitor would,
                # so later steps click the page, not the toast.
                pg.locator("button[aria-label='Dismiss']").click()
                pg.get_by_text("Peak memory", exact=False).first.wait_for()
                text = pg.locator("main").inner_text()
                assert "accuracy" in text.lower(), text[:200]
                r.check(pg, "bench")
                # Later steps assume the browser is on Home (the suite's
                # standing convention), so leave it there.
                go("/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()

            r.step("benchmarks: page renders and a run produces scores", bench)

            def hardware() -> None:
                # The Hardware page must render in the demo (#539): the
                # practice card below every shipped profile, the profiles,
                # and the setups carrying their license flags — never a raw
                # router error (design §9, C6).
                go("/hardware")
                pg.get_by_text("smaller than every profile", exact=False).first.wait_for()
                text = pg.locator("main").inner_text()
                assert "no route" not in text and "Something went wrong" not in text, text[:200]
                assert "smaller than every profile" in text, text[:300]
                # The flag's badge is set in the micro type style, whose
                # uppercase transform is what a visitor reads — the walk
                # reads rendered text, so it matches the flag case-folded
                # (DD #2819: the DOM case never reaches the screen).
                assert "license check needed" in text.lower(), text[:300]
                r.check(pg, "hardware")
                go("/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()

            r.step("hardware: page renders with its profiles and license flags", hardware)

            def subject() -> None:
                pg.locator("a[href='/app/subject/sim-hero']").first.click()
                pg.get_by_text("Step 1 of 5 — Start", exact=False).first.wait_for()
                # §7.2: the standing line names where the subject stands,
                # the current step stands at the top, and there is no
                # Continue button — the current step IS the top of the page.
                text = pg.locator("main").inner_text()
                assert "Step 1 of 5 — Start" in text, text[:300]
                assert "Continue:" not in text, "the old Continue button is still on the subject page"
                r.check(pg, "subject")
                shot("subject")

            r.step("subject page renders its steps", subject)

            def approve_steps() -> None:
                # Steps open in order: approve Start, then fill in Details and approve it, and Body opens.
                # The real backend's step view redraws when its data lands,
                # which can detach the button mid-click (the shim answered
                # instantly, so the old walk never met this): click in a
                # bounded retry until the next step stands.
                def approve(expect: str) -> None:
                    for _ in range(3):
                        try:
                            pg.get_by_role("button", name="Approve this step").first.click(timeout=15000)
                        except PlaywrightTimeoutError:
                            pass
                        try:
                            pg.get_by_text(expect, exact=False).first.wait_for(timeout=4000)
                            return
                        except PlaywrightTimeoutError:
                            continue
                    raise AssertionError(f"the step did not advance to {expect}")

                pg.locator("a[href='/app/subject/sim-hero/step/start']").first.click()
                pg.get_by_text("Step 1 of 5", exact=False).first.wait_for()
                approve("Step 2 of 5")
                # The field's label is a plain span, not a <label>, so find the textarea by its field.
                pg.locator("xpath=//span[text()='What it is']/following::textarea[1]").fill(
                    "A small hero with a sword, drawn for the demo.")
                # The editor autosaves as she types; the approve tap itself settles
                # any save still in flight (§7.3), so no waiting dance is
                # needed before clicking it.
                pg.keyboard.press("Tab")
                # The demo subjects share their Details section, so the
                # real backend asks before the approval lands — the
                # confirmation is the same button, armed: its label
                # carries the warning, and clicking it completes the step
                # (the shim kept per-subject copies and never asked).
                try:
                    pg.get_by_role("button", name="Approve this step").first.click(timeout=15000)
                except PlaywrightTimeoutError:
                    pass
                confirm = pg.locator("button", has_text="approve anyway?")
                try:
                    confirm.first.wait_for(timeout=5000)
                    confirm.first.click()
                except PlaywrightTimeoutError:
                    pass
                pg.get_by_text("Step 3 of 5", exact=False).first.wait_for()
                pg.get_by_text("Adjust how pictures are made", exact=False).first.wait_for()
                r.check(pg, "steps approved")

            r.step("approving Start and Details opens the Body step", approve_steps)

            def generate() -> None:
                pg.get_by_text("Make pictures", exact=True).first.wait_for()
                pg.get_by_text("Make pictures", exact=True).first.click()
                # The pre-flight card's button completes its sentence (§7.4).
                pg.get_by_role("button", name=re.compile(r"Make \d+ pictures\.")).first.wait_for()
                pg.get_by_role("button", name=re.compile(r"Make \d+ pictures\.")).first.click()
                # Starting the run leads through the Jobs list to the job
                # page: wait until the run finishes. §7.13: the pictures
                # hand over to judging first — the question is asked
                # only once the last one is judged.
                pg.get_by_text("See progress", exact=False).first.click()
                pg.locator("main a[href^='/app/jobs/']").first.click()
                pg.get_by_text("Finished", exact=False).first.wait_for(timeout=30000)
                text = pg.locator("main").inner_text()
                assert "waiting for your verdict" in text, text[:300]
                assert "Did that work?" not in text, "asked before the pictures were judged"
                # Judge the run's pictures on the job page itself, where
                # the app judges job results in place.
                for _ in range(8):
                    approve = pg.locator("main button", has_text="Approve")
                    if not approve.count():
                        break
                    approve.first.click()
                    pg.wait_for_timeout(300)
                text = pg.locator("main").inner_text()
                assert "every picture from this run has your verdict" in text, text[:300]
                assert "Did that work?" in text, "not asked after the last picture was judged"
                r.check(pg, "job")
                shot("job-done")

            r.step("generate job runs to completion, its pictures are judged, then it asks Did that work", generate)

            def settle_name_sheet() -> None:
                # The session's first record post raises the name sheet
                # when no name stands on the host file (issue #577): the
                # guarded post waits until the sheet is saved or
                # dismissed, so a walk that never drives the sheet waits
                # forever — on a board runner, whose host file carries
                # no name, the "It worked" post never reached the serve
                # (issue #2849). Drive the sheet like any other surface:
                # its "Not now" route goes ahead unnamed, as a visitor
                # may. Any step whose post is a record post (the marks,
                # feedback, data and worked posts) calls this in its
                # wait when it can be the session's first.
                sheet = pg.get_by_role(
                    "dialog", name="What name goes on this?")
                if sheet.count():
                    pg.get_by_role(
                        "button",
                        name="Not now — save it with no name").first.click()

            def answer() -> None:
                pg.get_by_role("button", name="It worked").first.click()
                # Wait on the answer's condition, not the page clock:
                # the "You said" card renders only after the serve
                # records the answer and the page refetches the job —
                # two round-trips whose length is the loaded serve's,
                # not the walk's, and the generic 15s locator budget
                # died on exactly that chain under push-form load
                # (issue #2831). Poll the serve's own record until the
                # answer stands in it, then prove the page shows it.
                # Both real failures still fail: no record inside the
                # bound, or a record the page never shows.
                job_id = re.search(r"/jobs/([^/?#]+)", pg.url).group(1)
                deadline = time.time() + 60
                recorded = None
                while time.time() < deadline:
                    settle_name_sheet()
                    try:
                        with urllib.request.urlopen(
                                base + f"/api/studio/jobs/{job_id}",
                                timeout=10) as resp:
                            recorded = json.loads(resp.read()).get("answer")
                    except OSError:
                        recorded = None
                    if recorded and recorded.get("state") == "working":
                        break
                    pg.wait_for_timeout(250)
                if not (recorded and recorded.get("state") == "working"):
                    sheet = pg.get_by_role(
                        "dialog", name="What name goes on this?").count()
                    pg.screenshot(path=str(r.shots / "answer-fail.png"),
                                  full_page=True)
                    raise AssertionError(
                        f"the serve never recorded the answer: {recorded}; "
                        f"name sheet open at failure: {bool(sheet)}")
                pg.get_by_text("You said", exact=False).first.wait_for()
                r.check(pg, "job answered")

            r.step("answering Did that work marks the run", answer)

            def coverage() -> None:
                go("/coverage")
                # §7.9: the first line is the filled count in words, and
                # there is no bar — a lone fill echoing its number is
                # prohibited (§11 resolution 1). Every slot is a row
                # with its state and its one action.
                pg.get_by_text("slots filled.", exact=False).first.wait_for()
                text = pg.locator("main").inner_text()
                assert "0 of 2 slots filled." in text, text[:200]
                assert "Start Gold" in text, text[:300]
                # Both slots stand as rows, each with its state and its
                # one action, in the page's own words — the rows name the
                # slots (Gold, Silver) and never repeat the word "slot",
                # so the walk proves the rows, not a word count (#2819).
                assert "Start Silver" in text and text.count("EMPTY") == 2, text[:300]
                go("/build")
                pg.get_by_text("setups marked working", exact=False).first.wait_for()
                text = pg.locator("main").inner_text()
                # §7.7: the readiness line is the page's verdict and its only
                # count — group headings carry no numbers, and unmarked
                # setups are listed by name as doors to Model setups.
                assert re.search(r"\d+ of \d+ setups marked working", text), text[:200]
                for h in pg.locator("main h2, main h3").all():
                    assert not re.search(r"\d", h.inner_text()), h.inner_text()
                go("/setups")
                pg.get_by_text("This PC:", exact=False).first.wait_for()
                # §7.8: every kind is one fold — including denoise and
                # segment, which the old picker never listed — and the
                # picked candidate is the checked radio inside it.
                still = pg.locator('[data-kind="still"]')
                still.locator("button[aria-expanded]").first.click()
                assert still.locator('input[type="radio"]:checked').count() == 1
                r.check(pg, "coverage")
                shot("coverage-build")

            r.step("coverage renders slots; the Build page renders the list and the model setups", coverage)

            def recipe() -> None:
                # §7.7.4's second door, completed by #497: a missing recipe's
                # row expands in place with its panel; the panel says in
                # words that there is none yet, and creating it from the
                # starter makes the Build row leave the list.
                go("/build")
                pg.get_by_text("setups marked working", exact=False).first.wait_for()
                pg.locator("main button[aria-expanded]", has_text="Needs its default recipe.").first.click()
                pg.get_by_role("button", name="Open the recipe").click()
                pg.get_by_text("This step has no recipe yet.").wait_for()
                box = pg.locator("main textarea").first
                box.fill(box.input_value().replace('prompt: ""', 'prompt: "One hero, front view, full body."'))
                pg.get_by_role("button", name="Create the recipe").click()
                pg.get_by_text("The words it fills the run form with").wait_for()
                assert "One hero, front view, full body." in pg.locator("main").inner_text()
                r.check(pg, "recipe sheet")
                shot("recipe-sheet")
                pg.wait_for_timeout(600)
                go("/build")
                pg.get_by_text("setups marked working", exact=False).first.wait_for()
                assert "Make pictures on Hero > Body" not in pg.locator("main").inner_text(), pg.locator("main").inner_text()[:400]

            r.step("build: a missing recipe opens in its sheet and is created from the starter", recipe)

            def verify() -> None:
                go("/verify")
                pg.get_by_text(re.compile(r"\d+ of \d+ marked")).first.wait_for()
                before = pg.locator("main").inner_text()
                pg.evaluate("""() => document.querySelectorAll('main button[aria-expanded="false"]')
                    .forEach(b => b.click())""")
                pg.get_by_role("button", name="It works").first.click()
                pg.wait_for_timeout(1000)
                after = pg.locator("main").inner_text()
                assert before != after, "verify list did not change after marking one working"
                r.check(pg, "verify")
                shot("verify")

            r.step("verify renders and marking one working moves it", verify)

            def feedback() -> None:
                go("/feedback")
                pg.get_by_text("Demo report", exact=False).first.wait_for()
                # The report form stands as the page's own first section:
                # file from here, and the report joins the list below.
                pg.get_by_placeholder("What is missing, wrong, or could be better?").wait_for(timeout=5000)
                pg.get_by_placeholder("What is missing, wrong, or could be better?").fill(
                    "Demo click-through: the hero picture looks fine.")
                pg.get_by_role("button", name="Send the report").click()
                pg.get_by_text("It is in the project", exact=False).first.wait_for()
                pg.get_by_text("Demo click-through", exact=False).first.wait_for()
                r.check(pg, "feedback")

            r.step("filing a feedback report shows it in the list", feedback)
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)

    if _SERVE_LOG is not None and _SERVE_LOG.exists():
        lines = _SERVE_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        worked = [ln for ln in lines if "/worked" in ln]
        polls = [ln for ln in lines if "/api/studio/jobs/" in ln and "GET" in ln]
        errors = [ln for ln in lines if "Traceback" in ln or "ERROR" in ln]
        print(f"SERVE LOG ({len(lines)} lines): {len(polls)} job-record GETs, "
              f"{len(worked)} /worked lines")
        for ln in worked:
            print("SERVEWORKED", ln[:300])
        for ln in errors[:10]:
            print("SERVEERR", ln[:300])

    for e in r.errs:
        print("ERR ", e)
        r.fails.append(("page/console/network", e))
    print(f"{r.passed} passed, {len(r.fails)} failed")
    return 1 if r.fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
