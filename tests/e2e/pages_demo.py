#!/usr/bin/env python3
"""Click-through of the GitHub Pages demo build (Playwright, Pixel 7).

    python tests/e2e/pages_demo.py [--out DIR] [--shots DIR] [--chrome PATH]

Builds the demo into a temp dir (or --out), serves it over plain HTTP, and
walks it in the browser: Home, a subject, a Generate job to completion,
Coverage, Verify (mark one working), and filing a feedback report. Fails on
page errors, console errors, failed requests, technical words on screen, or
a step that does not finish. Nothing here touches the real studio: the demo
is a static build with a JS shim answering the API.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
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

# Words that mean a screen leaked internals. Hidden "Details" panels are left out on purpose.
TECH = re.compile(r"\.png\b|\.glb\b|\.json\b|\bwip/|\bhard\b|\bsoft\b|\bnot_wired\b|\bundefined\b|\bnull\b|\[object|[{}]")

# The same action-id net as e2e.py: ids must reach screens as their labels.
# Ids that are also ordinary words in the studio's own copy stay out — a
# leaked list still trips on the ids around them.
from depthdriver.core import catalog, chain  # noqa: E402

_PLAIN_ID_WORDS = {"body", "edit", "export", "frame", "generate", "icon", "mesh", "outline", "pixel", "preview",
                   "proportion", "reference", "review", "rig", "sheet", "smooth", "sound", "tile", "tune", "variant", "wang"}
_ID_WORDS = sorted((set(catalog.actions()) | set(chain.kinds())) - _PLAIN_ID_WORDS)
TECH_IDS = re.compile(r"\b(" + "|".join(re.escape(w) for w in _ID_WORDS) + r")\b")


def retry(fn, *, attempts=3):
    """Run fn, retrying transient Playwright timeouts on capture or navigation."""
    for attempt in range(attempts):
        try:
            return fn()
        except PlaywrightTimeoutError:
            if attempt == attempts - 1:
                raise


def serve(out: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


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
        # The pruned clone is attached off-screen before its innerText is
        # read: a detached clone has no layout, so its innerText glues
        # block neighbours together and \\b-bounded tech words (null,
        # .png at an edge) slip past the scan (#529).
        plain = pg.evaluate("""() => { const src = document.querySelector('#view');
            const v = src.cloneNode(true);
            v.querySelectorAll('details.details, details.card.details').forEach(d => d.remove());
            v.style.cssText = 'position:absolute; left:-99999px; top:0; opacity:0; pointer-events:none; width:' + src.clientWidth + 'px;';
            document.body.appendChild(v);
            const t = v.innerText;
            v.remove();
            const s = document.querySelector('#sheet'); return [t, s.hidden ? '' : s.innerText, document.querySelector('#title').innerText].join('\\n'); }""")
        bad = TECH.findall(plain)
        if bad:
            raise AssertionError(f"technical words on {name}: {sorted(set(bad))}")
        ids = TECH_IDS.findall(plain)
        if ids:
            raise AssertionError(f"action ids on {name}: {sorted(set(ids))}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="", help="use this demo build instead of building one")
    parser.add_argument("--shots", default="e2e-shots/pages-demo", help="screenshots go here")
    parser.add_argument("--chrome", default="", help="path to a Chromium binary (default: Playwright's)")
    args = parser.parse_args()

    tmp = None
    out = Path(args.out) if args.out else None
    if out is None:
        tmp = Path(tempfile.mkdtemp(prefix="pages-demo-"))
        out = tmp / "demo"
        subprocess.run([sys.executable, "tools/build_pages_demo.py", "--out", str(out)],
                       cwd=REPO, check=True, capture_output=True, text=True)
    server, base = serve(out)
    shots = Path(args.shots)
    r = Run(base, shots)
    try:
        with sync_playwright() as p:
            launch = {"executable_path": args.chrome} if args.chrome else {}
            browser = p.chromium.launch(**launch)
            ctx = browser.new_context(**p.devices["Pixel 7"])
            pg = ctx.new_page()
            pg.set_default_timeout(15000)
            pg.on("console", lambda m: m.type == "error" and r.errs.append("console: " + m.text))
            pg.on("pageerror", lambda e: r.errs.append("pageerror: " + str(e)))
            pg.on("response", lambda resp: resp.status >= 400 and r.errs.append(
                f"{resp.status} from {resp.request.method} {resp.url.replace(base, '')}"))
            pg.on("requestfailed", lambda req: r.errs.append("request failed: " + req.url.replace(base, "")))

            def go(url: str) -> None:
                retry(lambda: pg.goto(base + url, wait_until="networkidle"))

            def shot(name: str) -> None:
                retry(lambda: pg.screenshot(path=str(shots / f"{name}.png"), full_page=True))

            def home() -> None:
                go("/#/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()
                assert pg.locator("#sim-banner").is_visible(), "practice banner hidden"
                assert "Practice mode" in pg.locator("#sim-banner").inner_text()
                r.check(pg, "home")

            r.step("home renders with demo subjects and the practice banner", home)

            def home_accounting() -> None:
                # The slice's acceptance (design §12.2, §13 rule 3): the
                # Home tab badge is the attention list's sum — the heading's
                # total, the rendered rows, and the badge are one number,
                # provable from the rendered page. And a subject with
                # pictures waiting still stands in Your work (§7.1): the
                # attention list is a view of the same facts, not a move.
                go("/#/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()
                head = pg.locator(".attn-head")
                assert head.count() == 1, "attention heading missing"
                n = int(head.inner_text().split(" ")[0])
                rows = pg.locator(".attn-row").count()
                assert rows == n, f"heading says {n} but the list shows {rows} rows"
                pg.wait_for_function(
                    "(n) => { const b = document.getElementById('tab-pending');"
                    " return (b.hidden ? 0 : parseInt(b.textContent)) === n; }",
                    arg=n, timeout=8000)
                name = pg.locator(".attn-row b").first.inner_text()
                assert pg.locator(".subject-card", has_text=name).count(), \
                    f"{name} waits for OK but is missing from Your work"
                r.check(pg, "home accounting")

            r.step("home: the tab badge is the attention list's sum; waiting subjects stay in Your work", home_accounting)

            def chrome() -> None:
                # The chrome invariants (rebuild design §13 rules 1, 2, 8):
                # the menu shows the whole map with the current place
                # marked; section landings have no back button; the menu
                # and bug buttons meet the 44px tap floor; the banner
                # carries the design's exact words; the ticker is absent
                # in practice mode (the banner owns that fact).
                go("/#/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()
                assert pg.locator("#sim-banner").inner_text().strip() == "Practice mode — nothing here is real."
                assert not pg.locator("#back").is_visible(), "back button on a section landing"
                assert not pg.locator("#comfy-ticker").is_visible(), "ticker visible in practice mode"
                for sel in ("#menu-btn", "#feedback-btn"):
                    box = pg.locator(sel).bounding_box()
                    assert box and box["height"] >= 44 and box["width"] >= 44, f"{sel} under the tap floor: {box}"
                pg.locator("#menu-btn").click()
                labels = [a.inner_text().split("\n")[0] for a in pg.locator("#menu a").all()]
                assert labels == ["Home", "Build", "Smoke", "Verify", "Coverage",
                                  "Benchmarks", "Hardware", "Model setups", "Jobs", "Feedback"], labels
                marked = [a.inner_text().split("\n")[0] for a in pg.locator("#menu a").all()
                          if "on" in (a.get_attribute("class") or "")]
                assert marked == ["Home"], marked
                for a in pg.locator("#menu a").all():
                    assert a.bounding_box()["height"] >= 48, "menu row under 48px"
                pg.locator("#menu a[data-menu='smoke']").click()
                pg.locator(".smoke-verdict").first.wait_for()
                assert "on" in (pg.locator(".tabs a[data-tab='smoke']").get_attribute("class") or "")
                pg.locator("#menu-btn").click()
                marked = [a.inner_text().split("\n")[0] for a in pg.locator("#menu a").all()
                          if "on" in (a.get_attribute("class") or "")]
                assert marked == ["Smoke"], marked
                pg.keyboard.press("Escape")
                r.check(pg, "chrome")

            r.step("chrome: whole-map menu, current place marked, tap floors", chrome)

            def smoke_reconcile() -> None:
                # The slice's acceptance (design §12.4, §13 rule 3): every
                # count on the Smoke page reconciles to the one population.
                # The population and its buckets are recomputed here from
                # the demo payload itself — the same rows the page was
                # handed — and the rendered verdict line, chip counts,
                # bar segments and queue bands must match them exactly.
                payload = json.loads((out / "demo-data.json").read_text())["smoke"]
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
                # failure the checks proved (proof_failed). Those rows
                # stand in the Reviewed pool instead.
                eyes = sum(1 for rw in rows if bucket(rw) in ("failed", "look")
                           and not rw.get("review") and not rw.get("proof_failed"))
                reviewed = sum(1 for rw in rows if bucket(rw) in ("failed", "look")
                               and (rw.get("review") or rw.get("proof_failed")))
                # The verdict's clauses are all partition counts (issue
                # #581): passing, the queue's split, still to run (not
                # run yet + out of date), and the declared resting
                # states — so they add back to the total.
                still = counts["notrun"] + counts["stale"]
                if not eyes and not counts["failed"] and not still and not counts["cantrun"]:
                    verdict = f"All clear — {counts['passed']} of {total} cases passing."
                    if counts["skipped"]:
                        verdict += f" {counts['skipped']} skipped."
                else:
                    parts = [f"{counts['passed']} of {total} passing"]
                    if eyes:
                        parts.append(f"{eyes} need your eyes")
                    if reviewed:
                        parts.append(f"{reviewed} reviewed")
                    if still:
                        parts.append(f"{still} still to run")
                    if counts["skipped"]:
                        parts.append(f"{counts['skipped']} skipped")
                    if counts["cantrun"]:
                        parts.append(f"{counts['cantrun']} can't run")
                    verdict = "Not proven yet — " + " · ".join(parts) + "."
                if payload.get("simulated"):
                    verdict += " Practice — nothing here ran on a PC."

                go("/#/smoke")
                pg.locator(".smoke-verdict").first.wait_for()
                got = pg.locator(".smoke-verdict").inner_text().strip()
                assert got == verdict, f"verdict line: {got!r} != {verdict!r}"
                # The fields beneath the bar start hidden (issue #581);
                # the bar is their tap target.
                assert pg.locator(".smoke-fields").is_hidden(), "the header fields start on show"
                pg.locator("button.smoke-bar").click()
                assert pg.locator(".smoke-fields").is_visible(), "tapping the bar did not open the fields"
                # The chips are the partition's toggles plus the two
                # select actions, Completed and Everything, whose counts
                # are their sets' sizes — sums of the same partition —
                # and the Queued figure (issue #604): not a toggle, the
                # still-to-run subset (not run yet + out of date)
                # counted from the same buckets, standing in the row at
                # every count, zero included.
                chips = {c.inner_text().rsplit(" · ", 1)[0]: int(c.inner_text().rsplit(" · ", 1)[1])
                         for c in pg.locator(".smoke-filters .chip").all()}
                assert chips == {"Passed": counts["passed"], "Failed": counts["failed"],
                                 "Needs a look": counts["look"], "Out of date": counts["stale"],
                                 "Not run yet": counts["notrun"], "Skipped": counts["skipped"],
                                 "Can't run": counts["cantrun"], "Queued": still,
                                 "Completed": counts["passed"] + counts["failed"]
                                 + counts["look"] + counts["stale"],
                                 "Everything": total}, chips
                assert pg.locator(".smoke-filters button", has_text="Queued").count() == 0, \
                    "Queued is a toggle in the demo — it is a figure, not a category"
                segs = [(s.get_attribute("class"), float((s.get_attribute("style") or "width: 0%")
                                                         .split(":")[1].strip().rstrip("%;")))
                        for s in pg.locator(".aggbar > div").all()]
                # The bar's coloured segments (design §3, issue #1039):
                # the not-run-yet share is the empty track, no segment.
                want = [(cls, 100.0 * n / total) for cls, n in
                        (("seg-ok", counts["passed"]), ("seg-fail", counts["failed"]),
                         ("seg-warn", counts["look"]), ("seg-stale", counts["stale"]),
                         ("seg-skip", counts["skipped"]),
                         ("seg-cant", counts["cantrun"])) if n > 0]
                assert [c for c, _ in segs] == [c for c, _ in want], segs
                assert all(abs(w - ew) < 0.6 for (_, w), (_, ew) in zip(segs, want)), segs
                # The landing is the review queue: only the bands with
                # cases in them stand (Reviewed, Out of date).
                bands = {b.locator(":scope > summary").inner_text(): b
                         for b in pg.locator("details.smoke-band").all()}
                if eyes:
                    # What needs eyes is not a band any more (issue
                    # #582): it is the review mode's entry card, whose
                    # heading carries the same count the verdict names.
                    entry = pg.locator(".smoke-review-entry")
                    assert entry.count() == 1, "the review entry is missing"
                    assert f"Needs your eyes · {eyes} case" in entry.inner_text(), \
                        entry.inner_text()
                else:
                    assert pg.locator(".smoke-review-entry").count() == 0, \
                        "the review entry stands with nothing to review"
                if reviewed:
                    assert any(t.startswith("Reviewed") for t in bands), bands.keys()
                if counts["stale"]:
                    assert any(t.startswith("Out of date") for t in bands), bands.keys()
                # Everything else is not a band on the landing any
                # more (issue #584): it is the browse view, behind a
                # category selection — no band carries its name here.
                assert not any(t.startswith("Everything else") for t in bands), \
                    bands.keys()
                r.check(pg, "smoke")

            r.step("smoke: verdict, chips, bar and bands reconcile to the payload", smoke_reconcile)

            def bench() -> None:
                # The Benchmarks page must render its designed states in
                # the demo, never a raw router error (design §9, C6).
                # Run is a sheet (§7.10) whose selection starts from the
                # smart default; a run lands on the comparison table.
                go("/#/bench")
                pg.get_by_role("button", name="Run a batch").first.wait_for()
                text = pg.locator("#view").inner_text()
                assert "no route" not in text and "Something went wrong" not in text, text[:200]
                assert "Practice" in text, text[:200]
                pg.get_by_role("button", name="Run a batch").click()
                pg.get_by_role("button", name="Picks only").first.wait_for()
                sheet = pg.locator("#sheet").inner_text()
                assert re.search(r"\d+ of \d+ setups chosen", sheet), sheet[:200]
                pg.get_by_role("button", name="Run the batch").click()
                pg.get_by_text("Peak memory", exact=False).first.wait_for()
                text = pg.locator("#view").inner_text()
                assert "accuracy" in text.lower(), text[:200]
                r.check(pg, "bench")
                # Later steps assume the browser is on Home (the suite's
                # standing convention), so leave it there.
                go("/#/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()

            r.step("benchmarks: page renders and a run produces scores", bench)

            def hardware() -> None:
                # The Hardware page must render in the demo (#539): the
                # practice card below every shipped profile, the profiles,
                # and the setups carrying their license flags — never a raw
                # router error (design §9, C6).
                go("/#/hardware")
                pg.get_by_text("Practice graphics card", exact=False).first.wait_for()
                text = pg.locator("#view").inner_text()
                assert "no route" not in text and "Something went wrong" not in text, text[:200]
                assert "smaller than every profile" in text, text[:300]
                assert "License check needed" in text, text[:300]
                r.check(pg, "hardware")
                go("/#/")
                pg.get_by_text("Sim Hero", exact=False).first.wait_for()

            r.step("hardware: page renders with its profiles and license flags", hardware)

            def subject() -> None:
                pg.locator("a.subject-card", has_text="Sim Hero").first.click()
                pg.locator('a[href="#/s/sim-hero/step/body"]').first.wait_for()
                # §7.2: the standing line names where the subject stands,
                # the current step is expanded at the top, and there is no
                # Continue button — the current step IS the top of the page.
                text = pg.locator("#view").inner_text()
                assert "Step 1 of 5 — Start" in text, text[:300]
                assert "Continue:" not in text, "the old Continue button is still on the subject page"
                assert pg.locator(".current-step").count() == 1
                r.check(pg, "subject")
                shot("subject")

            r.step("subject page renders its steps", subject)

            def approve_steps() -> None:
                # Steps open in order: approve Start, then fill in Details and approve it, and Body opens.
                pg.locator('a[href="#/s/sim-hero/step/start"]').first.click()
                pg.get_by_text("Step 1 of 5", exact=False).first.wait_for()
                pg.get_by_role("button", name="Approve this step").first.click()
                pg.get_by_text("Step 2 of 5", exact=False).first.wait_for()
                # The field's label is a plain span, not a <label>, so find the textarea by its field.
                pg.locator("div.field", has_text="What it is").locator("textarea").fill(
                    "A small hero with a sword, drawn for the demo.")
                # The editor autosaves on blur; the approve tap itself settles
                # any save still in flight (§7.3), so no waiting dance is
                # needed before clicking it.
                pg.keyboard.press("Tab")
                pg.get_by_role("button", name="Approve this step").first.click()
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
                # The job page: wait until the run finishes. §7.13: the
                # pictures hand over to the judging queue first — the
                # question is asked only once the last one is judged.
                pg.get_by_text("Finished", exact=False).first.wait_for(timeout=30000)
                text = pg.locator("#view").inner_text()
                assert "waiting for your verdict" in text, text[:300]
                assert "Did that work?" not in text, "asked before the pictures were judged"
                job_path = "/#" + pg.url.split("#", 1)[1]
                for _ in range(8):
                    if "waiting for your verdict" not in pg.locator("#view").inner_text():
                        break
                    # Judge a picture that still needs a verdict — the
                    # run's other pictures may already carry one.
                    pg.locator(".thumbs .thumb", has_text="Needs your OK").first.click()
                    pg.get_by_role("button", name="Approve").first.wait_for()
                    pg.get_by_role("button", name="Approve").first.click()
                    pg.wait_for_timeout(300)
                    go(job_path)
                    pg.get_by_text("Finished", exact=False).first.wait_for()
                text = pg.locator("#view").inner_text()
                assert "every picture from this run has your verdict" in text, text[:300]
                assert "Did that work?" in text, "not asked after the last picture was judged"
                r.check(pg, "job")
                shot("job-done")

            r.step("generate job runs to completion, its pictures are judged, then it asks Did that work", generate)

            def answer() -> None:
                pg.get_by_role("button", name="It worked").first.click()
                pg.get_by_text("You said", exact=False).first.wait_for()
                r.check(pg, "job answered")

            r.step("answering Did that work marks the run", answer)

            def coverage() -> None:
                go("/#/coverage")
                # §7.9: the first line is the filled count in words, and
                # there is no bar — a lone fill echoing its number is
                # prohibited (§11 resolution 1). Every slot is a row
                # with its state and its one action.
                pg.get_by_text("slots filled.", exact=False).first.wait_for()
                view = pg.locator("#view")
                text = view.inner_text()
                assert "0 of 2 slots filled." in text, text[:200]
                assert "Start Gold" in text, text[:300]
                assert view.locator(".bar").count() == 0, "coverage still wears a bar"
                assert view.locator(".slot-row").count() == 2
                go("/#/build")
                pg.get_by_text("setups marked working", exact=False).first.wait_for()
                view = pg.locator("#view")
                text = view.inner_text()
                # §7.7: the readiness line is the page's verdict and its only
                # count — group headings carry no numbers, and unmarked
                # setups are listed by name as doors to Verify.
                assert re.search(r"\d+ of \d+ setups marked working", text), text[:200]
                for h3 in view.locator(".build-sec h3").all():
                    assert not re.search(r"\d", h3.inner_text()), h3.inner_text()
                unmarked = view.locator('.build-sec[data-sec="unmarked"]')
                assert unmarked.locator('a[href="#/verify"]').count() > 0
                go("/#/build?show=setups")
                pg.get_by_text("This PC:", exact=False).first.wait_for()
                # §7.8: every kind is one fold — including denoise and
                # segment, which the old picker never listed — and the
                # picked candidate is the checked radio inside it.
                assert view.locator('details.kind-row[data-kind="segment"]').count() == 1
                assert view.locator('details.kind-row[data-kind="denoise"]').count() == 1
                still = view.locator('details.kind-row[data-kind="still"]')
                still.locator("summary").click()
                assert still.locator('input[type="radio"]:checked').count() == 1
                r.check(pg, "coverage")
                shot("coverage-build")

            r.step("coverage renders slots; the Build page renders the list and the model setups", coverage)

            def recipe() -> None:
                # §7.7.4's second door, completed by #497: a missing recipe's
                # fold opens the recipe sheet; the sheet says in words that
                # there is none yet, and creating it from the starter makes
                # the Build row leave the list.
                go("/#/build")
                pg.get_by_text("setups marked working", exact=False).first.wait_for()
                view = pg.locator("#view")
                fold = view.locator('.build-sec[data-sec="recipes"] details.fold-row').first
                fold.locator("summary").click()
                fold.get_by_role("button", name="Open the recipe").click()
                sheet = pg.locator("#sheet")
                sheet.get_by_text("This step has no recipe yet.").wait_for()
                box = sheet.locator("textarea")
                box.fill(box.input_value().replace('prompt: ""', 'prompt: "One hero, front view, full body."'))
                sheet.get_by_role("button", name="Create the recipe").click()
                sheet.get_by_text("The words it fills the run form with").wait_for()
                assert "One hero, front view, full body." in sheet.inner_text()
                r.check(pg, "recipe sheet")
                shot("recipe-sheet")
                sheet.get_by_role("button", name="Close").click()
                pg.wait_for_timeout(600)
                assert "Make pictures on Hero > Body" not in view.inner_text(), view.inner_text()[:400]

            r.step("build: a missing recipe opens in its sheet and is created from the starter", recipe)

            def verify() -> None:
                go("/#/verify")
                pg.get_by_text(re.compile(r"\d+ of \d+ marked")).first.wait_for()
                before = pg.locator("#view").inner_text()
                pg.get_by_role("button", name="It works").first.click()
                pg.wait_for_timeout(1000)
                after = pg.locator("#view").inner_text()
                assert before != after, "verify list did not change after marking one working"
                r.check(pg, "verify")
                shot("verify")

            r.step("verify renders and marking one working moves it", verify)

            def feedback() -> None:
                go("/#/feedback")
                pg.get_by_text("Demo report", exact=False).first.wait_for()
                pg.locator("#feedback-btn").click()
                pg.get_by_placeholder("What is missing, wrong, or could be better?").wait_for(timeout=5000)
                pg.get_by_placeholder("What is missing, wrong, or could be better?").fill(
                    "Demo click-through: the hero picture looks fine.")
                pg.get_by_role("button", name="Send the report").click()
                pg.get_by_text("Report saved", exact=False).first.wait_for()
                # The "See your reports" link points at the page we are already on,
                # so it does not re-render: go away and back to see the new report.
                pg.get_by_role("link", name="See your reports").click()
                go("/#/")
                go("/#/feedback")
                pg.get_by_text("Demo click-through", exact=False).first.wait_for()
                r.check(pg, "feedback")

            r.step("filing a feedback report shows it in the list", feedback)
            browser.close()
    finally:
        server.shutdown()
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)

    for e in r.errs:
        print("ERR ", e)
        r.fails.append(("page/console/network", e))
    print(f"{r.passed} passed, {len(r.fails)} failed")
    return 1 if r.fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
