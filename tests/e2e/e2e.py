"""Phone-width end-to-end run of the studio in practice mode (Playwright, Pixel 7).

    python tests/e2e/e2e.py [--game PATH] [--shots DIR] [--chrome PATH]

Starts its own studio on a temp copy of the game (default: the tiny fake game), so nothing in the
game folder changes. Reads every type and step from the game's config, so it runs against any game.
Fails on page errors, console errors, technical words on screen, sideways overflow and small tap targets.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ.setdefault("DD_SIM_DELAY", "0.15")

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError  # noqa: E402
except ImportError:
    print(
        "Playwright is not installed for this Python, so the phone tests cannot run.\n"
        "Run them with the repo's venv instead: .venv/bin/python tests/e2e/e2e.py\n"
        "To set the venv up: python -m venv .venv, then .venv/bin/pip install -e \".[e2e]\", "
        "then .venv/bin/python -m playwright install chromium.",
        file=sys.stderr,
    )
    sys.exit(2)

from depthdriver.config.load import load_game  # noqa: E402
from depthdriver.core import catalog  # noqa: E402
from depthdriver.studio.fastapi_server import make_fastapi_server  # noqa: E402
from tests.screen_scan import TECH  # noqa: E402
from tests.walk import sample  # noqa: E402


def retry(fn, *, attempts=3):
    """Run fn, retrying transient Playwright timeouts: a capture or navigation
    that times out once on an otherwise passing run (the tall-page screenshots
    did this on PRs #20, #22 and #24). The last failure still fails the step."""
    for attempt in range(attempts):
        try:
            return fn()
        except PlaywrightTimeoutError:
            if attempt == attempts - 1:
                raise

def start(game: Path, pin: str = "", simulate: bool = True):
    # The browser walks run against the production shell (FastAPI + uvicorn,
    # #712 slice 4): make_fastapi_server presents the studio server handle —
    # same arguments, same serve_forever/shutdown/server_address shape.
    server = make_fastapi_server(load_game(game), host="127.0.0.1", port=0, simulate=simulate, pin=pin)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def assert_tab_bar(pg) -> None:
    """The phone tab bar carries exactly the primary loop (design
    §5.1): Home, Build, Smoke — three links on one row, the current
    page marked. The legacy bar's failure (issue #184) was a fourth
    tab wrapping the bar to two rows; the app's bar is a fixed
    three-column grid, so the claim stands in its own shape: three
    links, one row, one of them current."""
    bar = pg.locator("nav.grid-cols-3 a")
    assert bar.count() == 3, f"the tab bar carries {bar.count()} links, not the primary loop's three"
    words = [bar.nth(i).inner_text().strip() for i in range(3)]
    assert words == ["Home", "Build", "Smoke"], words
    tops = pg.evaluate("""[...document.querySelectorAll('nav.grid-cols-3 a')]
        .map(a => Math.round(a.getBoundingClientRect().top))""")
    assert len(set(tops)) == 1, f"the tab bar's links are not on one row (tops: {tops})"
    bar_h = pg.evaluate("document.querySelector('nav.grid-cols-3').getBoundingClientRect().height")
    assert bar_h < 70, f"the tab bar is {bar_h:.0f}px tall — more than one row of tabs"
    assert pg.locator("nav.grid-cols-3 a[aria-current='page']").count() == 1, \
        "the tab bar does not mark the current page"


class Run:
    def __init__(self, base: str, shots: Path, tag: str) -> None:
        self.base, self.shots, self.tag = base, shots, tag
        self.errs: list[str] = []
        self.fails: list[tuple[str, str]] = []
        self.skipped: list[tuple[str, str]] = []
        self._failed: set[str] = set()
        self._skipped_names: set[str] = set()
        self.passed = 0
        shots.mkdir(parents=True, exist_ok=True)

    # ---- API -----------------------------------------------------------------------
    def api(self, path: str, body: dict | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(self.base + "/api/studio" + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def subj(self, sid: str) -> dict:
        return self.api(f"/subjects/{sid}")[1]

    def wait_job(self, jid: str) -> dict:
        for _ in range(600):
            j = self.api(f"/jobs/{jid}")[1]
            if j["status"] not in ("queued", "running"):
                return j
            time.sleep(0.05)
        raise AssertionError("job hung")

    def job(self, sid: str, cmd: str, step: str, args: dict) -> dict:
        st, j = self.api("/jobs", {"cmd": cmd, "subject": sid, "step": step, "args": args, "ack_soft": True})
        assert st == 200, (cmd, step, st, j)
        return self.wait_job(j["id"])

    def fill(self, sid: str, step: str) -> dict:
        row = next(s for s in self.subj(sid)["steps"] if s["id"] == step)
        data = {f["key"]: sample(f) for f in row["fields"]}
        st, out = self.api(f"/subjects/{sid}/sections/{step}", {"data": data})
        assert st == 200, (step, out)
        return data

    def make(self, sid: str, step: str) -> None:
        row = next(s for s in self.subj(sid)["steps"] if s["id"] == step)
        if step == "start":
            st, out = self.api(f"/subjects/{sid}/steps/start", {"action": "finish"})
            assert st == 200, out
            return
        if step == "export":
            self.job(sid, "export", "export", {})
            return
        data = self.fill(sid, step) if row["fields"] else {}
        if "mesh" in row["needs"]:
            self.job(sid, "smooth", step, {})
        elif "pictures" in row["needs"]:
            cmd = next(a for a in ("generate", "variant", "tile", "icon", "overlay") if a in row["actions"])
            self.job(sid, cmd, step, {"generate": {"count": 1}, "variant": {"image": "x.png", "text": "x"}, "tile": {"kind": "floor"},
                                      "icon": {}, "overlay": {"body": "default"}}[cmd])
        for c in (data.get("clips") or []) if "clips" in row["needs"] else []:
            self.job(sid, "animate", step, {"clip": c})
        for s in self.subj(sid)["stills"]:
            if s.get("step") == step and s["state"] == "pending":
                self.api(f"/subjects/{sid}/stills", {"path": s["path"], "state": "approved", "view": s.get("view") or "front"})
        st, out = self.api(f"/subjects/{sid}/steps/{step}", {"action": "finish"})
        assert st == 200, (step, st, out)

    def walk_to(self, sid: str, stop: str | None) -> None:
        rows = self.subj(sid)["steps"]
        done: set[str] = set()
        for s in rows:
            if s["id"] == stop:
                return
            if s["status"] == "done" or s["id"] in done:
                continue
            members = [r for r in rows if s.get("group") and r.get("group") == s["group"]] or [s]
            for m in members:
                done.add(m["id"])
                if m["status"] != "done":
                    self.make(sid, m["id"])

    def step(self, name: str, fn, needs: tuple[str, ...] = ()) -> None:
        # The house shape for scenarios (issue #995): a check that stands
        # on its own is its own step, so one run returns the scenario's
        # full failure list with each check's own pass/fail in the tally,
        # instead of the first broken thing per step. A check that
        # genuinely builds on an earlier check's state stays sequenced —
        # in one step with it, or as its own step declaring the dependency
        # here — and the dependency is the exception, visible as such.
        # A step whose prerequisite step failed (or was itself skipped) is
        # marked skipped instead of running against the state the prerequisite
        # was to create and failing again with a secondary error (issue #999).
        unmet = [n for n in needs if n in self._failed or n in self._skipped_names]
        if unmet:
            why = f"prerequisite did not pass: {', '.join(unmet)}"
            self.skipped.append((name, why))
            self._skipped_names.add(name)
            print("skip", self.tag, name, why)
            return
        try:
            fn()
            self.passed += 1
            print("ok  ", self.tag, name)
        except Exception as e:  # noqa: BLE001
            self.fails.append((name, repr(e)[:600]))
            self._failed.add(name)
            print("FAIL", self.tag, name, repr(e)[:600])



def spa_submit_run(pg) -> str:
    """The run sheet's one sentence button (design §7.4: the button
    completes the sentence — "Generate 4 pictures."). Click it and
    return its words; the sheet closing and the step's primary
    turning to "See progress" are the caller's to wait on."""
    started = pg.evaluate("""() => {
        const b = [...document.querySelectorAll('[role=dialog] button')]
            .find(x => /\.$/.test(x.textContent.trim()) && !x.disabled);
        if (b) { b.click(); return b.textContent.trim(); }
        return null;
    }""")
    assert started, "the run sheet has no sentence button"
    return started


def spa_open_newest_job(pg) -> None:
    """From the Jobs list: open the newest job (the list stands
    newest first, as the legacy page's did)."""
    pg.wait_for_selector("main a[href^='/app/jobs/']")
    pg.click("main a[href^='/app/jobs/'] >> nth=0")
    pg.wait_for_url("**/app/jobs/*")


def scenario(p, browser, base: str, shots: Path, tag: str, game_root: Path, seed, runs: list) -> None:
    r = Run(base, shots, tag)
    runs.append(r)
    info = r.api("/info")[1]
    types, steps = info["types"], info["steps"]
    label = lambda t: info["type_meta"][t]["label"]  # noqa: E731
    deep = next((t for t in types if any("mesh" in s["needs"] for s in steps[t])), types[0])
    ctx = browser.new_context(**p.devices["Pixel 7"])
    pg = ctx.new_page()
    pg.set_default_timeout(15000)
    expected = ("status of 409", "status of 501", "status of 403", "status of 400")  # 400s are reported with their URL below  # gates the run tries on purpose
    pg.on("console", lambda m: m.type == "error" and not any(e in m.text for e in expected) and r.errs.append("console: " + m.text))
    pg.on("pageerror", lambda e: r.errs.append("pageerror: " + str(e)))
    pg.on("response", lambda resp: resp.status == 400 and r.errs.append(f"400 from {resp.request.method} {resp.url.replace(base, '')}"))

    def check(name: str) -> None:
        pg.wait_for_timeout(250)
        # The classic shell read through #view (its pruned-clone scan);
        # the app's root is #root — scan what a visitor reads there
        # instead (pages_demo's standing branch, carried here by the
        # port). On the app the action-id scan does not run: the app's
        # own copy names actions as ordinary words by design (its
        # labels are the plain words), judged by their own surfaces —
        # the internals scan (technical words) still runs in full.
        plain = pg.locator("#root").inner_text()
        bad = TECH.findall(plain)
        if bad:
            r.errs.append(f"{name}: technical words {sorted(set(bad))}")
        if pg.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"):
            r.errs.append(f"{name}: sideways overflow")
        # The tap floor's population is controls: buttons and
        # button-styled anchors (the legacy scan's a.btn / a.item /
        # tab links; the app's button-styled anchors carry the tap
        # utility in their class, which is how they are named here).
        # A bare anchor inside a sentence is a text link in both
        # studios and was never in the population — the port's first
        # map scanned every anchor and swept the sentence links in.
        small = pg.evaluate("""() => [...document.querySelectorAll('button, a[class*="min-h-"], select, input[type=text], input[type=number], input[type=password], summary')]
            .filter(e => { const b = e.getBoundingClientRect(); return b.width && b.height && getComputedStyle(e).visibility !== 'hidden' && (b.height < 36 || b.width < 36); })
            .map(e => (e.innerText || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 24))""")
        if small:
            r.errs.append(f"{name}: small tap targets {sorted(set(small))[:6]}")

    def shot(name: str, full: bool = False) -> None:
        check(name)
        retry(lambda: pg.screenshot(path=str(shots / f"{name}.png"), full_page=full, timeout=30000))

    def go(h: str) -> None:
        # The app's own routes (the cutover port, issue #2477): h is an
        # in-app path — "/subject/<id>", "/build", "/jobs/<id>" — and
        # the app stands under /app.
        same = pg.url == base + "/app" + h

        def nav():
            pg.goto(base + "/app" + h)
            if same:
                pg.reload()

        retry(nav, attempts=2)
        pg.wait_for_timeout(450)

    def away() -> None:
        go("/jobs")
        pg.wait_for_timeout(150)

    state: dict = {"seed_protected": seed}

    def home():
        pg.goto(base + "/app/")
        pg.wait_for_selector("a:has-text('Start something new')")
        assert pg.locator("text=Practice mode — nothing here is real.").is_visible(), "practice banner missing"
        assert_tab_bar(pg)
        # The header's eyebrow names the game; the eyebrow is the app's
        # micro type, which renders uppercase, and inner_text reads the
        # rendered case — the claim is that the header names the game,
        # so the read is case-insensitive (the port's restatement).
        assert info["game"].lower() in pg.locator("header").inner_text().lower(), "the header does not name the game"
        assert "Might need a look" not in pg.locator("main").inner_text(), "practice store starts with a flag"
        shot("01-home", full=True)
        # The type catalogue is its own screen (design §7.1): Home's one
        # row leads to it, and the tiles live there.
        pg.click("a:has-text('Start something new')")
        pg.wait_for_selector(f"a:has-text('{label(types[-1])}')")
        tiles = pg.evaluate("""() => [...document.querySelectorAll("main a[href^='/app/new/']")]
            .filter(a => !a.getAttribute('href').includes('?')).length""")
        assert tiles == len(types), (tiles, len(types))
        assert pg.locator("a[href='/app/scenarios']").count() == 1, "the scenario door has no tile of its own"
        go("/")
        pg.wait_for_selector("a:has-text('Start something new')")
    r.step(f"home: {len(types)} types from config, practice banner, the tabs share one row", home)

    def menu():
        pg.click("button[aria-label='Menu']")
        pg.wait_for_selector("nav[aria-label='All sections']")
        for word in ("Verify", "Coverage", "Benchmarks", "Hardware", "Model setups", "Jobs", "Feedback"):
            assert pg.locator("nav[aria-label='All sections'] a", has_text=word).count() >= 1, f"the menu is missing its {word} row"
        pg.click("nav[aria-label='All sections'] a:has-text('Benchmarks')")
        pg.wait_for_url("**/app/bench")
        assert pg.locator("nav[aria-label='All sections']").count() == 0, "the menu stayed open after choosing Benchmarks"
        pg.wait_for_function("() => document.querySelector('header h1').textContent === 'Benchmarks'")
        pg.click("button[aria-label='Menu']")
        pg.wait_for_selector("nav[aria-label='All sections'] a[aria-current='page']:has-text('Benchmarks')")
        pg.keyboard.press("Escape")
        assert pg.locator("nav[aria-label='All sections']").count() == 0, "Escape did not close the menu"
        go("/")
    r.step("menu: the hamburger lists the moved sections, reaches Benchmarks, marks it, closes cleanly", menu)

    def create():
        pg.click("a:has-text('Start something new')")
        pg.wait_for_selector(f"a:has-text('{label(deep)}')")
        shot("02-type-list")
        pg.click(f"main a[href='/app/new/{deep}']")
        pg.wait_for_selector("input[placeholder='Name (required)']")
        pg.fill("input[placeholder='Name (required)']", "Test Subject")
        shot("03-new-subject")
        pg.click("button:has-text('Create')")
        pg.wait_for_url("**/step/start")
        pg.wait_for_selector("text=Approve this step")
        state["sid"] = pg.url.split("/subject/")[1].split("/")[0]
        shot("04-start-step")
    created = f"new {label(deep).lower()} lands on Start"
    r.step(created, create)
    sid = state.get("sid", "test-subject")
    plan = steps[deep]

    def subj_step(name: str, fn) -> None:
        # Steps that walk the created subject: if creating it failed, they
        # are marked skipped instead of running against a subject that is
        # not there and failing again with secondary errors (issue #999).
        r.step(name, fn, needs=(created,))

    def overview():
        go(f"/subject/{sid}")
        pg.wait_for_selector("text=Step 1 of")
        rows = pg.evaluate("""() => document.querySelectorAll("main .divide-y a[href*='/step/']").length""")
        assert rows == len(plan), rows
        steps_now = r.subj(sid)["steps"]
        assert [x["available"] for x in steps_now] == [True] + [False] * (len(plan) - 1), \
            "steps after Start stand open on a fresh subject"
        shot("05-subject-steps", full=True)
    subj_step(f"overview: {len(plan)} steps, all but Start locked", overview)

    def hold_to_edit():
        st, out = r.api("/subjects", {"type": deep, "name": "Linked Subject", "id": "linked-subject"})
        assert st == 200, out
        st, out = r.api(f"/subjects/{sid}/links", {"rel": "drops", "to": "linked-subject"})
        assert st == 200, out
        # The hold itself has no counterpart in the app (the port's
        # named gap, issue #2477): what the hold's Edit reached — a
        # subject's first open step, a step itself, a linked subject's
        # step — the app reaches by tap, and the journey's claims
        # stand in the tap's shape.
        go("/")
        pg.wait_for_selector("a[href='/app/subject/" + sid + "']")
        pg.click("a[href='/app/subject/" + sid + "']")
        pg.wait_for_url(f"**/subject/{sid}")
        shot("32-hold-subject")
        # A tap on a step row opens that step; the first row is Start.
        pg.locator("a[href='/app/subject/" + sid + "/step/start']").first.click()
        pg.wait_for_url("**/step/start")
        go(f"/subject/{sid}")
        pg.locator(f"a[href='/app/subject/{sid}/step/{plan[1]['id']}']").first.click()
        pg.wait_for_url(f"**/step/{plan[1]['id']}")
        shot("33-hold-step")
        # A tap on a linked subject's chip opens that subject.
        go(f"/subject/{sid}")
        pg.click("button[aria-expanded]:has-text('Links')")
        pg.wait_for_selector("a[href='/app/subject/linked-subject']")
        pg.click("a[href='/app/subject/linked-subject']")
        pg.wait_for_url("**/subject/linked-subject")
        shot("34-hold-link")
        pg.locator("a[href='/app/subject/linked-subject/step/start']").first.click()
        pg.wait_for_url("**/subject/linked-subject/step/start")
    subj_step("tap through: a subject card, a step row and a linked subject each reach their step (the hold's reach, restated)", hold_to_edit)

    def link_props():
        # Relation-model slice 5 (#776): a link's stance and register read as
        # chips on the subject page, and the Connect form picks stance from
        # the declared scale. The guards relation is declared on this run's
        # temp copy of the game only — the fixture file itself is untouched.
        rel_file = game_root / "depthdriver" / "relations.yaml"
        everyone = ", ".join(types)
        rel_file.write_text(rel_file.read_text(encoding="utf-8") +
            f"- {{id: guards, from: [{everyone}], to: [{everyone}], inverse: guarded_by, "
            "props: {stance: {kind: choice, values: [lethal, hostile, resentful, wary, instrumental, dutiful, fond, devoted], many: true}, register: text, note: text}}\n",
            encoding="utf-8")
        st, out = r.api("/subjects", {"type": deep, "name": "Guarded Subject", "id": "guarded-subject"})
        assert st == 200, out
        st, out = r.api("/subjects", {"type": deep, "name": "Second Guard", "id": "second-guard"})
        assert st == 200, out
        # Stored out of scale order on purpose: the page must show the
        # scale's order (lethal before dutiful), not the stored order, and
        # the note stays in the record — the row carries stance and register.
        st, out = r.api(f"/data/{deep}/{sid}/links", {"rel": "guards", "target": f"{deep}/guarded-subject",
                        "props": {"stance": ["dutiful", "lethal"], "register": "two-word radio orders", "note": "on the gate watch"}})
        assert st == 200, out
        go(f"/subject/{sid}")
        pg.click("button[aria-expanded]:has-text('Links')")
        pg.wait_for_selector("a[href='/app/subject/guarded-subject']")

        def chips_of(target: str) -> list[str]:
            return pg.evaluate("""(target) => {
                const a = document.querySelector(`a[href='/app/subject/${target}']`);
                const row = a && a.closest('span');
                if (!row) return [];
                return [...row.querySelectorAll('span')].map(x => x.textContent.trim())
                    .filter(t => t && t !== a.textContent.trim());
            }""", target)

        chips = chips_of("guarded-subject")
        assert chips == ["Stance: lethal", "Stance: dutiful", "two-word radio orders"], chips
        shot("40-link-props", full=True)
        # The Connect form: stance is picked from the declared scale, in its
        # declared order — the eight words, lowest disposition first. The
        # typed form is headed "Link to something" in the legacy studio and
        # the app alike; "Connect to something" heads the simple form,
        # which carries no stance scale (the port's first map named the
        # wrong form — cured here).
        form = pg.locator("main div", has_text="Link to something").last
        form.locator("select").first.select_option("guards")
        pick = form.locator("div:has(> button:text-is('lethal')) button")
        scale = ["lethal", "hostile", "resentful", "wary", "instrumental", "dutiful", "fond", "devoted"]
        assert pick.all_inner_texts() == scale, pick.all_inner_texts()
        pick.filter(has_text="lethal").click()
        pick.filter(has_text="fond").click()
        form.locator("label:has-text('Register') input").first.fill("short orders only")
        form.locator("select").nth(1).select_option(f"{deep}/second-guard")
        form.locator("button:has-text('Connect')").click()
        pg.wait_for_selector("a[href='/app/subject/second-guard']")
        chips = chips_of("second-guard")
        assert chips == ["Stance: lethal", "Stance: fond", "short orders only"], chips
        shot("41-link-form", full=True)
    subj_step("link props: stance and register read as chips on the subject page; the Connect form picks stance from the declared scale", link_props)

    def locked():
        third = plan[2]
        go(f"/subject/{sid}/step/{third['id']}")
        pg.wait_for_selector(f"text=Finish {plan[0]['label']} first")
        shot("06-locked-step")
        if third["actions"]:
            st, out = r.api("/jobs", {"cmd": third["actions"][0], "subject": sid, "step": third["id"], "args": {}})
            assert st == 409 and out["gate"] == "steps", out
    subj_step("a later step says Finish Start first (page and server)", locked)

    def start_and_fields():
        go(f"/subject/{sid}/step/start")
        pg.click("button:has-text('Approve this step')")
        nxt = plan[1]
        pg.wait_for_url(f"**/step/{nxt['id']}")
        if nxt["kind"] == "fields" and any(f.get("required") for f in nxt["fields"]):
            pg.click("button:has-text('Approve this step')")
            pg.wait_for_selector("[data-missing='true']")
            assert "to fill in first" in pg.locator("main").inner_text(), "the step did not name its missing fields"
            shot("07-needs-fields")
            away()
            r.fill(sid, nxt["id"])
            go(f"/subject/{sid}/step/{nxt['id']}")
            shot("08-fields-filled", full=True)
            pg.click("button:has-text('Approve this step')")
            pg.wait_for_url(f"**/step/{plan[2]['id']}")
    subj_step("Start, then a field step that asks for its fields first", start_and_fields)

    mesh_step = next((s for s in plan if "mesh" in s["needs"]), None)
    pic_step = mesh_step or next((s for s in plan if s["kind"] == "pictures"), None)

    def make_pictures():
        away()
        r.walk_to(sid, pic_step["id"])
        go(f"/subject/{sid}/step/{pic_step['id']}")
        shot("09-picture-step-empty")
        # The step's primary opens the run sheet (the pre-flight card,
        # §7.4) where the legacy page posted a form; the sheet's
        # sentence button starts the run, and the step's primary then
        # leads to the job.
        action_label = r.api("/info")[1]["action_labels"][pic_step["actions"][0]]
        pg.wait_for_selector(f"main button:has-text('{action_label}')")
        pg.click(f"main button:has-text('{action_label}')")
        pg.wait_for_selector("[role='dialog']")
        shot("10-action-form", full=True)
        spa_submit_run(pg)
        pg.wait_for_selector("a:has-text('See progress')", timeout=30000)
        pg.click("a:has-text('See progress')")
        pg.wait_for_url("**/app/jobs")
        spa_open_newest_job(pg)
        shot("11-job-running")
        pg.wait_for_selector("text=Finished", timeout=30000)
        shot("12-job-done")
        pg.click("a:has-text('Back to the step')")
        pg.wait_for_selector("a:has-text('Review pictures')")
        shot("13-step-with-pictures", full=True)
    subj_step(f"make pictures from the {pic_step['label'] if pic_step else '?'} step", make_pictures)

    def hold_picture():
        # The hold itself has no counterpart in the app (the port's
        # named gap, issue #2477): what the hold reached — the
        # picture's own screen — the app reaches by tap, and the
        # journey's claim stands in the tap's shape.
        go(f"/subject/{sid}/step/{pic_step['id']}")
        pg.wait_for_selector("a[href^='/app/picture?']")
        pg.locator("a[href^='/app/picture?']").first.click()
        pg.wait_for_url("**/app/picture*")
        # The screen loads its payload before the verdict row stands; the
        # claim is that the row stands on the picture's own screen, so the
        # wait rides the row itself (the port's first map counted the DOM
        # in the same instant as the navigation and read the loading
        # screen — cured here).
        pg.wait_for_selector("button:has-text('Approve')", timeout=15000)
        shot("37-hold-picture")
        go(f"/subject/{sid}/step/{pic_step['id']}")
    subj_step("tap a picture to reach its screen (the hold's reach, restated)", hold_picture)

    sim_root = game_root / load_game(game_root).wip.relative_to(game_root) / "_sim"
    broken_note = "Hands come out melted."

    def did_that_work():
        # Its own subject: this step judges the run's pictures by API,
        # and the main subject's pictures must stay pending for the
        # browser review step below.
        asid = "ask-first-hero"
        st, out = r.api("/subjects", {"type": deep, "name": "Ask First Hero", "id": asid})
        assert st == 200, out
        r.walk_to(asid, pic_step["id"])
        if pic_step["fields"]:
            r.fill(asid, pic_step["id"])
        last = r.job(asid, "generate", pic_step["id"], {"count": 1})
        assert last["ask"], last
        go(f"/jobs/{last['id']}")
        # §7.13: the question waits until the run's pictures are judged —
        # the handover names what is still waiting, and no card is there.
        pg.wait_for_selector("text=waiting for your verdict")
        assert pg.locator("text=Did that work?").count() == 0, "asked before the pictures were judged"
        for s in r.subj(asid)["stills"]:
            if s.get("step") == pic_step["id"] and s["state"] == "pending":
                r.api(f"/subjects/{asid}/stills", {"path": s["path"], "state": "approved"})
        go(f"/jobs/{last['id']}")
        pg.wait_for_selector("text=every picture from this run has your verdict")
        pg.wait_for_selector("h3:has-text('Did that work?')")
        pg.fill("textarea[placeholder^='What happened?']", broken_note)
        shot("26-did-that-work", full=True)
        pg.click("button:has-text(\"It's broken\")")
        pg.wait_for_selector("text=You said")
        assert pg.locator("h3:has-text('Did that work?')").count() == 0, "asked again after an answer"
        shot("27-answered")
        about = last["ask_about"]
        marks = r.api("/status")[1]["marks"]
        assert marks["actions"][about["action"]]["state"] == "broken", marks
        if about.get("workflow"):
            assert marks["workflows"][about["workflow"]]["notes"][-1]["text"] == broken_note, marks
        text = (sim_root / "BUILD.md").read_text(encoding="utf-8")
        assert broken_note in text[text.index("## Broken"):text.index("## Not marked yet")], "the note is not under Broken"
        assert not (game_root / "depthdriver" / "status.json").exists(), "practice marks reached the real status file"
        state["broken"] = about
    r.step("after a run the job page asks \"Did that work?\"; Broken with a note goes to the Build list", did_that_work)

    def did_that_work_model_off():
        # Its own subject too, for the same reason as did_that_work.
        asid = "ask-model-off-hero"
        st, out = r.api("/subjects", {"type": deep, "name": "Ask Model Off Hero", "id": asid})
        assert st == 200, out
        r.walk_to(asid, pic_step["id"])
        if pic_step["fields"]:
            r.fill(asid, pic_step["id"])
        job = r.job(asid, "generate", pic_step["id"], {"count": 1})
        assert job["ask"], job
        # Judge the run's picture first (§7.13): only then is it asked.
        for s in r.subj(asid)["stills"]:
            if s.get("step") == pic_step["id"] and s["state"] == "pending":
                r.api(f"/subjects/{asid}/stills", {"path": s["path"], "state": "approved"})
        go(f"/jobs/{job['id']}")
        pg.wait_for_selector("h3:has-text('Did that work?')")
        pg.wait_for_selector("label:has-text('Mark the model too')")
        pg.locator("label:has-text('Mark the model too') input[type=checkbox]").uncheck()
        shot("28-did-that-work-model-off", full=True)
        pg.click("button:has-text('It worked')")
        pg.wait_for_selector("text=You said")
        about = job["ask_about"]
        marks = r.api("/status")[1]["marks"]
        assert marks["actions"][about["action"]]["state"] == "working", marks
        assert marks["workflows"][about["workflow"]]["state"] == "broken", marks  # the workflow keeps its old mark
    r.step("answering with Mark the model too off marks only the action", did_that_work_model_off)

    def needs_ok():
        go("/")
        pg.wait_for_selector("section[aria-label='Things that need you']")
        # The section stands only when something needs her (Home.tsx, and
        # the legacy home before it), headed in the designed words — the
        # singular and plural forms differ ("1 thing needs you" / "N
        # things need you"), so the claim reads either form.
        head = pg.locator("section[aria-label='Things that need you']").inner_text()
        assert "needs you" in head or "things need you" in head, head
        shot("14-home-needs-ok")
    r.step("home lists what needs your OK", needs_ok)

    def review():
        go(f"/subject/{sid}/step/{pic_step['id']}")
        pg.click("a:has-text('Review pictures')")
        pg.wait_for_url("**/app/picture*")
        shot("15-picture")
        for _ in range(12):
            if "picture" not in pg.url:
                break
            seg = pg.locator("[role='group'][aria-label='Which side this picture shows']")
            if seg.count() and seg.locator("button[aria-pressed='true']").count() == 0:
                other = seg.locator("button:has-text('Other')")
                (other.first if other.count() else seg.locator("button").last).click()
            before = pg.url
            pg.click("button:has-text('Approve')")
            # Approving deals in the next picture; after the last one the
            # queue says Done, once, and its button goes back to the step.
            # Wait for the move itself, not a fixed sleep (issue #325's
            # lesson, carried): a slow answer must not strand the click.
            try:
                pg.wait_for_url(lambda u: u != before, timeout=5000)
            except PlaywrightTimeoutError:
                pass  # no move (a refusal toast, say): the loop's own checks decide what happens next
            if pg.locator("text=All the").count() and pg.locator("a:has-text('Back to')").count():
                pg.click("a:has-text('Back to')")
                break
            pg.wait_for_timeout(400)
        pg.wait_for_url(f"**/step/{pic_step['id']}")
        if mesh_step:  # a mesh step wants the 3D model approved too; make it from the API if the page has not
            if pg.locator("button:has-text('Approve this step')").count() == 0:
                away()
                r.make(sid, pic_step["id"])
                return
        pg.wait_for_selector("button:has-text('Approve this step')")
        shot("17-step-ready")
        pg.click("button:has-text('Approve this step')")
        pg.wait_for_timeout(600)
    subj_step("approve each picture, then the step", review)

    def sound_review():
        # The audio review surface, on whichever type/step holds the sound action
        # in this game: a sound made there is playable on the job page where the
        # run lands and in place on its step, the step's main button offers the
        # review, and the verdict is given on the review screen.
        pair = next(((t, s) for t in types for s in steps[t] if "sound" in s["actions"]), None)
        assert pair, "no step holds the sound action in this game"
        sound_type, sound_step = pair[0], pair[1]["id"]
        st, out = r.api("/subjects", {"type": sound_type, "name": "Sound Check", "id": "sound-check"})
        assert st == 200, out
        r.walk_to("sound-check", sound_step)
        r.fill("sound-check", sound_step)
        job = r.job("sound-check", "sound", sound_step, {"cue": "sample", "text": "A short bright chime."})
        assert job["status"] == "done", job
        go(f"/jobs/{job['id']}")
        pg.wait_for_selector("main audio")
        shot("54-sound-job")
        go(f"/subject/sound-check/step/{sound_step}")
        pg.wait_for_selector("main audio")
        shot("55-sound-step", full=True)
        pg.click("a:has-text('Review sounds'), a:has-text('Review pictures')")
        pg.wait_for_url("**/app/picture*")
        pg.wait_for_selector("main audio")
        shot("56-sound-review")
        pg.click("button:has-text('Approve')")
        # The queue of one empties: it says Done, and its button goes back.
        pg.wait_for_selector("text=All the")
        pg.click("a:has-text('Back to')")
        pg.wait_for_url(f"**/step/{sound_step}")
        pg.wait_for_timeout(400)
        snd = next(s for s in r.subj("sound-check")["stills"] if s["kind"] == "sound")
        assert snd["state"] == "approved" and snd["kept"], snd
    r.step("sound review: playable on the job page and in place on its step, approved from the review screen", sound_review)

    def lora_variant():
        # The lock's LoRA has to reach the generation in practice mode: pick the Krea edit
        # setup, name a LoRA on the lock, run a variant, and the result's settings carry it.
        var_type = next((t for t in types if any(s["kind"] == "pictures" and "variant" in s["actions"] for s in steps[t])), None)
        assert var_type, "no step with a variant action in this game"
        var_step = next(s for s in steps[var_type] if s["kind"] == "pictures" and "variant" in s["actions"])
        away()
        st, out = r.api("/subjects", {"type": var_type, "name": "LoRa check"})
        assert st == 200, out
        vsid = out["subject"]["id"]
        r.walk_to(vsid, var_step["id"])
        row = next(s for s in r.subj(vsid)["steps"] if s["id"] == var_step["id"])
        if row["fields"]:
            r.fill(vsid, row["id"])
        job = r.job(vsid, "generate", var_step["id"], {"count": 1})
        assert job["status"] == "done", job
        pic = job["result"]["added"][0]["path"]
        st, out = r.api("/models", {"kind": "edit", "workflow": "krea2-turbo-edit"})
        assert st == 200, out
        st, out = r.api("/style/loras", {"loras": [{"name": "e2e-style.safetensors", "strength": 0.6}]})
        assert st == 200, out
        job = r.job(vsid, "variant", var_step["id"], {"image": pic, "text": "Greener."})
        assert job["status"] == "done", job
        assert job["result"]["used"][0]["settings"] == {"lora": "e2e-style.safetensors", "lora_strength": 0.6}, job["result"]
        added = job["result"]["added"][0]["path"]
        go(f"/picture?subject={vsid}&step={var_step['id']}&path={urllib.parse.quote(added)}")
        # The settings that were used expand from the provenance line.
        pg.wait_for_selector("details > summary")
        pg.click("details > summary")
        pg.wait_for_selector("text=e2e-style.safetensors")
        shot("51-lora-variant", full=True)
        st, out = r.api("/style/loras", {"loras": []})
        assert st == 200, out
    r.step("style lock LoRA: a variant run through the Krea edit setup records the lock's LoRA", lora_variant)

    prompt_step = next((s for s in plan if s["kind"] == "pictures" and s["id"] != pic_step["id"]
                        and set(s["actions"]) & {"generate", "variant", "tune", "edit", "smooth"}), None)

    def adjust():
        away()
        r.walk_to(sid, prompt_step["id"])
        go(f"/subject/{sid}/step/{prompt_step['id']}")
        shot("18-step-actions")
        # Adjust is a sheet over the step page (§7.6): it opens from
        # the actions list and saves as she types — there is no Save button.
        pg.click("button:has-text('Adjust how pictures are made')")
        pg.wait_for_selector("[role='dialog']")
        sheet = pg.locator("[role='dialog']")
        sheet.locator("textarea").nth(0).fill("Longer legs, green hood.")
        sheet.locator("textarea").nth(1).fill("No cape.")
        sheet.locator("input[type='number']").first.fill("42")
        # The lock's heading is a micro heading (uppercase by style), so
        # rendered text reads "STYLE LOCK": compare case-insensitively.
        assert "style lock" in sheet.inner_text().lower()
        for lora in r.api("/info")[1]["registry"]["loras"]:
            assert lora["name"] in sheet.inner_text(), "adjust panel lacks the lock's LoRA"
        shot("19-adjust", full=True)
        for _ in range(50):
            ov = r.subj(sid)["overrides"].get(prompt_step["id"]) or {}
            if (ov.get("settings") or {}).get("seed") == 42:
                break
            pg.wait_for_timeout(200)
        assert r.subj(sid)["overrides"][prompt_step["id"]]["settings"]["seed"] == 42
        sheet.locator("button:text-is('Done')").last.click()
        pg.wait_for_selector("[role='dialog']", state="detached")
    if prompt_step:
        subj_step("adjust sheet saves per-step settings as she types", adjust)

    def lore_upload():
        # A markdown file uploaded for the Lore type becomes a lore subject: its text is
        # the lore, the original file is kept, it links to the subject with a declared relation,
        # and its tags show where a prompt is written. This sits here, not at the end, because
        # the tag chips need the prompt step still open: export walks every step to done.
        # The upload itself stands at the API with no app surface (the
        # port's gap class, issue #2477 — the endpoint stands, as the
        # tag suggestions' does): the file goes up through the same
        # route the legacy form posted to, and everything after the
        # upload is driven on the subject's own page.
        import base64 as _b64
        lore_text_src = "# The Fall\n\nAsh covered the city, grey and still."
        st, out = r.api("/data/lore/upload", {"filename": "fall.md",
                                              "data": _b64.b64encode(lore_text_src.encode()).decode()})
        assert st == 200, out
        assert out["subject"]["id"] == "the-fall", out
        go("/subject/the-fall")
        pg.wait_for_selector("text=About")
        pg.click("button[aria-expanded]:has-text('About')")
        # A textarea's value is not in innerText, so read the lore
        # field itself: the About facet's fields stand Description
        # first, Lore second (the type's own declaration), so the
        # lore text is the facet's second box — the legacy journey
        # read it the same way, in its card.
        lore_text = pg.locator("main textarea").nth(1).input_value()
        assert "Ash covered the city" in lore_text, lore_text
        assert pg.locator("a:has-text('Original file')").count() == 1, "the kept original is not offered"
        shot("48-lore-upload", full=True)
        # Tag suggestions (Q42): practice mode fakes them from the subject's own
        # words; nothing is saved until the ticked ones are added, and a word
        # can be changed first. The suggestion flow stands at the API
        # (no app surface — the port's named gap); the ticked set is
        # driven through the tags facet on the subject page, which is
        # where the app keeps tags. Accept ash and grey (edited to "grey city").
        sug = r.api("/data/lore/the-fall/tag-suggestions")[1]
        values = [t["tag"] if isinstance(t, dict) else t for t in sug["suggestions"]]
        assert values == ["fall", "ash", "covered", "city", "grey", "still"], values
        assert r.api("/data/lore/the-fall/tags")[1]["tags"] == [], "asking saved tags"
        tags_box = pg.locator("main textarea[placeholder='One per line']")
        assert tags_box.count() == 1, "the tags facet stands on the lore subject's page"
        tags_box.fill("ash\ngrey city")
        # The facet saves on its own button, in the legacy studio
        # and the app alike; the port's first map filled the box and
        # read the pool without the save, so nothing ever landed.
        pg.click("main button:has-text('Save tags')")
        pg.wait_for_timeout(600)
        pool = r.api("/data/lore/the-fall/tags")[1]
        assert [t["tag"] for t in pool["tags"]] == ["ash", "grey city"], pool
        shot("50-tag-suggestions", full=True)
        pg.click("button[aria-expanded]:has-text('Links')")
        form = pg.locator("main div:has(> p:text-is('Link to something'))")
        form.locator("select").nth(0).select_option(label="Describes")
        form.locator("select").nth(1).select_option(label=f"Test Subject ({deep})")
        form.locator("button:has-text('Connect')").click()
        pg.wait_for_timeout(600)
        graph = r.api("/data/lore/the-fall/graph")[1]
        assert ("describes", sid, "out") in [(n["rel"], n["id"], n["direction"]) for n in graph["neighbours"]], graph
        # The Text step approves with the notes empty: the lore text is the content.
        r.walk_to("the-fall", "text")
        go("/subject/the-fall/step/text")
        pg.wait_for_selector("text=Approve this step")
        pg.click("button:has-text('Approve this step')")
        pg.wait_for_timeout(600)
        # The lore subject is linked to the hero, so the save flags it:
        # the first tap turns the button into the warning (§7.3's confirm
        # rule) and the deliberate second tap finishes.
        if pg.locator("button:has-text('approve anyway')").count():
            pg.click("button:has-text('approve anyway')")
            pg.wait_for_timeout(600)
        rows = {s["id"]: s for s in r.subj("the-fall")["steps"]}
        assert rows["text"]["status"] == "done", rows["text"]
        if prompt_step:
            # The step page's Adjust sheet carries the tags as chips:
            # tapping one puts the tag in the words.
            go(f"/subject/{sid}/step/{prompt_step['id']}")
            pg.click("button:has-text('Adjust how pictures are made')")
            pg.wait_for_selector("[role='dialog'] p:has-text('Tags to use')")
            sheet = pg.locator("[role='dialog']")
            assert "ash" in sheet.inner_text()
            sheet.locator("button:has-text('ash')").first.click()
            assert "ash" in sheet.locator("textarea").nth(0).input_value()
            shot("49-lore-tags", full=True)
    subj_step("lore: a markdown upload becomes a lore subject, links with a relation, tags show in adjust", lore_upload)

    # A pictures step with Make pictures, on any type: the "Did that work?" sheet for a run started from this phone.
    ask_type, ask_step = next(((t, st) for t in types for st in steps[t] if st["kind"] == "pictures" and "generate" in st["actions"]), (None, None))

    def ask_sheet():
        away()
        asid = f"ask-{ask_type}"
        st, out = r.api("/subjects", {"type": ask_type, "name": f"Ask {ask_type}", "id": asid})
        assert st == 200, out
        r.walk_to(asid, ask_step["id"])
        if ask_step["fields"]:
            r.fill(asid, ask_step["id"])
        go(f"/subject/{asid}/step/{ask_step['id']}")
        pg.wait_for_selector("text=Step ")
        # Start the run from this phone, in the app's shape: the step's
        # action opens the run sheet, the sheet's sentence button
        # starts it, and she stays on the step page.
        action_label = r.api("/info")[1]["action_labels"]["generate"]
        pg.click(f"main button:has-text('{action_label}')")
        pg.wait_for_selector("[role='dialog']")
        spa_submit_run(pg)
        # §7.13: the question is asked once, on the job's own screen —
        # no sheet pops up over the step page when the run finishes.
        job = None
        end = time.time() + 30
        while time.time() < end:
            job = next((j for j in r.api("/jobs")[1]["jobs"] if j.get("subject") == asid and j["cmd"] == "generate"), None)
            if job and job["status"] not in ("queued", "running"):
                break
            time.sleep(0.2)
        assert job and job["status"] == "done", job
        pg.wait_for_timeout(600)
        assert pg.locator("[role='dialog']:has-text('Did that work?')").count() == 0, "a sheet asked over the step page"
        shot("28-ask-sheet")
        # On the job page, after its picture is judged, the question is there.
        for s in r.subj(asid)["stills"]:
            if s.get("step") == ask_step["id"] and s["state"] == "pending":
                r.api(f"/subjects/{asid}/stills", {"path": s["path"], "state": "approved"})
        go(f"/jobs/{job['id']}")
        pg.wait_for_selector("h3:has-text('Did that work?')")
        # Answer for the action only: the workflow's Broken mark from
        # the did-that-work step is the Build page's fixture later, and
        # this step's claim is about the action's mark.
        pg.locator("label:has-text('Mark the model too') input[type=checkbox]").uncheck()
        pg.click("button:has-text('It worked')")
        pg.wait_for_selector("text=You said")
        key = f"{ask_type}/{ask_step['id']}/generate"
        assert r.api("/status")[1]["marks"]["actions"][key]["state"] == "working"
        state["working"] = (asid, ask_step)
    if ask_type:
        r.step("a run started from this phone asks on its job page, never in a sheet elsewhere", ask_sheet)

    step_note = "The hood should match the boots."

    def step_marks():
        msid, st = state.get("working") or (sid, prompt_step or pic_step)
        go(f"/subject/{msid}/step/{st['id']}")
        pg.wait_for_selector("text=Step ")
        # Notes live folded at the bottom of the step page (§7.3).
        pg.click("text=Notes on this step")
        pg.fill("textarea[placeholder^='A note about this step']", step_note)
        pg.click("button:has-text('Save the note')")
        pg.wait_for_selector(f"main li:has-text('{step_note}')")
        shot("29-step-marks", full=True)
        # Marks have left the work list (§7.3): no mark chips ride the
        # action rows — but an action marked broken says so on its own
        # row, because that changes what she should do. The row is
        # found by its label first (the primary action stands apart
        # from the list), then marked through the API.
        typ = r.subj(msid)["subject"]["type"]
        labels = r.api("/info")[1]["action_labels"]
        row = next(x for x in r.subj(msid)["steps"] if x["id"] == st["id"])
        cmd = None
        for a in row["actions"]:
            lab = labels.get(a, a)
            if pg.locator(f"main button:has(> span > span:text-is('{lab}'))").count():
                cmd = a
                break
        assert cmd, "the step page lists no runnable action"
        key = f"{typ}/{st['id']}/{cmd}"
        st_code, out = r.api("/status", {"scope": "actions", "key": key, "state": "broken", "note": "E2E: checking the step page says so."})
        assert st_code == 200, out
        go(f"/subject/{msid}/step/{st['id']}")
        pg.wait_for_selector("text=Step ")
        lab = labels[cmd]
        row_el = pg.locator(f"main button:has(> span > span:text-is('{lab}'))")
        assert "Broken" in row_el.inner_text(), "the broken action does not say so on its row"
        shot("35-step-broken", full=True)
        st_code, out = r.api("/status", {"scope": "actions", "key": key, "state": "untested"})
        assert st_code == 200, out
        assert step_note in (sim_root / "BUILD.md").read_text(encoding="utf-8")
    subj_step("the step page lists its actions plainly — no mark chips, a broken action says so — and keeps notes", step_marks)

    def export():
        away()
        r.walk_to(sid, "export")
        r.api(f"/subjects/{sid}/mark", {"reason": plan[1]["id"]})
        go(f"/subject/{sid}/step/export")
        # The redo stands on the panel itself: the Send anyway tick
        # is there from the start, and sending without it is refused
        # in words (§7.3's rule in the panel's shape).
        pg.wait_for_selector("label:has-text('Send anyway')")
        shot("20-export-step", full=True)
        pg.click("button:has-text('Send to the game')")
        pg.wait_for_selector("text=Something needs a redo")
        pg.check("label:has-text('Send anyway') input")
        pg.click("button:has-text('Send to the game')")
        pg.wait_for_selector("text=Sending to the game.", timeout=30000)
        end = time.time() + 30
        while time.time() < end:
            job = next((j for j in r.api("/jobs")[1]["jobs"]
                        if j.get("subject") == sid and j["cmd"] == "export"), None)
            if job and job["status"] == "done":
                break
            time.sleep(0.2)
        assert job and job["status"] == "done", job
        go(f"/subject/{sid}")
        pg.wait_for_selector("text=Every step is done.")
        shot("21-all-done", full=True)
        assert (game_root / load_game(game_root).wip.relative_to(game_root) / "_sim" / "export" / deep / f"{sid}.json").is_file()
    subj_step("Send to the game opens after every step; a redo can be sent anyway", export)

    def guard():
        protected = info.get("protect") or {}
        if not protected:
            return
        gid, acts = next(iter(protected.items()))
        if gid not in {s["id"] for s in r.api("/subjects")[1]["subjects"]}:
            state["seed_protected"](gid, deep)
        r.make(gid, "start")
        rows = r.subj(gid)["steps"]
        target = next((s for s in rows if set(s["actions"]) & set(acts)), None)
        if target is None:
            return
        r.walk_to(gid, target["id"])
        go(f"/subject/{gid}/step/{target['id']}")
        pg.wait_for_selector("text=Step ")
        for a in acts:
            lab = info["action_labels"][a]
            assert not pg.get_by_text(lab, exact=True).count(), f"{lab} shown on a protected subject"
            assert r.api("/jobs", {"cmd": a, "subject": gid, "step": target["id"], "args": {}})[0] == 403
        shot("22-protected-subject")
    r.step("protected subject: its guarded actions are hidden and refused", guard)

    def coverage():
        go("/coverage")
        # The first line reads "N of M slots filled." (§7.9), or the
        # zero-slot explanation on a game that has named none (the
        # starter game is one) — either way the page talks about slots.
        pg.wait_for_function("() => document.querySelector('main').innerText.includes('slots')")
        shot("23-coverage-slots", full=True)
        go("/build")
        pg.wait_for_selector("text=setups marked working")
        build = r.api("/build")[1]
        heads = pg.evaluate("""() => [...document.querySelectorAll('main h2, main h3')]
            .map(h => h.textContent.trim()).filter(Boolean)""")
        # The app groups the build list in its own shape (§7.7): the
        # payload's unwired section splits into its recipe rows and its
        # action rows under their own headings, and the notes section
        # reads "Notes" — the legacy page rendered the payload's sections
        # whole, so the port's first map compared the page's headings to
        # the payload's titles and could never agree. The expected
        # headings are the app's group titles for the state's non-empty
        # groups, in the app's order (Build.tsx).
        secs = {sec["id"]: sec for sec in build["sections"]}

        def sec_rows(sid_: str):
            return secs.get(sid_, {}).get("rows", [])

        unwired = sec_rows("unwired")
        expected = []
        if sec_rows("broken"):
            expected.append("Broken")
        if any(r.get("kind") == "recipe" for r in unwired):
            expected.append("Missing recipes")
        if sec_rows("unmarked"):
            expected.append("Not marked yet")
        if any(r.get("kind") == "unwired" for r in unwired):
            expected.append("Missing actions")
        for sid_, title in (("missing", "Missing workflows"), ("bricks", "Bricks not set up"),
                            ("seams", "Game seams"), ("decide", "Still to decide"),
                            ("notes", "Notes")):
            if sec_rows(sid_):
                expected.append(title)
        assert heads[:len(expected)] == expected, (heads, expected)
        if state.get("broken"):
            assert heads[0].lower().startswith("broken"), heads
        # The readiness line is the page's only count (§7.7.1, C3): no group
        # heading repeats a number.
        for hd in heads:
            assert not any(ch.isdigit() for ch in hd), hd
        if state.get("broken"):
            # A broken row expands in place to the notes that put it there.
            # The row names its setup across two lines — the title's
            # first clause and the model line under it (the app's
            # MarkedRow) — so the fold is found by both parts of the
            # registry label, not by the label whole.
            label = r.api("/info")[1]["registry"]["setups"][state["broken"]["workflow"]]["label"]
            head, _, paren = label.partition(" (")
            pg.locator("main button[aria-expanded]", has_text=head) \
                .filter(has_text=paren.rstrip(")")).first.click()
            pg.wait_for_selector(f"text={broken_note}")
        # Unmarked setups are listed by name on the Build page, each row
        # the door to Model setups, where the setup and its pick live —
        # the list shows the plan; marking itself is Verify's one
        # ritual (§7.7.2, in the app's shape: the row is the door, and
        # it leads to Model setups, not to a second marking surface).
        unmarked = next((sec for sec in build["sections"] if sec["id"] == "unmarked"), None)
        if unmarked and unmarked["rows"]:
            assert pg.locator("a[href='/app/setups']").count() >= len(unmarked["rows"]), \
                "unmarked setups are not listed as Model setups doors"
        # The hardware split headings show only where a section mixes both
        # kinds; a section of one kind shows none — the heading would only
        # repeat over every row. Counted from the payload's own groups.
        want_h4 = sum(1 for sec in build["sections"] if sec["rows"] and len(sec.get("groups") or []) > 1)
        got_h4 = pg.evaluate("() => document.querySelectorAll('main h4').length")
        assert got_h4 == want_h4, (got_h4, want_h4)
        # One row per catalog workflow with no saved file yet. The expected set
        # is derived from the catalog here, not pinned as a count, so saving a
        # workflow (frames-2d and wan2.2-ti2v-5b were the last two, saved with
        # the M7 animation batch) updates this check by itself. An empty set
        # means the section is absent — a healthy area is silent (§7.7.3).
        from depthdriver import shared

        expected_missing = sorted(w["id"] for w in catalog.workflows()
                                  if not w.get("file")
                                  or not (shared("workflows") / w["file"]).is_file())
        missing_sec = next((sec for sec in build["sections"] if sec["id"] == "missing"), None)
        missing_rows = missing_sec["rows"] if missing_sec else []
        assert len(missing_rows) == len(expected_missing), (len(missing_rows), expected_missing)
        if expected_missing:
            labels = {w["id"]: w["label"] for w in catalog.workflows()}
            page_text = pg.locator("main").inner_text()
            for wid in expected_missing:
                title = re.split(r" \(|\. ", labels[wid])[0].strip()
                assert title in page_text, (wid, title)
        shot("24-build-list", full=True)
        # Marking happens on Verify, the one ritual: mark qwen-bf16 there,
        # and the mark lands in /status and rewrites BUILD.md. The wait
        # rides the row itself, as the legacy journey's did — the port's
        # first map waited on the header's words in a form that never
        # stands ("N of M marked" contains no "of marked"), and clicked
        # the page's first "It works" rather than this row's own.
        go("/verify")
        pg.evaluate("""() => document.querySelectorAll('main button[aria-expanded="false"]')
            .forEach(b => b.click())""")
        qlabel = r.api("/info")[1]["registry"]["setups"]["qwen-bf16"]["label"]
        # The row is its card (the legacy row carried its key as a
        # data attribute; the app's card is the rounded panel that
        # holds both the title and the row's buttons — a bare div
        # read lands on the title's inner box, which holds no button).
        vrow = pg.locator("main div.rounded-card", has_text=qlabel).first
        vrow.wait_for(state="attached")
        vrow.evaluate("el => { const d = el.closest('details'); if (d) d.open = true; }")
        vrow.locator("button:has-text('It works')").click()
        pg.wait_for_timeout(600)
        marks = r.api("/status")[1]["marks"]["workflows"]
        assert any(v.get("state") == "working" for v in marks.values()), marks
        shot("36-build-list-marked", full=True)
        text = (sim_root / "BUILD.md").read_text(encoding="utf-8")
        assert text.index("## Broken") < text.index("## Not marked yet") < text.index("## Missing workflows") < text.index("## Game seams")
        assert r.api("/build")[1]["current"], "BUILD.md was not rewritten after a mark"
        go("/setups")
        pg.wait_for_selector("[data-kind='still']")
        still = pg.locator("[data-kind='still']")
        # Each kind is one fold; open it before reaching for a row inside.
        still.locator("button[aria-expanded]").first.click()
        # The pick is the checked radio in the kind's candidate list:
        # choosing zimage-turbo's radio makes it the game's pick, and the
        # fold's header names it.
        still.locator("label:has(input[value='zimage-turbo']) input[type=radio]").click()
        for _ in range(50):
            if r.api("/info")[1]["registry"]["picks"]["still"] == {"id": "zimage-turbo", "by": "game"}:
                break
            pg.wait_for_timeout(200)
        assert r.api("/info")[1]["registry"]["picks"]["still"] == {"id": "zimage-turbo", "by": "game"}
        assert "Z-Image Turbo" in still.locator("button[aria-expanded]").first.inner_text()
        shot("37-model-picker-picked", full=True)
        lora_fold = pg.locator("[data-kind='loras']")
        assert lora_fold.count() == 1, "Setups page lacks the LoRA row"
        lora_fold.locator("button[aria-expanded]").first.click()
        assert "Takes a LoRA" in lora_fold.inner_text()
        for lora in r.api("/info")[1]["registry"]["loras"]:
            assert lora["name"] in lora_fold.inner_text(), "Setups page lacks the lock's LoRA"
        lora_fold.locator("input[placeholder^='e.g.']").fill("e2e-added.safetensors")
        lora_fold.locator("input[type=number]").fill("0.6")
        lora_fold.locator("button:has-text('Add')").click()
        pg.wait_for_selector("text=e2e-added.safetensors")
        assert any(l["name"] == "e2e-added.safetensors" for l in r.api("/info")[1]["registry"]["loras"])
        # Remove the added LoRA by its own row's button, and the fold's
        # own text is the wait's target, not a fixed pause.
        lora_fold.locator("div:has(> button:text-is('Remove'))", has_text="e2e-added.safetensors").locator("button:text-is('Remove')").click()
        pg.wait_for_function("""() => {
          const fold = document.querySelector('[data-kind="loras"]');
          return fold && !fold.textContent.includes('e2e-added.safetensors');
        }""")
        assert "e2e-added.safetensors" not in lora_fold.inner_text()
        shot("50-lora-card", full=True)
        pack_fold = pg.locator("[data-kind='style-pack']")
        assert pack_fold.count() == 1, "Setups page lacks the style pack row"
        pack_fold.locator("button[aria-expanded]").first.click()
        assert "Pixel art" in pack_fold.inner_text(), "Setups page lacks the shipped pixel-art pack"
        # The pack option is named by its label, as the legacy journey
        # read it: the app's radio value carries id@version, so a
        # value read finds no such input.
        pack_fold.locator("label:has-text('Pixel art') input[type=radio]").click()
        pg.wait_for_selector("text=Preview: crisp")
        assert r.api("/info")[1]["registry"]["pack"]["id"] == "pixel-art"
        # The pack's suggested setups say so in the kind's candidate list,
        # not only on the pack row. The page's folds are an accordion —
        # opening the pack fold closed this one — so open it again
        # before reading, as the legacy journey's open_fold did.
        still_head = still.locator("button[aria-expanded]").first
        if still_head.get_attribute("aria-expanded") == "false":
            still_head.click()
        assert "Suggested by" in still.locator("label:has(input[value='qwen-int8'])").inner_text()
        shot("51-pack-card", full=True)
        # Re-opening the still fold closed this one (the same
        # accordion), so open it again before the clear.
        pack_head = pack_fold.locator("button[aria-expanded]").first
        if pack_head.get_attribute("aria-expanded") == "false":
            pack_head.click()
        pack_fold.locator("label:has-text('No pack') input[type=radio]").click()
        # The fold's header names the pick, so it is the wait's target:
        # it reads "No pack" only once the clear has landed and redrawn.
        for _ in range(50):
            if r.api("/info")[1]["registry"]["pack"] is None:
                break
            pg.wait_for_timeout(200)
        assert r.api("/info")[1]["registry"]["pack"] is None
        assert "Preview: crisp" not in pack_fold.inner_text()
        go("/setups")  # reloads, so the pick must survive a fresh /info
        pg.wait_for_selector("[data-kind='still']")
        assert "Z-Image Turbo" in pg.locator("[data-kind='still'] button[aria-expanded]").first.inner_text()
        go("/jobs")
        pg.wait_for_selector("main a[href^='/app/jobs/']")
        shot("25-work-list")
    r.step("coverage: game slots; the Build page (list Broken first, mark a setup on Verify, pick on Model setups); work list", coverage)

    def recipe_door():
        # §7.7.4's "open the recipe" door (#497): the first missing recipe on
        # the Build list expands in place with its panel, the panel says
        # there is none yet, and creating it from the starter recipe takes
        # the row off the list and makes the read serve the new words.
        # (Refusals — a save the loader would not accept — are pinned by
        # the unit tests; a browser 400 would be recorded as a page
        # problem here by design.)
        build = r.api("/build")[1]
        rows = [row for sec in build["sections"] for row in sec["rows"]
                if row.get("kind") == "recipe" and row.get("type") and row.get("step")]
        if not rows:
            return  # this game has every recipe it needs; nothing to open
        row = rows[0]
        go("/build")
        pg.wait_for_selector("text=setups marked working")
        fold = pg.locator("main button[aria-expanded]", has_text=row["label"]).first
        fold.click()
        pg.locator("main button:has-text('Open the recipe')").first.click()
        panel = pg.locator("main div", has_text="This step has no recipe yet.").last
        panel.get_by_text("This step has no recipe yet.").wait_for()
        box = pg.locator("main textarea").first
        box.fill(box.input_value().replace('prompt: ""', 'prompt: "One figure, front view, full body."'))
        pg.locator("main button:has-text('Create the recipe')").click()
        pg.wait_for_selector("text=The words it fills the run form with")
        assert "One figure, front view, full body." in pg.locator("main").inner_text()
        shot("52-recipe-sheet")
        pg.wait_for_timeout(600)
        code, out = r.api(f"/recipes/{row['type']}/{row['step']}")
        assert code == 200 and out["recipe"]["exists"], out
        assert out["recipe"]["prompt"] == "One figure, front view, full body."
        build = r.api("/build")[1]
        left = [x for sec in build["sections"] for x in sec["rows"]
                if x.get("kind") == "recipe" and x.get("type") == row["type"] and x.get("step") == row["step"]]
        assert not left, left
    r.step("build: a missing recipe opens in its panel and is created from the starter", recipe_door)

    def verify():
        before = r.api("/verify")[1]
        assert before["pending"], "nothing pending to verify"
        go("/verify")
        pg.wait_for_selector(f"text={before['checked']} of {before['total']} marked")
        assert f"{before['checked']} of {before['total']} marked" in pg.locator("main").inner_text()
        # The rows stand in folded groups; open them all, and every
        # pending row offers its It works.
        pg.evaluate("""() => document.querySelectorAll('main button[aria-expanded="false"]')
            .forEach(b => b.click())""")
        pg.wait_for_timeout(300)
        assert pg.locator("main button:has-text('It works')").count() == len(before["pending"]), \
            (pg.locator("main button:has-text('It works')").count(), len(before["pending"]))
        shot("38-verify", full=True)
        pg.locator("main button:has-text('It works')").first.click()
        pg.wait_for_selector(f"text={before['checked'] + 1} of {before['total']} marked")
        after = r.api("/verify")[1]
        assert after["checked"] == before["checked"] + 1, (before, after)
        assert len(after["pending"]) == len(before["pending"]) - 1
        assert after["pending"][0]["key"] != before["pending"][0]["key"]
        assert r.api("/build")[1]["counts"]["working"] >= 1, "the Build list did not move"
        shot("39-verify-checked", full=True)
    r.step("verify: confirm one check, the count moves and the Build list updates", verify)

    def _page_setup(holder):
        # On the SPA (issue #915): the surface is /app/smoke, and the
        # corrected spec (C1/C2) changed the landing's shape — the
        # results area stands on the landing itself (no separate
        # browse view behind a selection), the top area starts
        # expanded, the verdict sentence carries only its §7.11
        # clauses (the reviewed/skipped/can't-run counts live on the
        # chips and in the pools), and the Completed/Everything
        # select actions are gone — selection is the chips' own
        # toggles plus "Show everything". Every derived expectation
        # below still comes from the API's own rows, bucketed the
        # way the page buckets them.
        data = r.api("/smoke")[1]
        assert data["total"] > 0, "no smoke cases listed"
        assert data["covered"] == 0, "practice mode claims a real smoke run"
        all_rows = data["workflows"] + data["actions"] + (data.get("territory") or []) + (data.get("ops") or [])

        def bucket(rw):
            e = rw.get("entry")
            review = (e or {}).get("review") or {}
            if rw["state"] == "fail":
                return "failed"
            # Staleness is decided before any flag is read (issue
            # #646): a stale case's evidence is superseded — it is
            # owed a run, not a review, whatever its last run did.
            if rw["state"] == "stale":
                return "stale"
            if (rw.get("flagged") or 0) > 0 or rw["state"] == "unjudged" or (
                    rw.get("entry_current") and review.get("outcome") in ("fail", "unparseable")):
                return "look"
            if rw["state"] in ("pass", "workflow-only"):
                return "passed"
            if rw["state"] == "skipped":
                return "skipped"
            if rw["state"] in ("missing", "not-wired"):
                return "cantrun"
            return "notrun"

        counts = {b: 0 for b in ("passed", "failed", "look", "stale", "notrun", "skipped", "cantrun")}
        for rw in all_rows:
            counts[bucket(rw)] += 1
        total = len(all_rows)
        eyes = sum(1 for rw in all_rows if bucket(rw) in ("failed", "look")
                   and not rw.get("review") and not rw.get("proof_failed"))
        still = counts["notrun"] + counts["stale"]

        return {"data": data, "all_rows": all_rows, "counts": counts, "total": total, "eyes": eyes, "still": still}

    _page_holder = {}
    _page = staged(_page_holder, _page_setup)

    def page_header():
        ctx = _page()
        still = ctx["still"]
        spa_goto(pg, base)
        # The one-glance status stands at the very top (issue #581):
        # practice owes every unrun case a run and no watcher ever
        # runs there, so the watcher line reads as the owed count —
        # the SPA's waiting form in practice — and no watcher-alive
        # dot stands (there is no heartbeat in practice). In the
        # single-line header (issue #1066) the practice owed
        # sentence rides the status flyout: the ticker that relays
        # the watcher line in a live studio is absent in practice
        # by the shell's design, and the flyout is the one place
        # practice carries the line. The owed
        # count decomposes on the line (issues #1042, #1052): each
        # part stands exactly while its own count is non-zero — the
        # out-of-date or not-run-yet part, the failed-and-will-be-
        # run-again part — so the expected line is built by the
        # same rule from the rows' own states, and the read stays
        # exact in every mix this seed could stand in.
        owed = sum(1 for rw in ctx["all_rows"]
                   if rw["state"] in ("never", "stale", "fail", "interrupted", "no-prompt"))
        rerun = owed - still
        owed_parts = []
        if still:
            owed_parts.append(f"the {still} out of date or not run yet")
        if rerun:
            owed_parts.append(f"{rerun} that failed and will be run again")
        want_watcher = f"{owed} owed a run"
        if owed_parts:
            want_watcher += " — " + ", and ".join(owed_parts)
        want_watcher += "."
        # The header lands as ONE line (issue #1066): the status
        # button relaying the progress, the bar, the Filters and
        # Settings toggles — no flyout open, no panel open, the
        # filter chips nowhere until summoned, and the cases stand
        # on the first screen.
        assert pg.locator(".smoke-status-btn").get_attribute("aria-expanded") == "false"
        assert pg.locator(".smoke-status-flyout").count() == 0, \
            "the status flyout stands open on the landing"
        assert pg.locator(".smoke-filters").count() == 0, \
            "the filter chips stand on the landing, behind no toggle"
        spa_open_status(pg)
        watcher = pg.locator(".smoke-status-flyout .smoke-watcher-line").inner_text()
        assert watcher == want_watcher, watcher
        assert pg.locator(".smoke-watcher-dot").count() == 0, \
            "a watcher-alive dot stands in practice, where no watcher runs"
        spa_open_panel(pg, "Filters")
        assert pg.locator(".smoke-filters").is_visible(), \
            "the filter chips do not stand once Filters is opened"

    def page_landing_surface():
        ctx = _page()
        data = ctx["data"]
        # The landing carries the whole surface (C1): with nothing
        # run and nothing flagged, no review node stands — and the
        # population stands in the results area on the landing
        # itself, not behind a category selection.
        assert pg.locator(".smoke-review-node").count() == 0, \
            "a review node stands with nothing needing eyes"
        landing_rows = pg.locator(".smoke-view .smoke-row").count() \
            + pg.locator(".smoke-view .compare-cell").count()
        assert landing_rows >= data["total"], (landing_rows, data["total"])
        # No mesh review has run here, so the reviewer reliability
        # readout (issue #800) stands nowhere: no reviewer line in
        # the header's counts, and no corroboration words on any face.
        assert data["reviewers"] == [], "practice mode claims a mesh review record"
        assert pg.locator(".smoke-reviewers-line").count() == 0, \
            "a reviewer reliability line stands with no reviews on record"
        smoke_browse_all(pg)

    def page_results_head():
        ctx = _page()
        # The results area names itself and its selection in its
        # head: everything stands, grouped by method.
        head = pg.locator(".smoke-browse-head")
        assert head.count() == 1, "the results area has no head"
        assert head.locator("h3").inner_text() == "Every case", head.inner_text()
        assert "on" in (head.locator("button.chip", has_text="By method")
                       .get_attribute("class") or "").split(), \
            "the results do not stand grouped by method"
        pg.locator("details.smoke-cat").evaluate_all(
            "els => els.forEach(d => { d.open = true; })")
        # Badges render in capitals (the studio's badge style), so compare loosely.
        assert "not run yet" in pg.locator(".smoke-surface").inner_text().lower(), \
            "practice smoke page does not show the not-run state"

    def page_groups():
        ctx = _page()
        total = ctx["total"]
        # Cases that share one ask sit in a comparison group: every still
        # case under one group, its shared ask shown once for all of them,
        # one grid cell per member. A case whose ask is unique in its kind
        # (the inpaint case) keeps a plain row — the partition read below
        # accounts for every case exactly once: a group's declared members
        # stand as its cells, and every other case stands as a plain row.
        grp = pg.locator("details.smoke-group", has_text="red glass potion bottle")
        assert grp.count() == 1, "the still cases are not in one comparison group"
        assert grp.evaluate("d => d.open"), "the first comparison group does not start open"
        cells = grp.locator(".compare-cell").count()
        assert cells >= 2, cells
        declared = int(grp.locator(":scope > summary").inner_text().split(" ")[0])
        assert declared == cells, (declared, cells)
        # The group's own prompt fold carries the shared ask, once.
        area = grp.locator(":scope > details.smoke-prompt-area")
        assert area.count() == 1
        if area.evaluate("d => d.open") is False:
            spa_tap(area.locator(":scope > summary"))
        assert area.inner_text().count("red glass potion bottle") == 1, \
            "the shared ask is not shown exactly once for the group"
        assert pg.locator("details.smoke-group").count() >= 2, \
            "the edit cases are not in a comparison group of their own"
        partition = pg.evaluate("""() => {
            const groups = [...document.querySelectorAll('.smoke-view details.smoke-group')];
            let declared = 0;
            for (const g of groups)
                declared += parseInt(g.querySelector(':scope > summary').textContent, 10);
            const standalone = document.querySelectorAll(
                '.smoke-view .smoke-row:not(.smoke-group .smoke-row)').length;
            const cells = document.querySelectorAll('.smoke-view .compare-cell').length;
            return { declared, standalone, cells };
        }""")
        assert partition["declared"] == partition["cells"], partition
        assert partition["declared"] + partition["standalone"] == total, \
            (partition, total)
        # A group member is its cell: face and ask, and nothing else
        # on show — the record and the notes sit behind folds a run
        # earns. Practice has no runs and no notes, so there is no
        # record to fold yet: the cell carries no record fold and no
        # actions fold at all. (Notes reached and used inside an
        # expanded member are exercised in real mode, on a result.)
        assert grp.locator("details.smoke-record, details.smoke-actions-area").count() == 0, \
            "a member with nothing on record carries a record or actions fold"
        # No case here has a result (practice mode), so no row offers the
        # note/flag form: a note is written about a run, and the flag's
        # words ("the checks passed this, but it is wrong") would state
        # something untrue on a row where no check has run — the form
        # waits for a run (UX audit F1). The write/flag/count flow itself
        # is exercised in real mode, on a case with a run on record.
        assert pg.locator(".smoke-surface textarea.note-input").count() == 0, \
            "a row with no result offers the note form"
        assert pg.get_by_role("button", name="Add a note").count() == 0, \
            "a row with no result offers the note form"
        pg.screenshot(path=str(shots / "52-smoke.png"), full_page=True)

    def page_accounting():
        ctx = _page()
        data = ctx["data"]
        counts = ctx["counts"]
        total = ctx["total"]
        eyes = ctx["eyes"]
        still = ctx["still"]
        # This step reads the whole standing header (issue
        # #1066): the verdict in the status flyout, the chips in
        # the Filters panel — open both first.
        spa_open_status(pg)
        spa_open_panel(pg, "Filters")
        # The header is one accounting (issue #581): the verdict line's
        # numbers, the combined bar's segments and the category toggles
        # all count the same rows through the one partition — every case
        # in exactly one category, the counts summing to the total. The
        # old single-fill bar stays off the page (its two proportions
        # read as one scale and mapped to no decision — Vira had it
        # removed, 2026-12-08). Queued stands nowhere in the drawer
        # (issue #1048): the figure #604 placed beside the chips
        # counted the still-to-run subset a second time, so a reader
        # adding the pills got more cases than there are; round 6
        # removed it — the subset is stated on the watcher line, and
        # the drawer's pills are the partition alone.
        # The still-to-run clause names its frame (issue #1050):
        # the figure is the owed set's not-run + out-of-date part,
        # and the clause says so — the subset relation stands in
        # the line instead of being reverse-engineered from the
        # watcher line's list. Owed is counted from the rows' own
        # states, the CLI's owed set (never, stale, fail,
        # interrupted, no-prompt).
        owed = sum(1 for rw in ctx["all_rows"]
                   if rw["state"] in ("never", "stale", "fail", "interrupted", "no-prompt"))
        if not eyes and not counts["failed"] and not still and not counts["cantrun"]:
            want_verdict = f"All clear — {counts['passed']} of {total} cases passing."
        else:
            parts = [f"{counts['passed']} of {total} passing"]
            if eyes:
                parts.append(f"{eyes} need your eyes")
            if still:
                parts.append(f"{still} still to run of the {owed} owed")
            want_verdict = "Not proven yet — " + " · ".join(parts) + "."
        want_verdict += " Practice — nothing here ran on a PC."
        # The verdict line no longer keys the bar's colours in its
        # own words (issues #1048, #1050, #1052 carried the key
        # there): the key moved onto the bar itself (issue #1066) —
        # each segment answers for its own colour, asserted with
        # the segments below.
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert verdict == want_verdict, (verdict, want_verdict)
        assert "In the bar" not in verdict, verdict
        assert pg.locator(".smoke-toparea .bar").count() == 0, \
            "a single-fill bar is encoding the header counts again"
        assert pg.locator(".aggbar").count() == 1, "the combined bar is missing from the header"
        # The bar follows the aggregate pattern (design §3, issue
        # #1039): a coloured segment for every category with a result,
        # standing always, in the categories' order — and the
        # not-run-yet share as the empty track, so the coloured
        # widths sum to the share that has run, not 100%. Every
        # segment is a button now (issue #1066), the track included
        # (a transparent segment occupying its share, so the track
        # can answer like every other part), and a segment stands
        # exactly while its count stands — the colour key's own rule.
        seg_want = [(cls, k, counts[k]) for cls, k in
                    (("seg-ok", "passed"), ("seg-fail", "failed"), ("seg-warn", "look"),
                     ("seg-stale", "stale"), ("seg-track", "notrun"),
                     ("seg-skip", "skipped"), ("seg-cant", "cantrun")) if counts[k]]
        segs = pg.locator(".aggbar > button").all()
        assert [s.get_attribute("class") for s in segs] == [cls for cls, _, _ in seg_want], \
            "the bar's segments are not the standing categories in order"
        widths = [float((s.get_attribute("style") or "width: 0%").split(":")[1].strip().rstrip("%;"))
                  for s in segs]
        assert all(abs(w - 100.0 * n / total) < 0.6 for w, (_, _, n) in zip(widths, seg_want)), widths
        coloured = sum(w for (cls, _, _), w in zip(seg_want, widths) if cls != "seg-track")
        assert abs(coloured - 100.0 * (total - counts["notrun"]) / total) < 0.6, \
            f"the bar's coloured share is not the resulted share: {widths}"
        # The colour key, per segment (issue #1066): every standing
        # segment's tooltip is its key clause with its count — the
        # sentence the verdict line used to carry (issues #1048,
        # #1050, #1052), one clause at a time now, in the key's own
        # phrasing — and hovering a segment shows its words.
        tip_want = {"passed": "Green is passed", "failed": "Red is failed",
                    "look": "Solid orange is needs a look",
                    "stale": "Woven orange is out of date",
                    "notrun": "Not run yet", "skipped": "Grey is skipped",
                    "cantrun": "Pale grey is can't run"}
        for seg, (_, k, n) in zip(segs, seg_want):
            assert seg.get_attribute("aria-label") == f"{tip_want[k]} · {n}", \
                (k, seg.get_attribute("aria-label"))
        if segs:
            segs[0].hover()
            pg.wait_for_selector(".smoke-bar-tip")
            _, k0, n0 = seg_want[0]
            assert pg.locator(".smoke-bar-tip").inner_text() == f"{tip_want[k0]} · {n0}", \
                pg.locator(".smoke-bar-tip").inner_text()
        # The chips carry the partition's counts — the ones that
        # stand. A chip stands only while its category holds a
        # case (issue #1048), so the assertion runs both ways:
        # a held category's chip carries its count, an empty
        # category takes no chip at all, and the standing chips'
        # counts sum to the total — the drawer holds no second
        # counting of any subset. The Completed and Everything
        # select actions the legacy fields carried are gone under
        # the corrected spec (C2) — the chips are the selection,
        # exercised below.
        chips = pg.inner_text(".smoke-filters")
        chip_sum = 0
        for word, k in (("Passed", "passed"), ("Failed", "failed"), ("Needs a look", "look"),
                        ("Out of date", "stale"), ("Not run yet", "notrun"),
                        ("Skipped", "skipped"), ("Can't run", "cantrun")):
            if counts[k]:
                assert f"{word} · {counts[k]}" in chips, f"the {word} toggle does not carry its count"
                chip_sum += counts[k]
            else:
                assert pg.locator(".smoke-filters button", has_text=word).count() == 0, \
                    f"the empty {word} category still takes a chip"
        assert chip_sum == total, (chip_sum, total)
        assert "Queued" not in chips, "the Queued figure stands in the drawer again"
        assert pg.locator(".smoke-queued").count() == 0, "the Queued figure is back"
        pg.screenshot(path=str(shots / "52c-smoke-filters.png"), full_page=True)

    def page_toggles():
        ctx = _page()
        data = ctx["data"]
        counts = ctx["counts"]
        spa_open_panel(pg, "Settings")
        head = pg.locator(".smoke-browse-head")
        # The drawer's states are carried in the open (issue
        # #1050): a boolean toggle that is on carries a filled
        # dot — present or absent, never a state word (the word
        # stays cut, issue #1048) — so its state can be read by
        # someone who has never seen its off state, against no
        # counterpart. Both booleans stand on here (nothing in
        # this scenario touches them before this step); the Shared
        # frame toggle is exercised off and back on, and restored.
        def bool_chip(word):
            return pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                              has_text=word)

        for word in ("Reference pictures", "Shared frame"):
            assert bool_chip(word).get_attribute("aria-pressed") == "true", word
            assert bool_chip(word).locator(".smoke-chip-dot").count() == 1, \
                f"the on {word} toggle carries no dot"
        spa_tap(bool_chip("Shared frame"))
        for _ in range(24):
            if bool_chip("Shared frame").locator(".smoke-chip-dot").count() == 0:
                break
            pg.wait_for_timeout(250)
        assert bool_chip("Shared frame").get_attribute("aria-pressed") == "false"
        assert bool_chip("Shared frame").locator(".smoke-chip-dot").count() == 0, \
            "the off Shared frame toggle still carries its dot"
        spa_tap(bool_chip("Shared frame"))
        for _ in range(24):
            if bool_chip("Shared frame").locator(".smoke-chip-dot").count() == 1:
                break
            pg.wait_for_timeout(250)
        assert bool_chip("Shared frame").get_attribute("aria-pressed") == "true", \
            "the Shared frame toggle did not come back on"
        spa_open_panel(pg, "Filters")
        # The chips drive what is listed. A chip stands only for
        # a category that holds a case (issue #1048), and in
        # practice that is Not run yet alone — every case here is
        # unrun — so the toggle exercise runs on that chip: on,
        # the head names the selection; "Show everything" clears
        # it; on and off again returns to everything the same way.
        # The empty-list state this step used to reach through a
        # zero-count chip is reached through the find box now —
        # the route to it that remains — and reads the same words
        # over the same empty page. (Left showing everything at
        # the end: the selection is a page state, and the steps
        # after this one read the full page.)
        def chip(word):
            return pg.locator(".smoke-filters button", has_text=word)

        def head_is_everything():
            for _ in range(24):
                if head.locator("h3").inner_text() == "Every case":
                    return True
                pg.wait_for_timeout(250)
            return False

        assert chip("Failed").count() == 0 and chip("Passed").count() == 0, \
            "a zero-count category still takes a chip"
        # A filter chip reports its pressed state like the
        # boolean toggles do (issue #1050): unpressed while
        # nothing is selected, pressed while its selection
        # stands, unpressed again when the selection clears.
        assert chip("Not run yet").get_attribute("aria-pressed") == "false"
        spa_tap(chip("Not run yet"))
        for _ in range(24):
            if head.locator("h3").inner_text() == "Not run yet":
                break
            pg.wait_for_timeout(250)
        assert head.locator("h3").inner_text() == "Not run yet", \
            "the Not run yet toggle did not name its selection in the head"
        assert chip("Not run yet").get_attribute("aria-pressed") == "true"
        pg.locator("details.smoke-group", has_text="red glass potion bottle").wait_for()
        spa_tap(pg.locator(".smoke-browse-head button", has_text="Show everything"))
        pg.locator("details.smoke-group", has_text="red glass potion bottle").wait_for()
        assert head_is_everything(), "Show everything did not clear the selection"
        assert chip("Not run yet").get_attribute("aria-pressed") == "false"
        spa_tap(chip("Not run yet"))
        spa_tap(chip("Not run yet"))
        assert head_is_everything(), "toggling the chip off did not return to everything"
        find = pg.locator(".smoke-find input")
        find.fill("words no case carries")
        pg.wait_for_selector("text=No case matches — loosen the find words or show everything.")
        assert pg.locator(".smoke-view details.smoke-group").count() == 0, \
            "the empty find left case groups on the page"
        assert pg.locator(".smoke-view .smoke-row").count() == 0, \
            "the empty find left case rows on the page"
        find.fill("")
        pg.locator("details.smoke-group", has_text="red glass potion bottle").wait_for()
        assert head_is_everything()

    def page_setups_states():
        ctx = _page()
        go("/setups")
        pg.wait_for_selector("text=This PC:")
        # Every kind is one fold; open them all, as a person checking the
        # states would, before reading the page's text.
        pg.evaluate("""() => document.querySelectorAll('[data-kind] > button[aria-expanded="false"]')
            .forEach(b => b.click())""")
        picker_text = pg.locator("main").inner_text().lower()
        # Derive which smoke states the setups page should show from the
        # API's own per-setup states instead of assuming a setup lacks a
        # case: which workflows are saved changes as workflows land
        # (frames-2d was the last unsaved one), and the page must match
        # the states either way — stated once at the top when every setup
        # shares one state, badged per candidate when they differ (§7.8.4).
        states = {s["smoke"]["state"] for s in r.api("/info")[1]["registry"]["setups"].values()
                  if s.get("smoke")}
        assert ("not run yet" in picker_text) == ("never" in states), \
            "the setups page does not show the not-run-yet smoke state"
        assert ("can't run" in picker_text) == ("missing" in states), \
            "the setups page's can't-run state does not match the API's states"
        shot("53-build-setups-smoke", full=True)

    r.step('smoke: the header lands as one line, and the watcher line in its flyout counts what practice owes', page_header)
    r.step('smoke: the landing carries the whole surface — no review node, every case standing, no reviewer line', page_landing_surface)
    r.step('smoke: the results area names itself, stands grouped by method, and shows the not-run state', page_results_head)
    r.step('smoke: cases that share one ask sit in a comparison group, and the partition accounts for every case once', page_groups)
    r.step('smoke: the header is one accounting — verdict, bar and toggles count the same partition', page_accounting)
    r.step('smoke: the toggles drive what is listed, and Show everything clears the selection', page_toggles)
    r.step('smoke: the setups page shows the states the API derives', page_setups_states)

    def _resolve_setup(holder):
        # A flagged note is closed out from the page: mark it done with an
        # account of what was done, and it leaves the outstanding count
        # while staying on the entry with its resolution showing. The flag
        # is left through the API (the same store the page writes), so the
        # step stands on its own; the resolving itself is done in the page.
        # On the SPA (issue #915): the flagged case stands in the review
        # node; its notes live in the standing case's actions area,
        # behind the notes history fold. The resolve form's confirm is
        # "Close it out" (the legacy "Mark it done" wording is gone),
        # and the resolution stands as "Closed out by … — {words}"
        # (the legacy "Addressed:" wording is gone with it). The page
        # redraws itself as data lands, so the exchange is driven with
        # locators that re-resolve, the API poll is the arbiter, and
        # the whole exchange retries if it missed — the legacy step's
        # own discipline, carried over.
        data = r.api("/smoke")[1]
        before = data["flagged"]
        case = next(row["case"] for row in data["workflows"] if row.get("case"))
        label = next(row["label"] for row in data["workflows"] if row.get("case") == case)
        st, out = r.api("/smoke/notes", {"case": case, "flagged": True,
                                         "text": "A flag left by the resolve step, to be marked done."})
        assert st == 200, out
        return {"before": before, "case": case, "label": label}

    _resolve_holder = {}
    _resolve = staged(_resolve_holder, _resolve_setup)

    def resolve_exchange():
        ctx = _resolve()
        before = ctx["before"]
        label = ctx["label"]
        spa_goto(pg, base)
        # The flagged case stands parked in the Flagged band, out
        # of the review queue (issue #1691): her unresolved flag is
        # itself the park, and the disposition is made where the
        # case rests — on its own face in the band.
        def parked():
            band = spa_pool(pg, "Flagged")
            assert band is not None, "the flagged case does not stand in the Flagged band"
            if band.evaluate("d => d.open") is False:
                spa_tap(band.locator(":scope > summary"))
            return band.locator(".smoke-row",
                                 has=pg.locator(f'b:text-is("{label}")')).first

        item = parked()
        item.wait_for()
        pg.wait_for_selector("text=A flag left by the resolve step, to be marked done.",
                             state="attached")
        words = "Looked again at game size: the pose reads fine — answered, not a fault."

        def exchange():
            it = parked()
            spa_open_item(it)
            block = it.locator(".smoke-notes").first
            spa_tap(block.get_by_role("button", name="Mark done").first)
            box = block.locator("textarea").first
            box.wait_for()
            box.fill(words)
            spa_tap(block.get_by_role("button", name="Close it out"))

        for attempt in range(3):
            exchange()
            for _ in range(20):
                data = r.api("/smoke")[1]
                if data["flagged"] == before:
                    break
                pg.wait_for_timeout(500)
            if data["flagged"] == before:
                break
            if attempt == 2:
                raise AssertionError("the resolve never landed")
            pg.wait_for_selector("text=A flag left by the resolve step, to be marked done.",
                                 state="attached")
        data = r.api("/smoke")[1]
        assert data["flagged"] == before, \
            f"the resolved flag still counts as outstanding ({before} -> {data['flagged']})"

    def resolve_record():
        ctx = _resolve()
        label = ctx["label"]
        # The case leaves the queue, and its record stands in the
        # results area: the note stays as history, its resolution
        # showing with it.
        for _ in range(24):
            if pg.locator(".smoke-review-node").count() == 0:
                break
            pg.wait_for_timeout(250)
        row = spa_item(pg, label)
        spa_open_item(row)
        text = row.inner_text()
        assert "a flag left by the resolve step, to be marked done." in text.lower(), \
            "the resolved note vanished instead of staying as history"
        assert "Closed out by" in text and "Looked again at game size" in text, text
        pg.screenshot(path=str(shots / "52c-smoke-resolved.png"), full_page=True)

    r.step('smoke resolve: a flag marked done leaves the count and keeps its resolution', resolve_exchange)
    r.step('smoke resolve: the resolved note stays as history, its resolution showing with it', resolve_record)

    def live_smoke():
        # The pages keep themselves up to date while open: a change
        # made somewhere else — here, through the API, standing in for
        # the watcher or another window — shows up without a reload,
        # and nothing the person is doing on the page is disturbed by
        # the update. On the SPA (issue #915) the Smoke surface
        # re-renders in place off its live feed; the legacy shell's
        # fold-chevron styling has no counterpart on the SPA's
        # summaries (they are plain styled headings), so that one
        # styling read is not carried over — the folds themselves,
        # and their surviving the update, are.
        data = r.api("/smoke")[1]
        case = next(row["case"] for row in data["workflows"] if row.get("case"))
        label = next(row["label"] for row in data["workflows"] if row.get("case") == case)
        spa_goto(pg, base)
        smoke_browse_all(pg)
        pg.wait_for_selector("details.smoke-cat")
        pg.evaluate("window.__liveMark = 1")
        # The cases sit in collapsible categories by what they test.
        cats = pg.locator("details.smoke-cat")
        assert cats.count() >= 3, "the smoke cases are not grouped into categories"
        summaries = cats.locator(":scope > summary").all_inner_texts()
        assert any(s.startswith("Pictures") for s in summaries), summaries
        # A category opened by hand must still be open after the update lands.
        hand = None
        for i in range(cats.count()):
            if cats.nth(i).evaluate("d => d.open") is False:
                hand = i
                break
        assert hand is not None, "every category starts open; nothing to open by hand"
        spa_tap(cats.nth(hand).locator(":scope > summary"))
        assert cats.nth(hand).evaluate("d => d.open"), "the category would not open by hand"
        # The same for a comparison group's prompt fold opened by hand.
        grp = pg.locator("details.smoke-group").first
        grp.wait_for()
        area = grp.locator(":scope > details.smoke-prompt-area")
        if area.evaluate("d => d.open") is False:
            spa_tap(area.locator(":scope > summary"))
        assert area.evaluate("d => d.open"), "the group's prompt fold would not open by hand"
        # The note about to arrive lands on the first workflow case
        # flagged, by the person: it parks the case in the Flagged
        # band when the update lands (issue #1691), its notes on its
        # face there — opened below, the way a person reading that
        # case has it.
        st, out = r.api("/smoke/notes", {"case": case, "text": "A note from another window, arriving on its own.", "flagged": True})
        assert st == 200, out
        # Attached, not visible: the arriving note's words are on the
        # page when the update lands; the fold-opening below puts
        # them on show.
        pg.wait_for_selector("text=A note from another window, arriving on its own.", state="attached", timeout=60000)
        assert pg.evaluate("window.__liveMark") == 1, "the page reloaded instead of updating in place"
        assert cats.nth(hand).evaluate("d => d.open"), "the update closed a fold the person had opened"
        assert area.evaluate("d => d.open"), "the update closed a prompt fold the person had opened"
        # Words half-typed no longer hold an update back — and are never
        # redrawn over either: a note open in its editor reopens across
        # the redraw with the edited words, focus and caret intact, and
        # typing carries on through the refresh. (Measured in this
        # harness, a change made through the API lands on the open SPA
        # page on its 30-second refetch beat — the live socket does
        # not invalidate sooner here — so the arrival waits below run
        # to 60 seconds; the claim is unchanged: the change shows up
        # on its own, without a reload. The new-note box's own
        # draft rides the same machinery and is exercised in real mode:
        # since the F1 fix a practice row has no result and so carries
        # no new-note box — the editor is the draft surface here.)
        band = spa_pool(pg, "Flagged")
        assert band is not None, "the flagged case does not stand in the Flagged band"
        if band.evaluate("d => d.open") is False:
            spa_tap(band.locator(":scope > summary"))
        item = band.locator(".smoke-row",
                            has=pg.locator(f'b:text-is("{label}")')).first
        item.wait_for()
        spa_open_item(item)
        block = item.locator(".smoke-notes").first
        spa_tap(block.get_by_role("button", name="Edit").first)
        ebox = block.locator("textarea.note-input")
        ebox.wait_for()
        ebox.evaluate("el => { el.focus(); el.setSelectionRange(el.value.length, el.value.length); }")
        pg.keyboard.type(" — edited while updates land")
        st, out = r.api("/smoke/notes", {"case": case, "text": "A third note, posted while a note was being edited.", "flagged": False})
        assert st == 200, out
        item.locator("text=A third note, posted while a note was being edited.").first.wait_for(timeout=60000)
        assert ebox.input_value().endswith(" — edited while updates land"), \
            "an update overwrote words being edited in a note"
        assert ebox.evaluate("el => document.activeElement === el"), "the update stole focus from the note editor"
        spa_tap(block.get_by_role("button", name="Cancel").first)
        pg.screenshot(path=str(shots / "54-smoke-live.png"), full_page=True)

    def live_other_pages():
        # Verify keeps up the same way: a mark made through the API moves
        # the count on the open page.
        before = r.api("/verify")[1]
        assert before["pending"], "nothing pending to verify"
        go("/verify")
        pg.wait_for_selector(f"text=of {before['total']} marked")
        pg.evaluate("window.__liveMark = 1")
        row = before["pending"][0]
        st, out = r.api("/status", {"scope": row["scope"], "key": row["key"], "state": "working"})
        assert st == 200, out
        pg.wait_for_selector(f"text={before['checked'] + 1} of {before['total']} marked", timeout=45000)
        assert pg.evaluate("window.__liveMark") == 1, "the Verify page reloaded instead of updating in place"

    r.step('live updates: pages show changes from elsewhere on their own, drafts and folds untouched', live_smoke)
    r.step('live updates: the Verify, Benchmarks and Hardware pages keep up the same way', live_other_pages)

    def bench_page():
        # The Benchmarks page in practice mode shows the canned practice
        # batch as the comparison table (§7.10) — its provenance line
        # says the batch is made up — and the Run sheet offers the
        # benchmarkable setups; running one is refused in plain words,
        # since practice mode has no real ComfyUI behind it. Fit
        # verdicts are not on this page: fit lives on Model setups.
        go("/bench")
        pg.wait_for_selector("text=Practice — this batch is made up")
        text = pg.locator("main").inner_text()
        assert "made up to show the page" in text, "the practice provenance never showed"
        assert "100%" in text, "the practice batch's accuracy never showed"
        assert "named a working candidate" in text.lower(), "the mark candidate never showed"
        assert "fits the" not in text, "a fit verdict leaked onto Benchmarks"
        pg.get_by_role("button", name="Run a batch").click()
        pg.wait_for_selector("[aria-label='Run a batch']")
        pg.get_by_role("button", name="Run the batch").click()
        pg.wait_for_selector("text=Practice mode can't run a benchmark")
        shot("56-bench", full=True)

    r.step("benchmarks: the practice batch shows as a table, a run is refused plainly", bench_page)

    def hardware_page():
        # The Hardware page in practice mode (#539): a made-up 5 GB card
        # below every shipped profile, so the page's errand is building a
        # profile. The walk builds one (it lands in the practice store,
        # marked as made here), takes it up, then starts a download of a
        # license-gated setup: the license sheet must land first, with
        # the acceptance as the person's own act, and the download itself
        # is refused in plain words, like a benchmark run.
        go("/hardware")
        pg.wait_for_selector("text=Your card is smaller than every profile")
        text = pg.locator("main").inner_text()
        assert "smaller than every profile" in text, "the below-every-profile words never showed"
        # The flag is a badge in the app's micro type, which renders
        # uppercase; inner_text reads the rendered case (the port's
        # restatement — the claim is the flag stands, not its case).
        assert "license check needed" in text.lower(), "no setup carries its license flag"
        shot("57-hardware", full=True)
        pg.get_by_role("button", name="Build a new profile").click()
        pg.wait_for_selector("[aria-label='Build a hardware profile']")
        sheet = pg.locator("[aria-label='Build a hardware profile']")
        sheet.get_by_placeholder("6 GB GPU (mine)").fill("5 GB GPU (mine)")
        sheet.get_by_placeholder("6gb").fill("5gb")
        sheet.locator("input[type='number']").nth(1).fill("16")
        first_kind = sheet.locator("div:has(> select)").first
        first_kind.locator("select").select_option("klein-base-4b")
        first_kind.locator("input[type='text']").fill("The smallest measured picture setup.")
        sheet.get_by_role("button", name="Save this profile").click()
        pg.wait_for_selector("text=Made here")
        card = pg.locator("main div", has_text="Made here").last
        assert "5 gb gpu (mine)" in pg.locator("main").inner_text().lower(), "the made profile never showed"
        assert "Untested" in pg.locator("main").inner_text(), "the made profile does not say it is untested"
        shot("58-hardware-profile", full=True)
        pg.locator("main button:has-text('Use this profile')").first.click()
        pg.wait_for_selector("text=In use now: 5 GB GPU (mine).")
        row = pg.locator("main label", has_text="Picture from a description (Krea 2 Turbo)")
        row.locator("input[type='checkbox']").check()
        pg.get_by_role("button", name=re.compile(r"^Download \d+ setups?$")).click()
        pg.wait_for_selector("[aria-label='License check first']")
        sheet_text = pg.locator("[aria-label='License check first']").inner_text()
        assert "never accepts a license for you" in sheet_text, "the license sheet does not say who accepts"
        assert "Krea" in sheet_text, "the Krea license is not named on the sheet"
        shot("59-hardware-license")
        boxes = pg.locator("[aria-label='License check first'] input[type='checkbox']")
        for i in range(boxes.count()):
            boxes.nth(i).check()
        pg.locator("[aria-label='License check first']").get_by_role("button", name="Download").click()
        pg.wait_for_selector("text=Practice mode can't download models")

    r.step("hardware: a profile is built and taken up; a gated download stops at its license first", hardware_page)

    def wired_actions():
        # The deep type (first with a mesh need) has the body step with mesh/proportion and the
        # animation step with keyframes/rig/sheet on both games — hero on the minigame, boss on
        # the starter. A fresh subject keeps this step independent of what earlier steps marked.
        body_step = next(s["id"] for s in steps[deep] if "mesh" in (s.get("actions") or []))
        anim_step = next(s["id"] for s in steps[deep] if "keyframes" in (s.get("actions") or []))
        wsid = "wired-hero"
        st, out = r.api("/subjects", {"type": deep, "name": "Wired Hero", "id": wsid})
        assert st == 200, out
        r.walk_to(wsid, body_step)
        # Wired means the step row no longer lists the action as not ready — independent of
        # which row the verify step happened to confirm first.
        rows = {s["id"]: s for s in r.subj(wsid)["steps"]}
        for key in ("mesh", "proportion"):
            assert key not in rows[body_step]["not_ready"], f"{key} still not ready on the {body_step} step"
        for key in ("keyframes", "rig", "sheet"):
            assert key not in rows[anim_step]["not_ready"], f"{key} still not ready on the {anim_step} step"
        # Any of the five still waiting on Verify must not say "Not set up yet". Verify keys are
        # type/step/action, so the fresh subject's type is the key — hero on the minigame, boss
        # on the starter. The verify step confirms a workflow row first, so these are still pending.
        before = r.api("/verify")[1]
        for key in (f"{deep}/{body_step}/mesh", f"{deep}/{body_step}/proportion",
                    f"{deep}/{anim_step}/keyframes", f"{deep}/{anim_step}/rig", f"{deep}/{anim_step}/sheet"):
            row = next((p for p in before["pending"] if p["key"] == key), None)
            assert row is not None, f"{key} is not pending to verify"
            assert "Not set up yet" not in row["how"], f"{key} still says Not set up yet: {row['how']}"
        # One wired action end to end, from the phone's job flow: a mesh on disk, and
        # Check the 3D model runs through to Finished.
        from depthdriver.mesh import glb as glb_mod

        import numpy as np

        gen = sim_root / "wip" / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        pts = []
        for i in range(10):
            pts.append((0.0, (i + 0.5) / 10, 0.0))
            pts.append((0.1, (i + 0.5) / 10, 0.0))
        faces = []
        for i in range(9):
            a, b, c, d = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
            faces.append((a, b, c))
            faces.append((b, d, c))
        glb_mod.write_glb(gen / f"{wsid}-mesh.glb", np.array(pts, dtype=np.float32),
                          np.array(faces, dtype=np.uint64))
        job = r.job(wsid, "mesh", body_step, {"glb": f"depthdriver/wip/_sim/wip/gen/{wsid}-mesh.glb"})
        assert job["status"] == "done", job
        assert job["result"]["ok"], job
        go(f"/jobs/{job['id']}")
        pg.wait_for_selector("text=Finished")
        shot("42-wired-mesh")
    r.step("wired actions: the five no longer say Not set up yet on Verify; mesh runs end to end", wired_actions)

    def feedback():
        step_id, step_label = plan[1]["id"], plan[1]["label"]
        go(f"/subject/{sid}/step/{step_id}")
        pg.wait_for_selector("text=Step ")
        assert pg.is_visible("a[aria-label=\"Tell us what's wrong\"]"), "header report button missing"
        pg.click("a[aria-label=\"Tell us what's wrong\"]")
        pg.wait_for_selector("text=Where you were:")
        assert f"Test Subject › {step_label}" in pg.locator("main").inner_text(), "the location line is not this subject and step"
        shot("40-feedback-sheet")
        pg.click("main button:has-text('Bug')")
        pg.fill("main textarea", "the picker shows the wrong fit word")
        pg.click("main button:has-text('Send the report')")
        pg.wait_for_selector("text=It is in the game")
        assert r.api("/verify")[1]["new_reports"] == 1, "Verify screen did not count the new report"
        pg.wait_for_selector("text=1 report")
        view = pg.locator("main").inner_text()
        assert "the picker shows the wrong fit word" in view
        assert f"Test Subject › {step_label}" in view, "list location line is not this subject and step"
        # The flag is a badge in the app's micro type, which renders
        # uppercase; inner_text reads the rendered case (the port's
        # restatement — the claim is the flag stands, not its case).
        assert "new" in view.lower()
        shot("41-feedback-list", full=True)
        pg.click("button:has-text('Mark seen')")
        pg.wait_for_selector("text=Seen")
        out = r.api("/feedback")[1]
        assert out["new"] == 0 and out["reports"][0]["state"] == "seen", out
        assert out["reports"][0]["where"] == f"Test Subject › {step_label}", out["reports"][0]
        assert r.api("/verify")[1]["new_reports"] == 0, "Verify count did not drop after marking seen"
        go("/verify")
        pg.wait_for_selector("text=No new reports")
    subj_step("feedback: the report surface files a gap with the right location, list shows it, mark seen sticks", feedback)

    def checker_miss():
        msid = "miss-hero"
        before = r.api("/status")[1]["marks"]
        st, out = r.api("/subjects", {"type": deep, "name": "Miss Hero", "id": msid})
        assert st == 200, out
        r.walk_to(msid, pic_step["id"])
        job = r.job(msid, "generate", pic_step["id"], {"count": 1})
        assert job["status"] == "done", job
        pics = [s for s in r.subj(msid)["stills"] if s.get("step") == pic_step["id"] and s["state"] == "pending"]
        assert pics, "no pending picture on the step"
        pic = pics[0]["path"]
        # The checklist runs in practice mode too, so the sheet can offer its traits.
        # A failing verdict still writes the review — that is the interesting case here.
        job = r.job(msid, "review", pic_step["id"], {"image": pic, "role": "isolated"})
        assert job["result"].get("review"), job
        go(f"/picture?subject={msid}&step={pic_step['id']}&path={urllib.parse.quote(pic, safe='')}")
        pg.wait_for_selector("button:has-text('The checker missed this')")
        shot("43-miss-button")
        # The generation's result shows the seed it was made with, so it can be reused by hand.
        seed = pics[0]["seed"]
        assert isinstance(seed, int), pics[0]
        pg.click("details > summary")
        view = pg.locator("main").inner_text()
        assert "Variation number" in view and str(seed) in view, view
        pg.click("button:has-text('The checker missed this')")
        pg.wait_for_selector("[role='dialog']:has-text('The checker missed this')")
        sheet = pg.locator("[role='dialog']")
        assert "Exactly one subject" in sheet.inner_text(), "sheet did not offer the checklist traits in plain words"
        assert "one_thing" not in sheet.inner_text(), "sheet still shows a raw checklist id"
        sheet.locator("button:has-text('Exactly one subject')").click()
        sheet.locator("textarea").fill("the arms are bent, not straight out")
        shot("44-miss-sheet", full=True)
        sheet.locator("button:has-text('Flag the miss')").click()
        pg.wait_for_selector("text=Miss flagged")
        pg.click("a:has-text('See your reports')")
        pg.wait_for_selector("text=Checker misses by trait")
        # The counts stand inside the trait fold; open it before
        # reading them (a closed fold's text is not on the page) —
        # the verify journey's fold-opening idiom, carried here.
        pg.click("summary:has-text('Checker misses by trait')")
        view = pg.locator("main").inner_text()
        assert "Exactly one subject — missed 1 time" in view, view
        assert "Checker miss" in view
        assert "the arms are bent, not straight out" in view
        shot("45-miss-list", full=True)
        # A miss never changes a mark by itself.
        assert r.api("/status")[1]["marks"] == before, "filing a miss changed a mark"
        out = r.api("/feedback")[1]
        assert out["checker_misses"] == [{"trait": "one_thing", "label": "Exactly one subject", "count": 1}], out["checker_misses"]
    r.step("checker miss: the picture offers the miss button, the trait files, counts show, no mark changes", checker_miss)

    def ask_miss():
        # §7.13: a review job's picture and its checklist traits live on
        # the picture screen (§7.5) — that is where "The checker missed
        # this" is offered — and the job page asks its question only
        # once the picture has been judged.
        asid = "ask-miss-hero"
        before = r.api("/status")[1]["marks"]
        st, out = r.api("/subjects", {"type": deep, "name": "Ask Miss Hero", "id": asid})
        assert st == 200, out
        r.walk_to(asid, pic_step["id"])
        if pic_step["fields"]:
            r.fill(asid, pic_step["id"])
        # A picture first, made from the API.
        job = r.job(asid, "generate", pic_step["id"], {"count": 1})
        assert job["status"] == "done", job
        pics = [s for s in r.subj(asid)["stills"] if s.get("step") == pic_step["id"] and s["state"] == "pending"]
        assert pics, "no pending picture on the step"
        pic = pics[0]["path"]
        job = r.job(asid, "review", pic_step["id"], {"image": pic, "role": "isolated"})
        # A failing verdict still writes the review — that is the
        # interesting case here (the checker_miss step's rule).
        assert job["result"].get("review"), job
        # The job page hands the picture over unjudged, and does not ask yet.
        go(f"/jobs/{job['id']}")
        pg.wait_for_selector("text=waiting for your verdict")
        assert pg.locator("h3:has-text('Did that work?')").count() == 0, "asked before the picture was judged"
        # The picture screen offers the miss; the sheet it opens lists
        # the checklist traits in plain words (the screen's own check
        # card names only the traits that failed, by design).
        go(f"/picture?subject={asid}&step={pic_step['id']}&path={urllib.parse.quote(pic, safe='')}")
        pg.wait_for_selector("button:has-text('The checker missed this')")
        shot("46-ask-miss-sheet", full=True)
        pg.click("button:has-text('The checker missed this')")
        pg.wait_for_selector("[role='dialog']:has-text('The checker missed this')")
        sheet = pg.locator("[role='dialog']")
        assert "Exactly one subject" in sheet.inner_text(), "the miss sheet did not offer the checklist traits in plain words"
        assert "one_thing" not in sheet.inner_text(), "the miss sheet still shows a raw checklist id"
        sheet.locator("button:has-text('Exactly one subject')").click()
        sheet.locator("textarea").fill("the arms are bent, not straight out")
        sheet.locator("button:has-text('Flag the miss')").click()
        pg.wait_for_selector("text=Miss flagged")
        pg.click("a:has-text('See your reports')")
        pg.wait_for_selector("text=Checker misses by trait")
        # The counts stand inside the trait fold; open it before
        # reading them (a closed fold's text is not on the page).
        pg.click("summary:has-text('Checker misses by trait')")
        view = pg.locator("main").inner_text()
        # The checker_miss step already filed that trait once in this game, so this second miss makes two.
        assert "Exactly one subject — missed 2 times" in view, view
        assert "the arms are bent, not straight out" in view
        shot("47-ask-miss-list", full=True)
        # A miss filed from the picture screen never changes a mark by itself.
        assert r.api("/status")[1]["marks"] == before, "filing a miss changed a mark"
        out = r.api("/feedback")[1]
        assert out["checker_misses"] == [{"trait": "one_thing", "label": "Exactly one subject", "count": 2}], out["checker_misses"]
        # Judge the picture, and the job page asks its question at last.
        r.api(f"/subjects/{asid}/stills", {"path": pic, "state": "approved"})
        go(f"/jobs/{job['id']}")
        pg.wait_for_selector("h3:has-text('Did that work?')")
    r.step("did that work: the review job's picture and traits live on the picture screen; the job asks after it is judged", ask_miss)

    def steps_editor():
        # The "Change the steps" editor on a subject of its own: previews switch
        # on, a step switches off and back on, and the step list follows.
        esid = "steps-editor"
        st, out = r.api("/subjects", {"type": deep, "name": "Steps Editor", "id": esid})
        assert st == 200, out
        go(f"/subject/{esid}")
        pg.wait_for_selector("button[aria-expanded]:has-text('Change the steps')")
        pg.click("button[aria-expanded]:has-text('Change the steps')")
        # The previews switch saves through the API; a person waits for
        # the save to stand before tapping on — the click checks the box
        # at once, so waiting for ":checked" alone would pass before the
        # save lands, and the taps after it would race it (#788). The
        # legacy page redrew itself whole, and the wait rode the new
        # content node; the app re-renders in place, so the wait rides
        # the save itself: the box checked, and the subject's own record
        # carrying the switch on (the port's restatement).
        pg.click("label:has-text('Step previews')")
        pg.wait_for_function("""() => {
          const label = [...document.querySelectorAll('main label')].find((l) => l.textContent.includes('Step previews'));
          const box = label && label.querySelector('input');
          return !!box && box.checked;
        }""")
        for _ in range(40):
            if r.subj(esid)["chain_info"]["preview"]:
                break
            pg.wait_for_timeout(250)
        assert r.subj(esid)["chain_info"]["preview"], "the preview switch did not stick"
        # The legacy editor folded each row's controls behind a "More"
        # summary; the app's editor stands the row's switch in the open
        # (Subject.tsx's StepsEditor), so the journey taps it directly,
        # and the switched-off state reads "Switched off" on the row.
        pg.wait_for_selector("button:has-text('Switch off')")
        pg.locator("button:has-text('Switch off')").first.click()
        pg.wait_for_selector("text=Switched off")
        shot("48-steps-editor", full=True)
        pg.wait_for_selector("button:has-text('Switch on')")
        pg.locator("button:has-text('Switch on')").first.click()
        pg.wait_for_function("() => ![...document.querySelectorAll('main *')].some((e) => e.children.length === 0 && e.textContent.includes('Switched off'))")
        assert r.subj(esid)["chain_info"]["edits"] == [], "switching back on did not clear the change"
    r.step("steps editor: previews switch on; a step switches off and back on", steps_editor)

    def every_type():
        for i, t in enumerate(types):
            st, out = r.api("/subjects", {"type": t, "name": f"Look {t}", "id": f"look-{t}"})
            assert st == 200, out
            go(f"/subject/look-{t}")
            pg.wait_for_selector("text=Step 1 of")
            rows = pg.evaluate("""() => document.querySelectorAll("main .divide-y a[href*='/step/']").length""")
            assert rows == len(steps[t]), (t, rows)
            shot(f"30-{i:02d}-{t}-steps", full=True)
            r.make(f"look-{t}", "start")
            first = steps[t][1]
            go(f"/subject/look-{t}/step/{first['id']}")
            pg.wait_for_selector("text=Step ")
            check(f"30-{i:02d}-{t}-{first['id']}")
    r.step(f"every type ({len(types)}): steps page and first step read plainly", every_type)

    def scenario_route():
        # Only games that carry a scenario can walk this; other games skip
        # it. What a game carries is the game's own — the minigame fixture's
        # hand-authored scenario in one game, the starters `dd init`
        # generates from the game's configuration in another (issue #1935)
        # — so the walk describes the first listed scenario in its own
        # words rather than assuming one game's content (issue #2369).
        st, out = r.api("/scenarios")
        assert st == 200, out
        if not out["scenarios"]:
            return
        first = out["scenarios"][0]
        scid = first["id"]
        ask = (first.get("asks") or [first.get("label") or ""])[0]
        st, found = r.api(f"/scenarios/find?q={urllib.parse.quote(ask)}")
        assert st == 200 and [m["scenario"]["id"] for m in found["matches"]] == [scid], found
        go("/scenarios")
        pg.wait_for_selector("text=Start from a scenario")
        pg.fill("input[placeholder='What do you want to make?']", ask)
        pg.wait_for_selector(f"text={first['label']}")
        pg.wait_for_selector("text=You have this")
        shot("49-scenario-card", full=True)
        pg.fill("input[placeholder='Name for the first one']", "Routed Hero")
        pg.click("main button:has-text('Use this')")
        pg.wait_for_selector("[role='dialog'][aria-label='Use this route?']")
        shot("50-scenario-preview", full=True)
        pg.locator("[role='dialog'] button:has-text('Use this')").click()
        pg.wait_for_url("**/subject/routed-hero")
    r.step("scenario: find, route card, preview sheet, apply stamps and links the subjects", scenario_route)
    ctx.close()


def pin_scenario(p, browser, game: Path, shots: Path, tag: str, runs: list) -> None:
    server, base = start(game, pin="2468")
    r = Run(base, shots, tag)
    runs.append(r)
    ctx = browser.new_context(**p.devices["Pixel 7"])
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: r.errs.append("pageerror: " + str(e)))

    def pin():
        pg.goto(base + "/app/")
        pg.wait_for_selector("text=Enter the studio PIN")
        pg.screenshot(path=str(shots / "40-pin.png"))
        pg.fill("input[type=password]", "1111")
        pg.click("button:has-text('Open the studio')")
        pg.wait_for_selector("text=That PIN is not right")
        pg.fill("input[type=password]", "2468")
        pg.click("button:has-text('Open the studio')")
        pg.wait_for_selector("a:has-text('Start something new')")
        pg.screenshot(path=str(shots / "41-after-pin.png"))
    r.step("PIN: asked once, wrong PIN refused, right PIN opens the studio", pin)
    ctx.close()
    server.shutdown()
    server.server_close()


def name_scenario(p, browser, game: Path, shots: Path, tag: str, runs: list) -> None:
    """Issue #577: with no [me] name in the host file, the first thing a
    person records asks for a name in a sheet. Saving writes the host file
    (through the shared writer) and the name lands on the record; the next
    record does not ask again. Dismissing goes ahead unnamed — the record
    says "no name" — and is not asked again that session either."""
    tmp = Path(tempfile.mkdtemp(prefix="dd-e2e-name-"))
    saved_env = os.environ.get("DD_HOST_FILE")
    try:
        for label, host_file, save_name in (("saved", tmp / "host-a.toml", True),
                                            ("dismissed", tmp / "host-b.toml", False)):
            os.environ["DD_HOST_FILE"] = str(host_file)
            server, base = start(game)
            r = Run(base, shots, f"{tag} {label}")
            runs.append(r)
            ctx = browser.new_context(**p.devices["Pixel 7"])
            pg = ctx.new_page()
            pg.set_default_timeout(15000)
            pg.on("pageerror", lambda e: r.errs.append("pageerror: " + str(e)))
            sid = r.api("/subjects")[1]["subjects"][0]["id"]
            doc = r.subj(sid)["subject"]
            step = r.subj(sid)["steps"][0]["id"]
            key = f"{doc['type']}/{step}"
            first = f"E2E name ({label}): the first note."
            second = f"E2E name ({label}): the second note."

            def go(h: str) -> None:
                pg.goto(base + "/app" + h)
                pg.wait_for_timeout(450)

            def save_step_note(text: str) -> None:
                go(f"/subject/{sid}/step/{step}")
                pg.wait_for_selector("text=Step ")
                if not pg.locator("textarea[placeholder^='A note about this step']").is_visible():
                    pg.click("text=Notes on this step")
                pg.fill("textarea[placeholder^='A note about this step']", text)
                pg.click("button:has-text('Save the note')")

            def flow() -> None:
                assert r.api("/info")[1]["me"] is None
                save_step_note(first)
                pg.wait_for_selector("[role='dialog']")
                assert "What name goes on this?" in pg.locator("[role='dialog']").inner_text(), pg.locator("[role='dialog']").inner_text()
                pg.screenshot(path=str(shots / f"60-name-prompt-{label}.png"))
                if save_name:
                    pg.fill("[role='dialog'] input", "Vira")
                    pg.click("[role='dialog'] button:has-text('Save my name')")
                else:
                    pg.click("[role='dialog'] button:has-text('Not now')")
                pg.wait_for_selector(f"main li:has-text('{first}')")
                item = pg.inner_text(f"main li:has-text('{first}')")
                notes = r.api("/status")[1]["marks"]["steps"][key]["notes"]
                if save_name:
                    assert "Vira" in item, item
                    assert notes[-1].get("by") == "Vira", notes
                    assert 'name = "Vira"' in host_file.read_text(), host_file.read_text()
                    assert r.api("/info")[1]["me"] == "Vira"
                else:
                    assert "no name" in item, item
                    assert "by" not in notes[-1], notes
                    assert not host_file.exists(), "dismissing must not write a name"
                # Asked once per session: the next note just saves.
                save_step_note(second)
                pg.wait_for_selector(f"main li:has-text('{second}')")
                assert pg.locator("[role='dialog']").count() == 0, "the name sheet came back"
                pg.screenshot(path=str(shots / f"61-name-{label}.png"), full_page=True)

            r.step(f"name {'saved at the first record' if save_name else 'dismissed: the record says no name'}", flow)
            ctx.close()
            server.shutdown()
            server.server_close()
    finally:
        if saved_env is None:
            os.environ.pop("DD_HOST_FILE", None)
        else:
            os.environ["DD_HOST_FILE"] = saved_env
        shutil.rmtree(tmp, ignore_errors=True)


def _seed_smoke_ledger(root: Path) -> Path:
    """A small real ledger for the real-mode scenario: two edit runs with
    the test card kept as their input, a refine run with its picture and
    its mesh, and one run recorded the old way — outputs and a prompt, but
    no inputs — so the page must word the missing record instead of
    reconstructing it. Seeded through the kept store's own functions, so
    the files on disk are exactly what a real sweep would have left."""
    from PIL import Image

    from depthdriver.smoke import artifacts as artifacts_mod
    from depthdriver.smoke import cases as cases_mod
    from depthdriver.smoke import fixtures, ledger as ledger_mod

    ledger_file = root / "smoke.json"
    fx = fixtures.build(root / "fixtures")
    made = root / "made.png"
    Image.new("RGB", (64, 64), (30, 80, 235)).save(made)
    cases = {c.id: c for c in cases_mod.derive_cases()}

    def record(case_id, labelled_inputs):
        case = cases[case_id]
        fields = artifacts_mod.keep(case_id, [made], "pass", None,
                                    at="2026-12-07T05:00:00-06:00", ledger_file=ledger_file)
        if labelled_inputs is not None:
            fields.update(artifacts_mod.keep_inputs(case_id, labelled_inputs, "pass", None,
                                                    ledger_file=ledger_file))
        fields["request"] = {"prompt": case.run.get("prompt"), "negative": case.run.get("negative"),
                             "seed": 4242, "size": None, "workflow": case.workflows[0],
                             "models": [], "settings": {}}
        ledger_mod.record(case_id, {"at": "2026-12-07T05:00:00-06:00", "by": None,
                                    "machine": "e2e", "profile": "16gb", "verdict": "pass",
                                    "seconds": 9.5, "vram_mib": 8000,
                                    "fingerprint": case.fingerprint,
                                    "measurements": {"saturation": 0.8},
                                    "problems": [], "notProven": [], **fields}, ledger_file)

    record("workflow:qwen-int8-edit", [("The test card", fx["card"])])
    record("workflow:klein-base-4b-edit", [("The test card", fx["card"])])
    record("workflow:hi3d-int8", [("The picture it refined from", fx["silhouette"]),
                                  ("The mesh it worked on", fx["figure_mesh"])])
    record("workflow:guide-redraw", None)
    return ledger_file


def spa_tap(locator) -> None:
    """Tap an element on the SPA Smoke surface. The surface's
    chrome — the sticky top area above, the shell's fixed section
    nav below — rides over the viewport's edges, so a tap aimed at
    an element scrolled to the viewport's top or bottom lands on
    the chrome instead (the migrated steps' clicks kept timing out
    on exactly that). Scroll the element to the viewport's middle,
    where neither chrome reaches, and click it there."""
    locator.evaluate("""el => {
        el.scrollIntoView({block: 'center'});
        el.click();
    }""")


def spa_open_status(page) -> None:
    """Stand the status flyout open (issue #1066): the verdict
    line lives behind the header's status toggle button now —
    the button carries the status as an icon at rest (issue
    #1623; the words stand in its aria-label), and tapping it
    transforms it into the flyout carrying the "Not proven yet"
    info. A step that reads the verdict opens the flyout first.
    The tap is a plain evaluate click: the button stands in the
    sticky header line, already on screen, and the page must not
    move for it."""
    btn = page.locator(".smoke-status-btn")
    btn.wait_for()
    if page.locator(".smoke-status-flyout").count() == 0:
        btn.evaluate("el => el.click()")
    page.wait_for_selector(".smoke-status-flyout .smoke-verdict")


def spa_open_panel(page, which: str) -> None:
    """Open the header's shared flyout panel on one of its two
    toggles (issue #1066): "Filters" stands the state chips,
    "Settings" the view controls — one open at a time, opening
    one closing the other, both in the same panel. A step opens
    the panel on the toggle whose fields it works."""
    content = ".smoke-filters" if which == "Filters" else ".smoke-view-controls"
    if page.locator(f".smoke-flyout-panel {content}").count() == 0:
        page.locator(".smoke-header-toggles button",
                     has_text=which).evaluate("el => el.click()")
    page.wait_for_selector(f".smoke-flyout-panel {content}")


def spa_ticker_watch(page) -> str:
    """The watcher line's live read (issue #1066): the line left
    the Smoke banner for the shell's page-top status indicator —
    open the ticker's popout and read the Smoke watch section's
    relayed line. The popout fetches the Smoke payload as it
    opens, so the line is waited for, not assumed."""
    ticker = page.locator("button[aria-haspopup='true']:not([aria-label])")
    ticker.wait_for(state="visible")
    panel = ticker.locator("xpath=ancestor::span[1]").locator("span.rounded-card")
    if panel.count() == 0:
        ticker.click()
    line = panel.locator(".smoke-watch-line")
    line.wait_for()
    return line.inner_text()


def spa_goto(page, base_url) -> None:
    """Stand the SPA Smoke surface up at /app/smoke and wait for its
    header line — the status button stands once the payload has
    landed (the verdict line itself lives in the button's flyout
    since issue #1066) — the surface every migrated step drives
    (issue #915)."""
    page.goto(base_url + "/app/smoke")
    page.wait_for_selector(".smoke-surface .smoke-status-btn")


def spa_item(page, label):
    """A case's standing row or compare cell in the results area,
    found by its RowHead label — SPA rows carry no data-case
    attribute; the label is the identity. Scoped to the results
    view so pool rows and the review node never match."""
    return page.locator(
        ".smoke-view .smoke-row, .smoke-view .compare-cell",
        has=page.locator(f'b:text-is("{label}")')).first


def spa_pool(page, word):
    """One band of the pools strip ("Reviewed", "Known issues",
    "Flagged", "Dispositioned", "Out of date"), or None when the
    band does not stand — the strip renders nothing while every
    band is empty."""
    bands = page.locator(".smoke-pools details.smoke-band")
    for i in range(bands.count()):
        summary = bands.nth(i).locator(":scope > summary").inner_text()
        if summary.startswith(word):
            return bands.nth(i)
    return None


def spa_pool_labels(page, word) -> list:
    """The labels standing in one pool band, opening it if it
    stands shut; [] when the band does not stand at all."""
    band = spa_pool(page, word)
    if band is None:
        return []
    if band.evaluate("d => d.open") is False:
        spa_tap(band.locator(":scope > summary"))
    return band.locator(".smoke-row > .row.between b").all_inner_texts()


def spa_current_label(page) -> str:
    """The review node's standing case label, read from its
    progress line ("Case X of N — {label}")."""
    return page.locator(".smoke-review-progress").inner_text().split(" — ", 1)[1]


def spa_open_item(item) -> None:
    """Open every fold inside an element and every fold around it,
    the way a person unfolding a case to read it does."""
    item.evaluate("""el => {
        el.querySelectorAll('details').forEach(d => { d.open = true; });
        for (let n = el.parentElement; n; n = n.parentElement)
            if (n.tagName === 'DETAILS') n.open = true;
    }""")


def staged(holder, setup):
    """The shared context of a decomposed scenario (issue #995).

    A scenario's independent checks are independent steps, so one
    run returns the scenario's full failure list instead of the
    first broken thing per run. The steps share one setup — the
    seeding, the ledger swap, the landing — performed by the first
    step to run and read back by the rest through the getter this
    returns. A setup failure is re-raised to every later step: one
    run names the root once per step rather than hiding the steps
    behind it. The setup records what its cleanup needs (the seed
    dir, the swapped env's previous value) on the holder as it
    goes, so the cleanup step — see unstaged — can restore the
    swap even when the setup or a middle step failed: the runner
    collects a step's failure and moves on, so the cleanup step
    still runs. Checks that genuinely build on an earlier check's
    state stay in one step together; the split is at the seams
    where a check stands on its own."""
    def get():
        if "err" in holder:
            raise holder["err"]
        if "ctx" not in holder:
            try:
                holder["ctx"] = setup(holder)
            except Exception as e:
                holder["err"] = e
                raise
        return holder["ctx"]
    return get


def unstaged(holder) -> None:
    """A decomposed scenario's cleanup: restore the DD_SMOKE_FILE
    swap its setup made and remove its seed dir, from what the
    setup recorded on the holder — safe to run after any failure."""
    if "prev_smoke_file" in holder:
        prev = holder.pop("prev_smoke_file")
        if prev is None:
            os.environ.pop("DD_SMOKE_FILE", None)
        else:
            os.environ["DD_SMOKE_FILE"] = prev
    td = holder.get("td")
    if td is not None:
        shutil.rmtree(td, ignore_errors=True)


def smoke_browse_all(page) -> None:
    """Stand the Smoke surface's results area showing everything:
    on the SPA the results always stand (spec §7.5 C1) — the only
    leftover to clear is a chip selection from an earlier step,
    which the browse head's "Show everything" clears. Idempotent:
    with no selection standing the button does not render and the
    page is left as it stands."""
    button = page.locator(".smoke-browse-head button", has_text="Show everything")
    if button.count():
        spa_tap(button.first)


def _solid_png(rgb: tuple, size: int = 96) -> bytes:
    """A solid-colour PNG written by hand (zlib + struct only): the seeded
    smoke outputs the real-mode comparison step looks at."""
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


def real_mode_scenario(p, browser, game: Path, shots: Path, tag: str, runs: list) -> None:
    """The practice banner belongs to practice mode only. In real mode the
    server says simulated: false and the banner must not paint — its own
    display:flex rule once overrode the hidden attribute, so it showed on
    every page of a real studio (issue #173). The practice run above asserts
    the other side: the banner IS visible there."""
    seed_dir = Path(tempfile.mkdtemp(prefix="dd-e2e-smoke-"))
    os.environ["DD_SMOKE_FILE"] = str(_seed_smoke_ledger(seed_dir))
    server, base = start(game, simulate=False)
    r = Run(base, shots, tag)
    runs.append(r)
    ctx = browser.new_context(**p.devices["Pixel 7"])
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: r.errs.append("pageerror: " + str(e)))

    def real_home():
        info = r.api("/info")[1]
        assert info["simulated"] is False, "real-mode server reports simulated"
        pg.goto(base + "/app/")
        pg.wait_for_selector("a:has-text('Start something new')")
        pg.wait_for_timeout(400)
        # The app's practice line is the shell's own note, rendered
        # only when the studio is simulated: in real mode it is not
        # hidden — it is absent whole.
        assert pg.locator("text=Practice mode — nothing here is real.").count() == 0, \
            "practice banner visible in real mode"
        assert_tab_bar(pg)
        pg.screenshot(path=str(shots / "42-real-home.png"))
    r.step("real mode: home loads, the practice banner stays hidden, the tabs share one row", real_home)

    def _vl_setup(holder):
        # The VL review follow-up on the page, in real mode (practice mode
        # serves no machine ledger, so this belongs here): a seeded ledger
        # entry whose run carries a failed review shows the review's badge
        # on the row, the fold with its three answers and its explanation,
        # and the payload counts the review's flag apart from a person's.
        # The ledger is this step's own temp file, named through the env
        # the backend reads per request; the machine's real ledger is
        # never touched, and the env is put back whatever happens.
        # On the SPA (issue #915): the case needs eyes, so it stands in
        # the review node, not the results area — one representation at
        # a time, as on the legacy page. The legacy row badge "VL
        # review: needs a look" stands as the face's badge ("Needs a
        # look") with its qualifier ("VL review failed") beside it, and
        # the review's fold sits in the standing case's full record.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        case_id = "workflow:klein-base-4b"
        case = next(c for c in smoke_cases.derive_cases() if c.id == case_id)
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-vl-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (10, 10, 10)).save(src)
        fields = smoke_artifacts.keep(case_id, [src], "pass", None,
                                      at="2026-12-07T05:00:00-06:00", ledger_file=ledger_file)
        fields["request"] = {"prompt": "A single red glass potion bottle with a round body and a cork stopper, "
                                       "centered, on a plain white background, nothing else in the picture.",
                             "negative": None, "seed": 4242, "size": [512, 512],
                             "workflow": "klein-base-4b", "models": [], "settings": {}}
        entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "e2e",
                 "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 12.0,
                 "vram_mib": 8940, "fingerprint": case.fingerprint,
                 "measurements": {"saturation": 0.4}, "problems": [], "notProven": [],
                 **fields,
                 "review": {"at": "2026-12-07T05:05:00-06:00", "fingerprint": case.fingerprint,
                            "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                            "outcome": "fail",
                            "answers": {"performed": True, "looks_correct": False, "clear": False},
                            "explanation": "The bottle is completely black, not red glass."}}
        smoke_ledger.record(case_id, entry, ledger_file)
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, case_id,
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")
        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        data = r.api("/smoke")[1]
        assert data["vl_flagged"] == 1, f"the payload does not count the VL flag: {data.get('vl_flagged')}"
        label = next(row["label"] for row in data["workflows"]
                     if row["case"] == case_id)
        return {"label": label}

    _vl_holder = {}
    _vl = staged(_vl_holder, _vl_setup)

    def vl_face():
        ctx = _vl()
        label = ctx["label"]
        spa_goto(pg, base)
        # The case stands in the review node, the only case that
        # needs eyes under this ledger.
        item = pg.locator(".smoke-review-item")
        item.wait_for()
        assert spa_current_label(pg) == label
        # The face: the badge says it needs a look, and the
        # qualifier beside it says whose look — the VL review's.
        assert item.locator(":scope > .row.between .badge").inner_text().lower() == "needs a look"
        assert item.locator(".smoke-face-qual").inner_text() == "VL review failed", \
            item.locator(".smoke-face-qual").inner_text()

    def vl_fold():
        ctx = _vl()
        label = ctx["label"]
        item = pg.locator(".smoke-review-item")
        item.wait_for()
        # The review's fold sits inside the standing case's full
        # record: open the record, then the fold itself.
        record = item.locator("details.smoke-review-record")
        if record.evaluate("d => d.open") is False:
            spa_tap(record.locator(":scope > summary"))
        spa_tap(item.locator("summary", has_text="VL review — flagged for a recheck"))
        text = item.inner_text()
        assert "Does the result look correct — does it show what the scenario and the prompt asked for?" in text, "the review's questions are not on the row"
        assert "The bottle is completely black, not red glass." in text, \
            "the review's explanation is not readable on the row"
        pg.screenshot(path=str(shots / "56-smoke-vl-review.png"), full_page=True)
        # Leave the page where the earlier steps left it (home): the
        # next step's navigation to /app/smoke must be a real
        # navigation, not a same-address no-op that would leave it
        # reading this ledger's render.
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke VL review: a failed review shows its badge, answers and explanation; its flag counts apart', vl_face)
    r.step("smoke VL review: the review's fold carries its three questions and its explanation", vl_fold)
    def vl_cleanup():
        unstaged(_vl_holder)
    r.step('smoke VL review: the ledger swap is restored', vl_cleanup)

    def _mesh_setup(holder):
        # The shared mesh stage (issue #708): a page full of mesh cases
        # holds lightweight stand-ins and exactly one WebGL context —
        # the stage moves into the mesh being looked at, claiming it
        # releases the previous model, and closing the fold lets the
        # stage go. Seeded like the VL step: this step's own ledger,
        # a dozen workflow cases each keeping the fixture mesh.
        # On the SPA (issue #915): a case's mesh fold stands in its
        # results area ("Look at the mesh"); opening it claims the
        # stage automatically — the SPA claims on the fold opening,
        # where the legacy page clicked a "Show the mesh" button
        # first. Closing a fold does not unmount the stage on the
        # SPA (the cluster persists, hidden, in the last fold that
        # held it), so the legacy "no canvas stands on the page"
        # reads here as "no stage canvas stands visible", with the
        # one-canvas and one-context counts carrying the shared-stage
        # claim itself.
        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import fixtures as smoke_fixtures
        from depthdriver.smoke import ledger as smoke_ledger

        td = Path(tempfile.mkdtemp(prefix="dd-e2e-mesh-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        fx = smoke_fixtures.build(td / "fixtures")
        workflow_cases = [c for c in smoke_cases.derive_cases() if c.id.startswith("workflow:")][:12]
        assert len(workflow_cases) == 12, "the seeded dozen needs twelve workflow cases"
        for case in workflow_cases:
            fields = smoke_artifacts.keep(case.id, [fx["figure_mesh"]], "pass", None,
                                          at="2026-12-07T05:00:00-06:00", ledger_file=ledger_file)
            fields["request"] = {"prompt": case.run.get("prompt"), "negative": case.run.get("negative"),
                                 "seed": 4242, "size": None, "workflow": case.workflows[0],
                                 "models": [], "settings": {}}
            smoke_ledger.record(case.id, {"at": "2026-12-07T05:00:00-06:00", "by": None,
                                          "machine": "e2e", "profile": "16gb", "verdict": "pass",
                                          "seconds": 9.5, "vram_mib": 8000,
                                          "fingerprint": case.fingerprint,
                                          "measurements": {"saturation": 0.8},
                                          "problems": [], "notProven": [], **fields}, ledger_file)
        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        pg.add_init_script("""
          window.__glContexts = 0;
          const orig = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
            if (String(type).includes('webgl')) window.__glContexts++;
            return orig.call(this, type, ...rest);
          };
        """)
        spa_goto(pg, base)
        # A navigation from wherever the scenario left the
        # browser would keep the old document, and the init
        # script above would never run in it; a reload guarantees
        # a fresh document carrying the counter.
        pg.reload()
        pg.wait_for_selector(".smoke-surface .smoke-status-btn")
        smoke_browse_all(pg)
        labels = {row["case"]: row["label"]
                  for row in r.api("/smoke")[1]["workflows"]}

        def open_mesh_fold(case_id):
            item = spa_item(pg, labels[case_id])
            # The item's results area carries the mesh fold this
            # step drives; the same fold stands again in the
            # item's record (a second rendering of the pair), and
            # only the results one is opened — opening every fold
            # in the item would mount a viewer in the record too,
            # and the stage would end its claim there instead.
            fold = item.locator(".smoke-results-area details.smoke-mesh")
            assert fold.count() == 1, f"{case_id}: no mesh fold on its item"
            fold.evaluate("""el => {
                let d = el.parentElement.closest('details');
                while (d) { d.open = true; d = d.parentElement.closest('details'); }
            }""")
            if fold.evaluate("d => d.open") is False:
                spa_tap(fold.locator(":scope > summary"))
            viewer = fold.locator(".viewer").first
            viewer.wait_for()
            return item, fold, viewer

        def canvas_count():
            return pg.evaluate(
                "document.querySelectorAll('.smoke-surface .stage canvas').length")

        def visible_canvas():
            return pg.evaluate(
                """[...document.querySelectorAll('.smoke-surface .stage canvas')]
                   .some(c => { const r = c.getBoundingClientRect();
                                return r.width > 0 && r.height > 0; })""")

        return {"labels": labels, "open_mesh_fold": open_mesh_fold, "canvas_count": canvas_count, "visible_canvas": visible_canvas, "workflow_cases": workflow_cases}

    _mesh_holder = {}
    _mesh = staged(_mesh_holder, _mesh_setup)

    def mesh_first_claim():
        ctx = _mesh()
        labels = ctx["labels"]
        open_mesh_fold = ctx["open_mesh_fold"]
        canvas_count = ctx["canvas_count"]
        visible_canvas = ctx["visible_canvas"]
        workflow_cases = ctx["workflow_cases"]
        first, second = workflow_cases[0].id, workflow_cases[1].id
        _, fold1, v1 = open_mesh_fold(first)
        for _ in range(40):
            if v1.get_attribute("data-loaded") == "1":
                break
            pg.wait_for_timeout(250)
        assert v1.get_attribute("data-loaded") == "1", "the first mesh never loaded"
        assert canvas_count() == 1, "one mesh open must mean exactly one stage canvas"
        assert visible_canvas(), "the stage canvas is not visible in the open fold"
        assert pg.evaluate("window.__glContexts") == 1, "one mesh open must mean one WebGL context"
        assert pg.evaluate("document.querySelectorAll('.smoke-surface .stage').length") == 1, \
            "exactly one stage cluster exists"
        host = fold1.locator(":scope > div").first
        assert host.get_attribute("data-stats"), \
            "the stage host never carried its measurements"
        served = pg.evaluate("performance.getEntriesByType('resource').map(e => e.name)")
        assert any("smoke-preview" in u for u in served), f"the viewer did not fetch the preview copy: {served}"
        assert not any("smoke-file" in u and u.endswith(".glb") for u in served), \
            "the viewer fetched the raw mesh file instead of its preview"

        ctx["fold1"] = fold1
        ctx["v1"] = v1

    def mesh_second_claim():
        ctx = _mesh()
        labels = ctx["labels"]
        open_mesh_fold = ctx["open_mesh_fold"]
        canvas_count = ctx["canvas_count"]
        visible_canvas = ctx["visible_canvas"]
        workflow_cases = ctx["workflow_cases"]
        fold1 = ctx["fold1"]
        v1 = ctx["v1"]
        second = workflow_cases[1].id
        _, fold2, v2 = open_mesh_fold(second)
        for _ in range(40):
            if v2.get_attribute("data-loaded") == "1":
                break
            pg.wait_for_timeout(250)
        assert v2.get_attribute("data-loaded") == "1", "the second mesh never loaded"
        assert canvas_count() == 1, "a second mesh must not grow a second stage"
        assert pg.evaluate("window.__glContexts") == 1, "a second mesh must not grow a second context"
        assert v1.locator("canvas").count() == 0, "the first mesh kept the stage after the second claimed it"
        assert fold1.locator(".viewer-face").first.is_visible(), \
            "the first mesh did not fall back to its stand-in face"
        pg.screenshot(path=str(shots / "57-smoke-mesh-stage.png"))

        # Closing the second fold: the SPA keeps the stage
        # mounted (hidden) in the fold that last held it — no
        # canvas stands visible anywhere on the page.
        spa_tap(fold2.locator(":scope > summary"))
        for _ in range(16):
            if not visible_canvas():
                break
            pg.wait_for_timeout(250)
        assert not visible_canvas(), \
            "a stage canvas stands visible with the mesh fold shut"
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke mesh stage: a dozen mesh cases share one stage and one context, claiming releases the last model', mesh_first_claim)
    r.step('smoke mesh stage: a second mesh claims the same stage — one canvas, one context, the last model released; closing the fold hides the stage', mesh_second_claim)
    def mesh_cleanup():
        unstaged(_mesh_holder)
        try:
            pg.goto(base + '/')
            pg.wait_for_selector("a:has-text('Start something new')", timeout=10000)
        except Exception:
            pass
    r.step('smoke mesh stage: the ledger swap is restored and the browser leaves at home', mesh_cleanup)

    def _queue_setup(holder):
        # The review queue, in real mode against this step's own
        # seeded ledger (the pattern smoke_mesh_stage established):
        # three cases need eyes — a proof-failed edit (already
        # reviewed, so it stands in the Reviewed band), a VL-review-
        # failed edit with its inputs attached, and a still the VL
        # review failed. Walk the queue as a person does: read the
        # standing case, jump to the other in the browser, compare
        # its given/made pair, leave a note (which is the review),
        # try to save an empty note and see it refused, skip the
        # last case, then mark it reviewed.
        # On the SPA (issue #915): the surface is /app/smoke. The
        # verdict sentence carries no reviewed count — the Reviewed
        # band's rows carry it; the judging surface's standing parts
        # are the prompt fold and the results, and its contingent
        # parts (the acts, the note form, the known-issue form, the
        # record) stand behind folds (spec §7.5 C5) instead of an
        # always-open box; the pair's view controls live in the top
        # area (C6) and persist across a reload, while the review
        # position itself does not — after a reload the node stands
        # on the queue's head again and the browser jumps back; the
        # note form's save button is "Save the note" and a passed
        # case's form carries the #849 explanation instead of a flag
        # checkbox; the edit queues on its VL review's flag, not a
        # person's — on the SPA a wordless person flag on a passed
        # case never queues (issue #918). The run-details fold shows
        # no peak-card-memory line on the SPA though the payload
        # carries it — filed as issue #916; the run line and the
        # measurements carry the fold's assertions here.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-queue-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (40, 120, 200)).save(src)
        wide = td / "made-wide.png"
        Image.new("RGB", (96, 32), (200, 120, 40)).save(wide)
        given_png = td / "given.png"
        Image.new("RGB", (32, 32), (90, 90, 90)).save(given_png)

        def seed(case_id, verdict, *, problems=(), review=None, with_inputs=False):
            case = cases[case_id]
            made = wide if case_id == "workflow:qwen-int8-edit" else src
            fields = smoke_artifacts.keep(case_id, [made], verdict, None,
                                          at="2026-12-07T05:00:00-06:00",
                                          ledger_file=ledger_file)
            if with_inputs:
                fields.update(smoke_artifacts.keep_inputs(
                    case_id, [("The test card", given_png)], verdict, None,
                    ledger_file=ledger_file))
            fields["request"] = {"prompt": "a brass compass", "negative": None,
                                 "seed": 4242, "size": [512, 512],
                                 "workflow": case.workflows[0], "models": [],
                                 "settings": {}}
            entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "e2e",
                     "profile": "rtx3080-16gb", "verdict": verdict, "seconds": 9.0,
                     "vram_mib": 8000, "fingerprint": case.fingerprint,
                     "measurements": {"saturation": 0.8}, "problems": list(problems),
                     "notProven": [], **fields}
            if review is not None:
                entry["review"] = review
            smoke_ledger.record(case_id, entry, ledger_file)
            return entry

        def vl_review(case_id, explanation):
            return {
                "at": "2026-12-07T05:05:00-06:00",
                "fingerprint": cases[case_id].fingerprint,
                "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                "outcome": "fail",
                "answers": {"performed": True, "looks_correct": False, "clear": True},
                "explanation": explanation}

        entry_a = seed("workflow:klein-base-4b", "pass",
                       review=vl_review("workflow:klein-base-4b", "The compass is square, not round."))
        entry_b = seed("workflow:qwen-int8-edit", "pass",
                       review=vl_review("workflow:qwen-int8-edit", "The frame did not move."),
                       with_inputs=True)
        entry_c = seed("workflow:guide-redraw", "fail",
                       problems=["the picture is blank"])
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, "workflow:klein-base-4b",
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_a)
        smoke_notes.add(notes_doc, "workflow:qwen-int8-edit",
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_b)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
        a, b, c = (rows["workflow:klein-base-4b"], rows["workflow:qwen-int8-edit"],
                   rows["workflow:guide-redraw"])
        assert c["proof_failed"] is True, "the judged failure is not marked proven"
        assert not a["proof_failed"] and not b["proof_failed"], \
            "a judgement-call case was marked proven"
        assert a["review"] is None and b["review"] is None and a["skip"] is None
        # C stands in the Reviewed band on its proof alone: a
        # failure the checks prove needs no person's review to
        # rest there (the band's rule counts a proven failure as
        # reviewed) — and no review is on its entry yet, so its
        # review standing reads awaiting.
        assert c["review"] is None and c["review_state"] == "awaiting"
        # Recording a review on a case from the ledger side (issue
        # #941): the ledger's record_review writes it onto C's
        # entry, and C's review standing in the payload moves to
        # judged. A review addressed to a run that is no longer
        # the freshest is dropped, never misfiled.
        saved = smoke_ledger.record_review(
            "workflow:guide-redraw",
            vl_review("workflow:guide-redraw", "The guide was not followed."),
            ledger_file)
        assert saved is not None and saved["review"]["outcome"] == "fail"
        stale = dict(vl_review("workflow:guide-redraw", "A stale review."),
                     fingerprint="a run that is gone")
        assert smoke_ledger.record_review(
            "workflow:guide-redraw", stale, ledger_file) is None
        rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
        c = rows["workflow:guide-redraw"]
        assert c["review_state"] == "judged", c["review_state"]
        assert c["review"] is None  # the notes side is untouched by it
        labels = {cid: row["label"] for cid, row in rows.items()}
        by_label = {row["label"]: cid for cid, row in rows.items()}

        return {"labels": labels, "by_label": by_label}

    _queue_holder = {}
    _queue = staged(_queue_holder, _queue_setup)

    def queue_lands():
        ctx = _queue()
        labels = ctx["labels"]
        spa_goto(pg, base)
        # The verdict counts the two cases needing eyes; the
        # reviewed one stands in the Reviewed band, not the
        # sentence.
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert "2 need your eyes" in verdict, verdict
        band = spa_pool(pg, "Reviewed")
        assert band is not None and band.evaluate("d => d.open") is False, \
            "the Reviewed band does not start folded shut"
        # Reading the band's labels opens it (the helper's
        # contract) — the folded-shut read above is taken first,
        # off the band as the page landed.
        assert spa_pool_labels(pg, "Reviewed") == [labels["workflow:guide-redraw"]]

    def queue_reviewed_row():
        ctx = _queue()
        labels = ctx["labels"]
        band = spa_pool(pg, "Reviewed")
        crow = band.locator(".smoke-row",
                            has=pg.locator(f'b:text-is("{labels["workflow:guide-redraw"]}")'))
        assert crow.locator(":scope > .row.between .badge").count() == 1
        assert crow.locator(":scope > .row.between .badge").inner_text().lower() == "failed"
        spa_open_item(crow)
        assert "The smoke proof for this case failed on" in crow.inner_text()


    def queue_standing_item():
        ctx = _queue()
        labels = ctx["labels"]
        by_label = ctx["by_label"]
        # The node stands over the queue: two to go, one case
        # standing for judging.
        assert pg.locator(".smoke-review-node").count() == 1
        assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()
        item = pg.locator(".smoke-review-item")
        item.wait_for()
        first_label = spa_current_label(pg)
        first = by_label[first_label]
        assert first in ("workflow:klein-base-4b", "workflow:qwen-int8-edit")
        progress = pg.locator(".smoke-review-progress").inner_text()
        assert "Case 1 of 2" in progress, progress
        ctx["first"] = first

    def queue_standing_shape():
        ctx = _queue()
        item = pg.locator(".smoke-review-item")
        # The standing surface's shape (spec §7.5 C5): the
        # prompt fold and the results stand open; the contingent
        # parts — the acts, the note form, the record — stand
        # behind folds, shut, so no note control shows until its
        # fold is opened.
        assert item.locator("details.smoke-actions-area").evaluate("d => d.open") is False
        assert item.locator("textarea").count() == 0, \
            "a note control stands on the judging surface before its fold opens"
        assert item.locator("details.smoke-review-record").evaluate("d => d.open") is False
        # The prompt fold stands over the standing case: the ask
        # on the judging surface (issue #691), standing once.
        prompt_area = item.locator("details.smoke-prompt-area")
        assert prompt_area.count() == 1
        if prompt_area.evaluate("d => d.open") is False:
            spa_tap(prompt_area.locator(":scope > summary"))
        prompt_text = prompt_area.inner_text()
        assert "What was asked" in prompt_text and "a brass compass" in prompt_text, prompt_text
        assert item.locator("details.smoke-review-record .smoke-ask-stand").count() == 0
        # And the judging surface does not carry the review's
        # words — they belong to the record, behind its fold.
        assert "The compass is square" not in item.inner_text()

    def queue_pair():
        ctx = _queue()
        # The standing case is the edit (the SPA's queue presents
        # it first: its VL failure outranks the still's unjudged
        # run), so its pair stands here: given and made at the
        # same size, the made picture stretched to the given one's box.
        item = pg.locator(".smoke-review-item")
        pair = item.locator(".smoke-pair")
        assert pair.count() == 1
        # The flag stands on the item's face (issue #1048): one
        # tap from the heading row with no fold opened — the
        # actions fold keeps its own copy of the same act, deeper
        # in the item, beside Skip and Mark reviewed.
        face_flag = item.locator(":scope > .row.between > button", has_text="Flag for a look")
        assert face_flag.count() == 1, "the flag does not stand on the review item's face"
        assert face_flag.is_visible(), "the face flag is not visible on the standing item"
        # The pair's own heads, read off the pair (the item also
        # carries the notes and known-issue headings under the same
        # class), and polled: the pair's sides render on their own
        # beat after a jump. The Made head names its case (issue
        # #1039): the label it carries is the standing case's own,
        # the one the review progress line speaks.
        head_texts = []
        for _ in range(24):
            head_texts = pair.locator(".smoke-media-head").all_inner_texts()
            if "Given" in head_texts and any(h.startswith("Made — ") for h in head_texts):
                break
            pg.wait_for_timeout(250)
        assert "Given" in head_texts, head_texts
        made_heads = [h for h in head_texts if h.startswith("Made — ")]
        assert len(made_heads) == 1, head_texts
        standing_label = pg.locator(".smoke-review-progress").inner_text().split(" — ", 1)[1]
        assert made_heads[0] == f"Made — {standing_label}", (made_heads, standing_label)
        given_media = item.locator(".smoke-media", has_text="Given")
        made_media = item.locator(".smoke-media", has_text="Made")
        assert made_media.locator(".smoke-img").evaluate("i => i.complete && i.naturalWidth > 0")
        assert " eq" in (pair.get_attribute("class") or ""), pair.get_attribute("class")

        def pair_boxes():
            g = given_media.locator(".smoke-img").bounding_box()
            m = made_media.locator(".smoke-img").bounding_box()
            return g, m

        g, m = pair_boxes()
        # Shared frame no longer fills a shared frame on the
        # reviewing face (issues #1048, #1050): the given side
        # stands whole at a standing height, never the
        # cover-cropped slivers the shared frame made of several
        # references in one column — and the made side stands
        # contained whole too, its box following the picture's
        # own shape (the seeded picture is 3:1) instead of the
        # 300px cover frame, whose window showed only the middle
        # of the picture at any scroll.
        assert abs(g["width"] - m["width"]) < 2, (g, m)
        assert abs(g["height"] - 120) < 2 and g["width"] >= 72, g
        assert abs(m["width"] / m["height"] - 3.0) < 0.2, m
        assert made_media.locator(".smoke-img").evaluate(
            "i => getComputedStyle(i).objectFit") == "contain", \
            "the reviewing face's made picture is not contained whole"
        # Shared frame off: each picture at its own shape. (The
        # chip stands in the header's Settings panel — issue
        # #1066 — so open the panel before its chips.)
        chip_eq = pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                             has_text="Shared frame")
        spa_open_panel(pg, "Settings")
        try:
            spa_tap(chip_eq)
            for _ in range(8):
                if " eq" not in (pair.get_attribute("class") or ""):
                    break
                pg.wait_for_timeout(250)
            assert " eq" not in (pair.get_attribute("class") or "")
            g2, m2 = pair_boxes()
            assert abs(m2["width"] / m2["height"] - 3.0) < 0.2, m2
            assert abs(g2["width"] / g2["height"] - 1.0) < 0.2, g2
        finally:
            # The chip's state is its lit `on` class (issue
            # #1048): the label no longer prints the word.
            if "on" not in (chip_eq.get_attribute("class") or "").split():
                spa_tap(chip_eq)
        for _ in range(8):
            if " eq" in (pair.get_attribute("class") or ""):
                break
            pg.wait_for_timeout(250)
        assert " eq" in (pair.get_attribute("class") or "")

    def queue_record():
        ctx = _queue()
        item = pg.locator(".smoke-review-item")
        # The bookkeeping (issue #650): the record fold stands
        # shut on the judging surface, and opening it shows the
        # exact request and the run's details — when it ran, on
        # what machine, and its measurements.
        record = item.locator("details.smoke-review-record")
        spa_tap(record.locator(":scope > summary"))
        setup = item.locator("details.smoke-setup-request")
        assert setup.count() == 1
        if setup.evaluate("d => d.open") is False:
            spa_tap(setup.locator(":scope > summary"))
        assert "a brass compass" in item.inner_text()
        rund = item.locator("details.smoke-run-details")
        assert rund.count() == 1
        assert pg.get_by_text("Saturation", exact=False).first.is_hidden()
        spa_tap(rund.locator(":scope > summary"))
        assert pg.get_by_text("ran on e2e", exact=False).first.is_visible()
        # The run line also carries the run's peak card memory
        # (issue #916). The queue scenario seeds vram_mib 8000,
        # and this step is what keeps the line from disappearing
        # again (issue #1176).
        assert pg.get_by_text("peak card memory 8,000 MB", exact=False).first.is_visible()
        assert pg.get_by_text("Saturation", exact=False).first.is_visible()

    def queue_jumps():
        ctx = _queue()
        labels = ctx["labels"]
        first = ctx["first"]
        other = ("workflow:qwen-int8-edit" if first == "workflow:klein-base-4b"
                 else "workflow:klein-base-4b")
        # Jump to the other case through the browser: its groups
        # stand folded, one per category the queue holds — then
        # back, leaving the node standing on the edit for the
        # parts that follow.
        browser = pg.locator("details.smoke-review-browser")
        spa_tap(browser.locator(":scope > summary"))
        group_btn = browser.locator(".smoke-review-browser-group").first
        spa_tap(group_btn)
        jumps = browser.locator(".smoke-review-jump")
        assert jumps.count() == 2, f"browser shows {jumps.count()} jumps"
        jump_texts = jumps.all_inner_texts()
        assert any(labels[other] in t for t in jump_texts), jump_texts
        assert any(labels[first] in t for t in jump_texts), jump_texts
        spa_tap(jumps.filter(has_text=labels[other]).first)
        for _ in range(24):
            if spa_current_label(pg) == labels[other]:
                break
            pg.wait_for_timeout(250)
        assert spa_current_label(pg) == labels[other]
        assert "Case 2 of 2" in pg.locator(".smoke-review-progress").inner_text()
        spa_tap(jumps.filter(has_text=labels[first]).first)
        for _ in range(24):
            if spa_current_label(pg) == labels[first]:
                break
            pg.wait_for_timeout(250)
        assert spa_current_label(pg) == labels[first]


    def queue_controls_placement():
        ctx = _queue()
        # The view controls stand in the header's Settings panel
        # (issue #1066) — open it first.
        spa_open_panel(pg, "Settings")
        item = pg.locator(".smoke-review-item")
        # The pair's view controls are NOT on the item (issue
        # #691): they live in the top area (spec §7.5 C6), one
        # shared set governing every item view.
        assert item.locator(".smoke-view-controls").count() == 0
        assert pg.locator(".smoke-toparea .smoke-view-controls").count() == 1
        # The node keeps its order: head, standing case, browser.
        order = pg.eval_on_selector_all(
            ".smoke-review-node > *",
            """els => els.map(e => e.className.split(' ')[0])""")
        # The node's children in order: the head, the working area
        # (the wrapper the standing case renders inside), and the
        # browser — a details element, whose first class is the
        # shared "details".
        assert order == ["smoke-review-head", "smoke-review-working",
                         "details"], order

    def queue_controls_references():
        ctx = _queue()
        spa_open_panel(pg, "Settings")
        item = pg.locator(".smoke-review-item")
        pair = item.locator(".smoke-pair")
        refs_chip = pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                               has_text="Reference pictures")
        # The step's premise is the reference pictures standing
        # ON: the view settings persist across the scenario's
        # steps, so the step stands them on itself rather than
        # inheriting whatever an earlier step left (the groups
        # steps' idiom — a sibling's abort must not invert this
        # step's taps). The chip's state is its lit `on` class
        # (issue #1048).
        def refs_on():
            return "on" in (refs_chip.get_attribute("class") or "").split()
        if not refs_on():
            spa_tap(refs_chip)
            for _ in range(8):
                if refs_on():
                    break
                pg.wait_for_timeout(250)
        assert refs_on()
        # The reference pictures off: the given picture and its
        # heading leave; the made picture and the prompt stay.
        # Back on, the given side returns.
        spa_tap(refs_chip)
        for _ in range(8):
            if pair.locator(".smoke-input").count() == 0:
                break
            pg.wait_for_timeout(250)
        assert pair.locator(".smoke-input").count() == 0
        assert item.locator(".smoke-results-area .smoke-media-head").count() == 0
        assert "The test card" not in item.inner_text()
        # The made picture stands, and can be looked at: it loads
        # lazily below the fold, so scroll it into view the way a
        # person scrolling to it does, and let it arrive. (The
        # scroll is an evaluate: Playwright's own scroll-into-view
        # waits for a stable box, and a lazy picture has no box
        # until the scroll that loads it — the two wait on each
        # other and time out.) The picture is found in the pair
        # itself, never by its "Made" heading: the heading leaves
        # with the references (asserted just above), so a locator
        # keyed on the heading's words matches nothing once the
        # references are off — the first form of this step read
        # the made side through exactly that locator and failed
        # on the empty match, not on the picture. With the
        # references off, the pair's first picture is the made one.
        made_img = pair.locator(".smoke-img").first
        made_img.evaluate("i => i.scrollIntoView({block: 'center'})")
        for _ in range(24):
            if made_img.is_visible():
                break
            pg.wait_for_timeout(250)
        assert made_img.is_visible()
        assert item.locator("details.smoke-prompt-area").count() == 1
        spa_tap(refs_chip)
        for _ in range(8):
            if pair.locator(".smoke-media", has_text="Given").count() == 1:
                break
            pg.wait_for_timeout(250)
        assert pair.locator(".smoke-media", has_text="Given").count() == 1

    def queue_controls_layout():
        ctx = _queue()
        labels = ctx["labels"]
        first = ctx["first"]
        other = ("workflow:qwen-int8-edit" if first == "workflow:klein-base-4b"
                 else "workflow:klein-base-4b")
        spa_open_panel(pg, "Settings")
        item = pg.locator(".smoke-review-item")
        pair = item.locator(".smoke-pair")
        browser = pg.locator("details.smoke-review-browser")
        if browser.evaluate("d => d.open") is False:
            spa_tap(browser.locator(":scope > summary"))
        group_btn = browser.locator(".smoke-review-browser-group").first
        # The category button carries no aria-expanded; its
        # members render only while it stands open, so the
        # members are the state read. (The aria read returned
        # None, which read as "closed" — and the tap then shut
        # a category the pair step had left open.)
        if group_btn.locator("..").locator(".smoke-review-jump").count() == 0:
            spa_tap(group_btn)
        jumps = browser.locator(".smoke-review-jump")
        stack_chip = pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                                has_text="Top and bottom")
        side_chip = pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                               has_text="Side by side")
        # The step's premise is the side-by-side layout standing
        # on the pair — the state the steps before this one
        # leave — stood here rather than inherited, so the
        # stacked tap below is the tap that changes it.
        if " stack" in (pair.get_attribute("class") or ""):
            spa_tap(side_chip)
            for _ in range(8):
                if " side" in (pair.get_attribute("class") or ""):
                    break
                pg.wait_for_timeout(250)
        # The layout stands as chosen across cases, and the
        # chosen state shows on the top area's chips (the SPA's
        # `on` class carries what the legacy aria-pressed did).
        spa_tap(stack_chip)
        for _ in range(8):
            if " stack" in (pair.get_attribute("class") or ""):
                break
            pg.wait_for_timeout(250)
        assert " stack" in (pair.get_attribute("class") or "")
        # Across to the other case: the choice stands chosen on
        # the chips. The other case's pair carries no layout
        # class — it has no given side, and the SPA shapes only
        # two-sided pairs (itemPair in smoke/media.tsx); the
        # layout's effect is read where a pair has two sides.
        spa_tap(jumps.filter(has_text=labels[other]).first)
        for _ in range(24):
            if spa_current_label(pg) == labels[other]:
                break
            pg.wait_for_timeout(250)
        assert "on" in (stack_chip.get_attribute("class") or "").split(), \
            "the stacked layout does not stand chosen on the other case"
        assert " stack" not in (pair.get_attribute("class") or ""), \
            "a one-sided pair carries the layout class"
        spa_tap(jumps.filter(has_text=labels[first]).first)
        for _ in range(24):
            if spa_current_label(pg) == labels[first]:
                break
            pg.wait_for_timeout(250)
        assert " stack" in (pair.get_attribute("class") or ""), \
            "the stacked layout does not stand on the pair it shapes, back on the first case"
        spa_tap(side_chip)
        for _ in range(8):
            if " side" in (pair.get_attribute("class") or ""):
                break
            pg.wait_for_timeout(250)
        assert " side" in (pair.get_attribute("class") or "")

    def queue_controls_reload():
        ctx = _queue()
        labels = ctx["labels"]
        first = ctx["first"]
        other = ("workflow:qwen-int8-edit" if first == "workflow:klein-base-4b"
                 else "workflow:klein-base-4b")
        spa_open_panel(pg, "Settings")
        item = pg.locator(".smoke-review-item")
        pair = item.locator(".smoke-pair")
        stack_chip = pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                                has_text="Top and bottom")
        side_chip = pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                               has_text="Side by side")
        chip_eq = pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                             has_text="Shared frame")
        refs_chip = pg.locator(".smoke-toparea .smoke-view-controls button.chip",
                               has_text="Reference pictures")
        # Stand on the queue's head first: the parts before this
        # one leave the node where their own reads ended, and
        # the pair reads below are the head's pair (the acts
        # chain's preamble makes the same stand for its acts).
        browser = pg.locator("details.smoke-review-browser")
        if browser.evaluate("d => d.open") is False:
            spa_tap(browser.locator(":scope > summary"))
        group_btn = browser.locator(".smoke-review-browser-group").first
        # The category button carries no aria-expanded; its
        # members render only while it stands open, so the
        # members are the state read. (The aria read returned
        # None, which read as "closed" — and the tap then shut
        # a category the pair step had left open.)
        if group_btn.locator("..").locator(".smoke-review-jump").count() == 0:
            spa_tap(group_btn)
        if spa_current_label(pg) != labels[first]:
            spa_tap(browser.locator(".smoke-review-jump").filter(
                has_text=labels[first]).first)
            for _ in range(24):
                if spa_current_label(pg) == labels[first]:
                    break
                pg.wait_for_timeout(250)
        # The choices the reload must find standing are set
        # standing, not toggled blind: stacked on, shared frame
        # off, references off — each tapped only if it does not
        # already stand so (the chips' state is the lit `on`
        # class, issue #1048; the layout's is the pair's class).
        if " stack" not in (pair.get_attribute("class") or ""):
            spa_tap(stack_chip)
            for _ in range(8):
                if " stack" in (pair.get_attribute("class") or ""):
                    break
                pg.wait_for_timeout(250)
        if "on" in (chip_eq.get_attribute("class") or "").split():
            spa_tap(chip_eq)
            for _ in range(8):
                if "on" not in (chip_eq.get_attribute("class") or "").split():
                    break
                pg.wait_for_timeout(250)
        if "on" in (refs_chip.get_attribute("class") or "").split():
            spa_tap(refs_chip)
            for _ in range(8):
                if "on" not in (refs_chip.get_attribute("class") or "").split():
                    break
                pg.wait_for_timeout(250)
        # The choices survive a reload: the layout, the size
        # and the references all stand as left — read back on
        # the queue's head, because the position itself does not
        # persist on the SPA: the browser jumps back to the edit.
        pg.reload()
        pg.wait_for_selector(".smoke-review-item")
        # The chips stand in the header's Settings panel (issue
        # #1066); open it before reading their standing states
        # back.
        spa_open_panel(pg, "Settings")
        assert spa_current_label(pg) == labels[first], \
            "after the reload the node does not stand on the queue's head"
        assert "on" in (stack_chip.get_attribute("class") or "").split()
        # The chips' labels carry no state word (issue #1048):
        # the exact label stands, and the off state reads off
        # the unlit class — the same facts the "off" words
        # carried, read from the element that carries them now.
        assert chip_eq.inner_text() == "Shared frame", chip_eq.inner_text()
        assert "on" not in (chip_eq.get_attribute("class") or "").split(), \
            "same size stands chosen after the reload"
        assert refs_chip.inner_text() == "Reference pictures", refs_chip.inner_text()
        assert "on" not in (refs_chip.get_attribute("class") or "").split(), \
            "the reference pictures stand chosen after the reload"
        browser = pg.locator("details.smoke-review-browser")
        if browser.evaluate("d => d.open") is False:
            spa_tap(browser.locator(":scope > summary"))
        group_btn = browser.locator(".smoke-review-browser-group").first
        # The category button carries no aria-expanded; its
        # members render only while it stands open, so the
        # members are the state read. (The aria read returned
        # None, which read as "closed" — and the tap then shut
        # a category the pair step had left open.)
        if group_btn.locator("..").locator(".smoke-review-jump").count() == 0:
            spa_tap(group_btn)
        spa_tap(browser.locator(".smoke-review-jump").filter(has_text=labels[other]).first)
        for _ in range(24):
            if spa_current_label(pg) == labels[other]:
                break
            pg.wait_for_timeout(250)
        assert spa_current_label(pg) == labels[other]
        spa_tap(refs_chip)
        # Back to the edit for the pair reads: the still's pair
        # has no given side to show or shape.
        spa_tap(browser.locator(".smoke-review-jump").filter(has_text=labels[first]).first)
        for _ in range(24):
            if spa_current_label(pg) == labels[first]:
                break
            pg.wait_for_timeout(250)
        assert spa_current_label(pg) == labels[first]
        item = pg.locator(".smoke-review-item")
        pair = item.locator(".smoke-pair")
        for _ in range(8):
            if item.locator(".smoke-media", has_text="Given").count() == 1:
                break
            pg.wait_for_timeout(250)
        assert " stack" in (pair.get_attribute("class") or ""), pair.get_attribute("class")
        assert " eq" not in (pair.get_attribute("class") or "")
        spa_tap(side_chip)
        spa_tap(chip_eq)
        for _ in range(8):
            cls = pair.get_attribute("class") or ""
            if " side" in cls and " eq" in cls:
                break
            pg.wait_for_timeout(250)
        cls = pair.get_attribute("class") or ""
        assert " side" in cls and " eq" in cls, cls


    def queue_acts_chain():
        ctx = _queue()
        labels = ctx["labels"]
        # Stand on the edit before its note act: the parts before
        # this one leave the node where their own reads ended (a
        # reload stands it on the queue's head), and this chain's
        # acts belong to the edit.
        browser = pg.locator("details.smoke-review-browser")
        if browser.evaluate("d => d.open") is False:
            spa_tap(browser.locator(":scope > summary"))
        group_btn = browser.locator(".smoke-review-browser-group").first
        # The category button carries no aria-expanded; its
        # members render only while it stands open, so the
        # members are the state read. (The aria read returned
        # None, which read as "closed" — and the tap then shut
        # a category the pair step had left open.)
        if group_btn.locator("..").locator(".smoke-review-jump").count() == 0:
            spa_tap(group_btn)
        spa_tap(browser.locator(".smoke-review-jump").filter(
            has_text=labels["workflow:qwen-int8-edit"]).first)
        for _ in range(24):
            if spa_current_label(pg) == labels["workflow:qwen-int8-edit"]:
                break
            pg.wait_for_timeout(250)
        assert spa_current_label(pg) == labels["workflow:qwen-int8-edit"], \
            "the acts chain does not stand on the edit"
        # A note on the edit is the review (issue #693): the
        # words land, the case is reviewed, and the queue
        # advances to the still. The edit passed, so its note
        # form carries the #849 explanation instead of a flag
        # checkbox — no flag is offered on a passed case's form.
        item = pg.locator(".smoke-review-item")
        spa_tap(item.locator("details.smoke-actions-area > summary"))
        block = item.locator(".smoke-notes").first
        spa_tap(block.get_by_role("button", name="Add a note"))
        assert block.locator("input[type='checkbox']").count() == 0, \
            "a flag checkbox stands on a passed case's note form"
        block.locator("textarea.note-input").fill("The highlight is blown out.")
        spa_tap(block.get_by_role("button", name="Save the note"))
        for _ in range(24):
            rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
            brow = rows["workflow:qwen-int8-edit"]
            if brow["review"] is not None and any(
                    n["text"] == "The highlight is blown out." for n in brow["notes"]):
                break
            pg.wait_for_timeout(250)
        brow = rows["workflow:qwen-int8-edit"]
        mine = [n for n in brow["notes"] if n["text"] == "The highlight is blown out."]
        assert len(mine) == 1 and mine[0]["flagged"] is False, brow["notes"]
        # The note stands on the record as her verdict words
        # (issue #849): on a passed case a worded note IS the
        # person's fail verdict in the payload, beside the review
        # it worked — the legacy payload kept the two apart, the
        # SPA-era one counts the note itself (probe-measured
        # during this migration: the review POST lands and the
        # row's person_fail is this very note). The not-a-flag
        # fact is asserted on the note itself above.
        assert brow["review"] is not None, brow
        assert brow["person_fail"] is not None and \
            brow["person_fail"]["text"] == "The highlight is blown out.", brow
        for _ in range(24):
            if spa_current_label(pg) == labels["workflow:klein-base-4b"]:
                break
            pg.wait_for_timeout(250)
        assert spa_current_label(pg) == labels["workflow:klein-base-4b"], \
            "the queue did not advance to the still after the note"
        assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()
        assert "Case 1 of 1" in pg.locator(".smoke-review-progress").inner_text()

        # An empty note is refused: nothing is written, nothing
        # is reviewed, the case still stands.
        item = pg.locator(".smoke-review-item")
        if item.locator("details.smoke-actions-area").evaluate("d => d.open") is False:
            spa_tap(item.locator("details.smoke-actions-area > summary"))
        block = item.locator(".smoke-notes").first
        if block.get_by_role("button", name="Add a note").count():
            spa_tap(block.get_by_role("button", name="Add a note"))
        before = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
        spa_tap(block.get_by_role("button", name="Save the note"))
        pg.wait_for_timeout(500)
        after = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
        arow = after["workflow:klein-base-4b"]
        assert len(arow["notes"]) == len(before["workflow:klein-base-4b"]["notes"]), arow["notes"]
        assert arow["person_fail"] is None and arow["review"] is None, arow
        assert spa_current_label(pg) == labels["workflow:klein-base-4b"], \
            "the still left the standing place after the refused note"
        assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()

        # Skip the still: it stays the standing case (it is the
        # only one left) and carries its skip in the payload —
        # the SPA's progress line has no "skipped earlier"
        # wording; the skip's standing is the payload's word and
        # the case's place alone at the queue's back.
        spa_tap(item.get_by_role("button", name="Skip for now"))
        for _ in range(24):
            rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
            if rows["workflow:klein-base-4b"]["skip"] is not None:
                break
            pg.wait_for_timeout(250)
        assert rows["workflow:klein-base-4b"]["skip"] is not None, rows["workflow:klein-base-4b"]
        assert spa_current_label(pg) == labels["workflow:klein-base-4b"], \
            "the skipped still does not stand at the queue's back"
        assert "Case 1 of 1" in pg.locator(".smoke-review-progress").inner_text()
        assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()

        # Mark it reviewed: the queue empties and the node
        # leaves the page; all three cases stand in the band.
        spa_tap(item.get_by_role("button", name="Mark reviewed"))
        for _ in range(24):
            if pg.locator(".smoke-review-node").count() == 0:
                break
            pg.wait_for_timeout(250)
        assert pg.locator(".smoke-review-node").count() == 0, \
            "the review node stands with an empty queue"
        spa_open_status(pg)
        assert "need your eyes" not in pg.locator(".smoke-verdict").inner_text()
        assert set(spa_pool_labels(pg, "Reviewed")) == {
            labels[cid] for cid in ("workflow:klein-base-4b", "workflow:qwen-int8-edit",
                                    "workflow:guide-redraw")}, \
            spa_pool_labels(pg, "Reviewed")
        # The edit's own band row carries its review on its
        # face: one badge, and the record's reviewed line.
        band = spa_pool(pg, "Reviewed")
        orow = band.locator(".smoke-row",
                            has=pg.locator(f'b:text-is("{labels["workflow:qwen-int8-edit"]}")'))
        spa_open_item(orow)
        assert orow.locator(":scope > .row.between .badge").count() == 1
        assert "Reviewed by a person" in orow.inner_text()
        pg.screenshot(path=str(shots / "57-smoke-review-queue.png"), full_page=True)
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    def queue_cleanup():
        unstaged(_queue_holder)

    r.step('smoke review queue: the verdict counts two needing eyes; the Reviewed band stands folded with the reviewed case in it', queue_lands)
    r.step("smoke review queue: the reviewed case's row carries its failure badge and the proof's words", queue_reviewed_row)
    # The steps after this one that read the standing case it names
    # (through ctx["first"]) declare the dependency: if the node does
    # not stand, they skip instead of failing on the missing name —
    # the dependency is the exception, visible as such (issue #995).
    standing = "smoke review queue: the node stands over the queue, one case standing for judging"
    r.step(standing, queue_standing_item)
    r.step("smoke review queue: the standing case's shape — folds shut, the ask standing, the review's words in the record", queue_standing_shape)
    r.step("smoke review queue: the pair stands given and made at the same size, and the flag stands on the item's face", queue_pair, needs=(standing,))
    r.step('smoke review queue: the record carries the run — the exact request and its details behind the fold', queue_record)
    r.step('smoke review queue: the browser jumps between cases and back', queue_jumps, needs=(standing,))
    r.step('smoke review queue: view controls live in the top area, and the node keeps its order', queue_controls_placement)
    r.step('smoke review queue: the reference pictures leave and return from the top area', queue_controls_references)
    r.step('smoke review queue: the layout choice stands across cases', queue_controls_layout, needs=(standing,))
    r.step('smoke review queue: the view choices survive a reload and stand as left', queue_controls_reload, needs=(standing,))
    r.step('smoke review queue: a note is the review; an empty note is refused; skip holds the case; mark reviewed empties the queue', queue_acts_chain)
    r.step('smoke review queue: the ledger swap is restored', queue_cleanup)

    def _groups_setup(holder):
        # The review node's grouped arrangement (issue #582), in real
        # mode against this step's own seeded ledger: three cases
        # need eyes — two edits, one still the VL review failed.
        # Grouped by method they form two groups; the same words land
        # on every member of the edit group as per-case notes naming
        # the group, and the note reviews each member as it lands
        # (issue #693); grouped by model each case stands under its
        # own run's model; a group skip stamps every member; and when
        # the last case is reviewed the node is gone from the page.
        # On the SPA (issue #915): the solo/group toggle lives in the
        # top area; groups are their summary's words; there is no
        # queue browser in the grouped arrangement — the counts the
        # browser's headings carried stand on the group summaries
        # themselves; a group's shared ask stands in its prompt fold
        # ("What was asked of all of them"), and a group whose members
        # were asked different things says so in words where the
        # legacy page stood each member's ask in plain sight (the
        # members' own asks live in their records, read below); the
        # group note's words land as "In the {group} group — …" (the
        # SPA's naming, in place of the legacy "Left for the whole
        # group:" prefix) behind "Save the group note"; and the two
        # edits queue on their VL reviews' flags, not a person's —
        # on the SPA a wordless person flag on a passed case never
        # queues (issue #918).
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-groups-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (40, 120, 200)).save(src)

        def seed(case_id, verdict, review=None, prompt="a brass compass"):
            case = cases[case_id]
            fields = smoke_artifacts.keep(case_id, [src], verdict, None,
                                          at="2026-12-07T05:00:00-06:00",
                                          ledger_file=ledger_file)
            fields["request"] = {"prompt": prompt, "negative": None,
                                 "seed": 4242, "size": [512, 512],
                                 "workflow": case.workflows[0],
                                 "models": list(case.models), "settings": {}}
            entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "e2e",
                     "profile": "rtx3080-16gb", "verdict": verdict, "seconds": 9.0,
                     "vram_mib": 8000, "fingerprint": case.fingerprint,
                     "measurements": {"saturation": 0.8}, "problems": [],
                     "notProven": [], **fields}
            if review is not None:
                entry["review"] = review
            smoke_ledger.record(case_id, entry, ledger_file)
            return entry

        def vl_review(case_id):
            return {
                "at": "2026-12-07T05:05:00-06:00",
                "fingerprint": cases[case_id].fingerprint,
                "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                "outcome": "fail",
                "answers": {"performed": True, "looks_correct": False, "clear": True},
                "explanation": "The compass is square, not round."}

        entry_a = seed("workflow:klein-base-4b", "pass", review=vl_review("workflow:klein-base-4b"))
        entry_b = seed("workflow:qwen-int8-edit", "pass", review=vl_review("workflow:qwen-int8-edit"))
        # The second edit was asked a different thing from the first:
        # the ask assertions below read the difference (issue #691).
        entry_c = seed("workflow:klein-base-4b-edit", "pass",
                       review=vl_review("workflow:klein-base-4b-edit"),
                       prompt="a silver astrolabe")
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        for cid, entry in (("workflow:klein-base-4b", entry_a),
                           ("workflow:qwen-int8-edit", entry_b),
                           ("workflow:klein-base-4b-edit", entry_c)):
            smoke_notes.add(notes_doc, cid,
                            "VL review flagged this result — the reviewing model answered No.",
                            flagged=True, by="VL review", entry=entry)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        labels = {row["case"]: row["label"]
                  for row in r.api("/smoke")[1]["workflows"]}
        return {"labels": labels}

    _groups_holder = {}
    _groups = staged(_groups_holder, _groups_setup)

    def groups_landing():
        ctx = _groups()
        labels = ctx["labels"]
        spa_goto(pg, base)
        assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()
        pg.locator(".smoke-review-item").wait_for()

        def group_with(text):
            return pg.locator("details.smoke-review-group",
                              has=pg.locator("summary", has_text=text)).first

        def open_group(text):
            g = group_with(text)
            if g.evaluate("d => d.open") is False:
                spa_tap(g.locator(":scope > summary"))
            return g

        # In groups, by method: the two edits stand together,
        # the still stands alone — two groups over the queue. (The
        # chip stands in the header's Settings panel — issue
        # #1066 — so open it first.)
        spa_open_panel(pg, "Settings")
        spa_tap(pg.locator(".smoke-toparea button.chip", has_text="In groups"))
        pg.locator("details.smoke-review-group").first.wait_for()
        for _ in range(24):
            if pg.locator("details.smoke-review-group").count() == 2:
                break
            pg.wait_for_timeout(250)
        assert pg.locator("details.smoke-review-group").count() == 2

        # No queue browser stands in the grouped arrangement:
        # each group's own summary carries its member count.
        assert pg.locator("details.smoke-review-browser").count() == 0, \
            "a queue browser stands in the grouped arrangement"
        summaries = pg.eval_on_selector_all(
            "details.smoke-review-group > summary",
            "els => els.map(e => e.textContent)")
        assert any("— 2 cases" in t for t in summaries), summaries
        assert any("— 1 case" in t for t in summaries), summaries

        # The edit group's pictures stand at a glance (issue
        # #650): one cell per member, its made picture in it.
        edit_card = open_group("2 cases")
        assert edit_card.locator(".smoke-review-shot").count() == 2, \
            "the edit group does not show both members in its grid"
        assert edit_card.locator(".smoke-review-shot img.smoke-img").count() == 2, \
            "the members' made pictures are not in the group's grid"

        ctx["group_with"] = group_with
        ctx["open_group"] = open_group

    def groups_refs_toggle():
        ctx = _groups()
        labels = ctx["labels"]
        group_with = ctx["group_with"]
        open_group = ctx["open_group"]
        # The top area's toggles govern the grouped arrangement
        # too: with the reference pictures off, a member's record
        # keeps its made picture but loses the heading that
        # labels it, and the group's grid of made pictures
        # stands untouched. Back on, the heading returns.
        # The step's premise is the references ON at its start,
        # and the view settings persist across the whole
        # scenario's steps (the surface keeps them in
        # localStorage), so the step stands them on itself
        # rather than inheriting whatever an earlier step left —
        # a sibling step's abort used to leave them off and this
        # step failed on the missing heading before it ever
        # reached the toggle it exists to exercise.
        refs_chip = pg.locator(".smoke-toparea button.chip",
                               has_text="Reference pictures")
        spa_open_panel(pg, "Settings")
        # The chip's state is its lit `on` class (issue #1048):
        # the label no longer prints the on/off word the read
        # used to suffix-match.
        def refs_on():
            return "on" in (refs_chip.get_attribute("class") or "").split()
        if not refs_on():
            spa_tap(refs_chip)
            for _ in range(8):
                if refs_on():
                    break
                pg.wait_for_timeout(250)
        assert refs_on(), refs_chip.inner_text()
        edit = open_group("2 cases")
        member = edit.locator(".smoke-group-member").first
        # The record fold can be re-shut by a refetch landing
        # between the tap and the read; re-tap while it stands shut.
        for _ in range(24):
            summ = member.locator("details > summary", has_text="Full record and notes").first
            if summ.count() and summ.evaluate("s => s.parentElement.open") is False:
                spa_tap(summ)
            if member.locator(".smoke-pair .smoke-media-head", has_text="Made").count() == 1:
                break
            pg.wait_for_timeout(250)
        assert member.locator(".smoke-pair .smoke-media-head", has_text="Made").count() == 1
        spa_tap(refs_chip)
        for _ in range(24):
            if member.locator(".smoke-pair .smoke-media-head").count() == 0:
                break
            pg.wait_for_timeout(250)
        assert member.locator(".smoke-pair .smoke-media-head").count() == 0, \
            "a media heading stands in a member's record with the references off"
        assert member.locator(".smoke-media .smoke-img").count() >= 1, \
            "the member's made picture left with the references"
        assert edit.locator(".smoke-review-shot img.smoke-img").count() == 2, \
            "the group's grid lost a made picture with the references off"
        spa_tap(refs_chip)
        for _ in range(24):
            if member.locator(".smoke-pair .smoke-media-head", has_text="Made").count() == 1:
                break
            pg.wait_for_timeout(250)
        assert member.locator(".smoke-pair .smoke-media-head", has_text="Made").count() == 1, \
            "the heading did not return with the references"


    def groups_asks():
        ctx = _groups()
        labels = ctx["labels"]
        group_with = ctx["group_with"]
        open_group = ctx["open_group"]
        # The ask stands in the grouped arrangement too (issue
        # #691), from the held payload: the two edits were asked
        # different things, so no ask stands at their group — the
        # group says so in words, and each member's own ask
        # stands in its own record. The still is a group of one,
        # sharing its ask with itself: the ask stands once, at
        # the group, and the member does not repeat it.
        # (Reaching the still's group needs a summary tap on a
        # closed group — the switch issue #994 tracked, fixed
        # in this PR: a group's toggle report now carries the
        # group's own key, so the previous group's closing can
        # no longer undo the selection the tap just made. This
        # step's second half is the switch's standing proof.)
        edit = open_group("2 cases")
        assert "These cases were not all asked the same thing" in edit.inner_text(), \
            "the edit group does not word that its members were asked different things"
        member_texts = {}
        for cid in ("workflow:qwen-int8-edit", "workflow:klein-base-4b-edit"):
            m = edit.locator(".smoke-group-member",
                             has=pg.locator(f'b:text-is("{labels[cid]}")'))
            spa_open_item(m)
            member_texts[cid] = m.inner_text()
        assert "a brass compass" in member_texts["workflow:qwen-int8-edit"], \
            member_texts["workflow:qwen-int8-edit"]
        assert "a silver astrolabe" in member_texts["workflow:klein-base-4b-edit"], \
            member_texts["workflow:klein-base-4b-edit"]
        solo = open_group("1 case")
        area = solo.locator(":scope > details.smoke-prompt-area")
        area.evaluate("d => { d.open = true; }")
        group_ask_text = area.inner_text()
        assert "What was asked of all of them" in group_ask_text, group_ask_text
        assert "a brass compass" in group_ask_text, group_ask_text
        assert solo.locator(".smoke-ask-stand").count() == 1, \
            "the shared ask does not stand exactly once, at the group"


    def groups_by_model():
        ctx = _groups()
        labels = ctx["labels"]
        group_with = ctx["group_with"]
        open_group = ctx["open_group"]
        # By model: the queue re-groups under each run's own
        # model — the expected groups are derived from the
        # payload's rows the way the surface derives them (the
        # run's first named model), and every queue case stands
        # in exactly one of them.
        queue_rows = [row for row in r.api("/smoke")[1]["workflows"]
                      if row["case"] in labels and row["case"] in
                      ("workflow:klein-base-4b", "workflow:qwen-int8-edit",
                       "workflow:klein-base-4b-edit")]
        want_models = {(row["entry"]["request"].get("models") or ["No model recorded"])[0]
                       for row in queue_rows}
        spa_tap(pg.locator(".smoke-browse-head button.chip", has_text="By model"))
        for _ in range(24):
            if pg.locator("details.smoke-review-group").count() == len(want_models):
                break
            pg.wait_for_timeout(250)
        assert pg.locator("details.smoke-review-group").count() == len(want_models), \
            f"by model the queue forms {pg.locator('details.smoke-review-group').count()} groups, not {len(want_models)}"
        spa_tap(pg.locator(".smoke-browse-head button.chip", has_text="By method"))
        for _ in range(24):
            if pg.locator("details.smoke-review-group").count() == 2:
                break
            pg.wait_for_timeout(250)
        assert pg.locator("details.smoke-review-group").count() == 2


    def groups_words_and_clear():
        ctx = _groups()
        labels = ctx["labels"]
        group_with = ctx["group_with"]
        open_group = ctx["open_group"]
        # The same words on the whole edit group: each member's
        # own record gains a note carrying the words and naming
        # the group — no group-only shadow state — and the note
        # is the review (issue #693): both members are reviewed
        # as the words land, with no separate Mark all reviewed
        # tap, and the group leaves the queue.
        edit = open_group("2 cases")
        spa_tap(edit.locator("details.smoke-actions-area > summary"))
        edit.locator(".smoke-review-group-actions textarea.note-input").fill(
            "Both corners are clipped the same way.")
        edit.locator(".smoke-review-group-actions input[type='checkbox']").check()
        spa_tap(edit.get_by_role("button", name="Save the group note"))
        # The words land member by member (each is its own note
        # write, then its own review), so the wait is for the
        # note AND the review on BOTH members — reading the
        # second member from the snapshot that first shows the
        # first member's note races the writes.
        edit_label = None
        want_text = "In the Changing pictures group — Both corners are clipped the same way."
        for _ in range(24):
            rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
            hits = {cid: [n for n in rows[cid]["notes"] if n["text"] == want_text]
                    for cid in ("workflow:qwen-int8-edit", "workflow:klein-base-4b-edit")}
            if all(hits.values()) and all(
                    rows[cid]["review"] is not None for cid in hits):
                edit_label = want_text
                break
            pg.wait_for_timeout(250)
        assert edit_label, f"the group note never landed as {want_text!r}"
        for cid in ("workflow:qwen-int8-edit", "workflow:klein-base-4b-edit"):
            notes = rows[cid]["notes"]
            mine = [n for n in notes if n["text"] == edit_label]
            assert len(mine) == 1 and mine[0]["flagged"], (cid, notes)
            assert rows[cid]["review"] is not None, \
                "the group note did not mark its member reviewed"
        still_notes = rows["workflow:klein-base-4b"]["notes"]
        assert not any("Both corners" in n["text"] for n in still_notes), still_notes
        assert rows["workflow:klein-base-4b"]["review"] is None
        for _ in range(24):
            if pg.locator("details.smoke-review-group").count() == 1 and \
                    "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text():
                break
            pg.wait_for_timeout(250)
        assert pg.locator("details.smoke-review-group").count() == 1, \
            "the noted group did not leave the queue"
        assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()

        # Skip the group of one (the still): its member carries
        # the skip, unjudged, and the group sinks in the order.
        solo = open_group("1 case")
        spa_tap(solo.locator("details.smoke-actions-area > summary"))
        spa_tap(solo.get_by_role("button", name="Skip the group"))
        for _ in range(24):
            rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
            if rows["workflow:klein-base-4b"]["skip"] is not None:
                break
            pg.wait_for_timeout(250)
        a = rows["workflow:klein-base-4b"]
        assert a["skip"] is not None and a["review"] is None, a

        # One case left — the skipped still. Work it one at a
        # time: the node stands on it, and reviewing it empties
        # the queue. (The SPA's progress line carries no
        # "skipped earlier" wording — the case's place at the
        # back of the queue is the skip's standing, read here
        # from the progress line and the payload together.)
        spa_open_panel(pg, "Settings")
        spa_tap(pg.locator(".smoke-toparea button.chip", has_text="One at a time"))
        item = pg.locator(".smoke-review-item")
        item.wait_for()
        assert spa_current_label(pg) == labels["workflow:klein-base-4b"]
        assert "Case 1 of 1" in pg.locator(".smoke-review-progress").inner_text()
        spa_tap(item.locator("details.smoke-actions-area > summary"))
        spa_tap(item.get_by_role("button", name="Mark reviewed"))

        # The queue is empty, so the node is gone from the page
        # entirely: nothing needs review, so nothing of it shows.
        for _ in range(24):
            if pg.locator(".smoke-review-node").count() == 0:
                break
            pg.wait_for_timeout(250)
        assert pg.locator(".smoke-review-node").count() == 0, \
            "the review node stands with nothing to review"
        spa_open_status(pg)
        assert set(spa_pool_labels(pg, "Reviewed")) == {
            labels[cid] for cid in ("workflow:klein-base-4b", "workflow:qwen-int8-edit",
                                    "workflow:klein-base-4b-edit")}, \
            spa_pool_labels(pg, "Reviewed")
        pg.screenshot(path=str(shots / "58-smoke-review-groups.png"), full_page=True)
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke review groups: grouped by method/model, group words on every member, group skip and review, section hidden when clear', groups_landing)
    r.step('smoke review groups: the reference pictures toggle governs the grouped arrangement too', groups_refs_toggle)
    r.step("smoke review groups: differing asks are worded at the group, each member's own ask in its record, a shared ask stands once at the group", groups_asks)
    r.step('smoke review groups: grouped by model, every queue case stands in exactly one group', groups_by_model)
    r.step('smoke review groups: the same words land on every member and review them; a group skip stamps every member; the section hides when the queue clears', groups_words_and_clear)
    def groups_cleanup():
        unstaged(_groups_holder)
    r.step('smoke review groups: the ledger swap is restored', groups_cleanup)

    def _advance_setup(holder):
        # After a group act, the next group presents itself (issue
        # #687): its section stands open and in the viewport, ready to
        # work — for mark-reviewed (the acted group leaves) and for
        # skip (it sinks to the back and the stand wraps to the head).
        # Seeded with four cases the checkers could not judge — two
        # edits, a still and a masked fix, three groups by method,
        # worked in order down the queue.
        # On the SPA (issue #915): groups carry no data-group key — a
        # group is its summary's words ("Changing pictures — 2
        # cases"), its members are its member blocks, and exactly one
        # group stands open at a time, so presenting itself is that
        # open state arriving with its summary in view. Two shape
        # differences from the legacy surface are named, not hidden:
        # the seeds queue on UNJUDGED runs, the plainest queue
        # ticket; a flag-only group note parks the group out of the
        # queue (issue #1691 — an unresolved person-flag is itself
        # the park, until the flag is dispositioned), which pass 3
        # asserts as the surface's shape; and the passes walk the
        # groups in presentation order (skip, then review, then
        # flag — the park wraps the stand to the head), because the
        # stand's own advance is this scenario's subject: each pass
        # works the group the previous pass presented. (The walk
        # was once also the ONLY road between groups — a closed
        # group's summary could not be tapped open, issue #994 —
        # but that switch is fixed in this PR; the groups scenario
        # above proves it.)
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-advance-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (40, 120, 200)).save(src)

        def seed(case_id):
            case = cases[case_id]
            fields = smoke_artifacts.keep(case_id, [src], "pass", None,
                                          at="2026-12-07T05:00:00-06:00",
                                          ledger_file=ledger_file)
            fields["request"] = {"prompt": "a brass compass", "negative": None,
                                 "seed": 4242, "size": [512, 512],
                                 "workflow": case.workflows[0], "models": [],
                                 "settings": {}}
            entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "e2e",
                     "profile": "rtx3080-16gb", "verdict": "unjudged", "seconds": 9.0,
                     "vram_mib": 8000, "fingerprint": case.fingerprint,
                     "measurements": {"saturation": 0.8}, "problems": [],
                     "notProven": [], **fields}
            smoke_ledger.record(case_id, entry, ledger_file)
            return entry

        for cid in ("workflow:qwen-int8-edit", "workflow:klein-base-4b-edit",
                    "workflow:klein-base-4b", "workflow:proportion-fix"):
            seed(cid)

        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        def rows():
            return {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}

        by_label = {row["label"]: cid for cid, row in rows().items()}
        return {"rows": rows, "by_label": by_label}

    _advance_holder = {}
    _advance = staged(_advance_holder, _advance_setup)

    def advance_landing():
        ctx = _advance()
        rows = ctx["rows"]
        by_label = ctx["by_label"]
        spa_goto(pg, base)
        pg.wait_for_selector(".smoke-review-head")
        assert "Reviewing · 4 to go" in pg.locator(".smoke-review-head").inner_text()
        # The chip stands in the header's Settings panel (issue
        # #1066) — open it first.
        spa_open_panel(pg, "Settings")
        spa_tap(pg.locator(".smoke-toparea button.chip", has_text="In groups"))
        pg.locator("details.smoke-review-group").first.wait_for()
        for _ in range(24):
            if pg.locator("details.smoke-review-group").count() == 3:
                break
            pg.wait_for_timeout(250)
        assert pg.locator("details.smoke-review-group").count() == 3
        pg.locator(".smoke-review-node").scroll_into_view_if_needed()

        def cards():
            return pg.eval_on_selector_all(
                "details.smoke-review-group",
                """els => els.map(d => { const s = d.querySelector(':scope > summary');
                   const r = s.getBoundingClientRect();
                   return { label: s.textContent.split(' — ')[0], open: d.open,
                            top: r.top, bottom: r.bottom }; })""")

        def card(label):
            idx = next(i for i, c in enumerate(cards()) if c["label"] == label)
            return pg.locator("details.smoke-review-group").nth(idx)

        def members_of(label):
            return [by_label[t] for t in card(label).locator(
                ".smoke-group-member .row.between b").all_inner_texts()]

        def presented(label):
            # The named group stands open with its summary in
            # the viewport — the working surface, presented.
            # The check does not scroll: presenting is the
            # surface's own act (measured: after a group skip
            # the next group's summary lands in view on its
            # own), so a group the check has to scroll to is a
            # group that was not presented. The resting top is
            # emergent — no scroll act exists; the surface
            # re-renders and the browser's anchoring settles
            # where it settles — and round 6's flag row grew
            # the open groups, moving the rest a few px above
            # the viewport's top edge (measured -4.5). The
            # check's meaning is unchanged — open, with the
            # summary in view — so the bound allows a quarter
            # of the summary's height above the top, and no
            # more: a group resting further up was not
            # presented, it was scrolled past.
            for _ in range(24):
                vh = pg.evaluate("window.innerHeight")
                hit = [c for c in cards() if c["label"] == label]
                if hit and hit[0]["open"] \
                        and hit[0]["top"] >= -(hit[0]["bottom"] - hit[0]["top"]) / 4 \
                        and hit[0]["top"] < vh and hit[0]["bottom"] > 0:
                    return True
                pg.wait_for_timeout(250)
            return False

        order = [c["label"] for c in cards()]
        g1, g2, g3 = order
        assert cards()[0]["open"], "the first group does not start open"

        ctx["cards"] = cards
        ctx["card"] = card
        ctx["members_of"] = members_of
        ctx["presented"] = presented
        ctx["order"] = order

    def advance_passes():
        ctx = _advance()
        rows = ctx["rows"]
        by_label = ctx["by_label"]
        cards = ctx["cards"]
        card = ctx["card"]
        members_of = ctx["members_of"]
        presented = ctx["presented"]
        g1, g2, g3 = ctx["order"]
        # The passes walk the groups in the order the surface
        # presents them: a group is worked when it stands
        # presented, because the stand's own advance is what
        # this scenario exercises — each pass takes the group
        # the previous pass's act presented.
        # Pass 1 — skip the first group: it sinks to the back
        # of the queue, and the second group presents itself.
        first = card(g1)
        m1 = members_of(g1)
        assert m1, "the first group shows no members to act on"
        spa_tap(first.locator("details.smoke-actions-area > summary"))
        spa_tap(first.get_by_role("button", name="Skip the group"))
        for _ in range(24):
            got = rows()
            if all(got[c]["skip"] is not None for c in m1):
                break
            pg.wait_for_timeout(250)
        got = rows()
        assert all(got[c]["skip"] is not None for c in m1), \
            "the group's skips never landed on every member"
        assert presented(g2), \
            f"after the group skip, the next group does not present itself: {cards()}"

        # Pass 2 — mark the presented group reviewed: it
        # leaves the queue, and the third group presents
        # itself. The section's going is polled, not read off
        # the back of the records wait: the store shows the
        # review the moment the write lands, a breath before
        # the page's own re-render takes the section away.
        second = card(g2)
        assert presented(g2), f"the second group does not stand presented: {cards()}"
        m2 = members_of(g2)
        assert m2, "the second group shows no members to act on"
        spa_tap(second.locator("details.smoke-actions-area > summary"))
        spa_tap(second.get_by_role("button", name="Mark all reviewed"))
        for _ in range(24):
            got = rows()
            if all(got[c]["review"] is not None for c in m2):
                break
            pg.wait_for_timeout(250)
        got = rows()
        assert all(got[c]["review"] is not None for c in m2), \
            "the group's reviews never landed on every member"
        for _ in range(24):
            if all(c["label"] != g2 for c in cards()):
                break
            pg.wait_for_timeout(250)
        assert all(c["label"] != g2 for c in cards()), \
            "the reviewed group still stands in the node"
        assert presented(g3), \
            f"after the group review, the next group does not present itself: {cards()}"

        # Pass 3 — flag the presented group, with no words:
        # the flag lands on every member and is not a verdict
        # — no member is failed on it or reviewed by it. The
        # flag is the person's own, though, and an unresolved
        # person-flag parks its case (issue #1691): the group
        # leaves the queue for the Flagged band until the flags
        # are dispositioned, and the stand wraps to the head.
        third = card(g3)
        m3 = members_of(g3)
        assert m3, "the third group shows no members to act on"
        spa_tap(third.locator("details.smoke-actions-area > summary"))
        third.locator(".smoke-review-group-actions input[type='checkbox']").check()
        spa_tap(third.get_by_role("button", name="Save the group note"))
        for _ in range(24):
            got = rows()
            if all(any(n["flagged"] and not n["text"]
                       for n in got[c]["notes"]) for c in m3):
                break
            pg.wait_for_timeout(250)
        got = rows()
        assert all(any(n["flagged"] and not n["text"]
                       for n in got[c]["notes"]) for c in m3), \
            "the group's wordless flag never landed on every member"
        assert all(got[c]["person_fail"] is None for c in m3), \
            "the group's flag alone stood as a member's fail verdict"
        assert all(got[c]["review"] is None for c in m3), \
            "the group's flag alone marked a member reviewed"
        assert all(got[c]["person_flag"] is not None for c in m3), \
            "the group's flag does not stand on every member"
        for _ in range(24):
            if all(c["label"] != g3 for c in cards()):
                break
            pg.wait_for_timeout(250)
        assert all(c["label"] != g3 for c in cards()), \
            f"the flagged group still stands in the queue: {cards()}"
        assert pg.locator("details.smoke-review-group").count() == 1, \
            "more than the head group stands after the flag parked the third"

        # Pass 4 — with the flagged group parked, the stand has
        # wrapped to the head on its own: the first group
        # presents itself again. (Read before the band is opened
        # below: presenting is the surface's own act, checked
        # before the check itself scrolls anywhere.)
        assert presented(g1), \
            f"after the flag parked the third group, the head group does not present itself: {cards()}"
        label_of = {cid: lab for lab, cid in by_label.items()}
        assert sorted(spa_pool_labels(pg, "Flagged")) == sorted(label_of[c] for c in m3), \
            "the flagged group's members do not rest in the Flagged band"
        pg.screenshot(path=str(shots / "59-smoke-review-group-advance.png"), full_page=True)
        # Leave the arrangement as the steps after this one
        # find it on the main run: one at a time.
        spa_open_panel(pg, "Settings")
        spa_tap(pg.locator(".smoke-toparea button.chip", has_text="One at a time"))
        pg.locator(".smoke-review-item").wait_for()
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke review group advance: after a group flag, review or skip, the next group presents itself open and in view', advance_landing)
    r.step('smoke review group advance: skip presents the next group, review presents the next, a flag parks its group out of the queue and the stand wraps to the head', advance_passes)
    def advance_cleanup():
        unstaged(_advance_holder)
    r.step('smoke review group advance: the ledger swap is restored', advance_cleanup)

    def _known_setup(holder):
        # Known issues (issue #622), in real mode against this step's
        # own seeded ledger: three cases need eyes. In the review
        # node, an issue attaches to the standing case by number and
        # the case parks — it leaves the queue, the node advances,
        # the Known issues pool names and holds it, honestly counted.
        # Un-parking from the pool returns it to the queue. Then,
        # grouped by method, the same issue attaches to a whole group
        # at once and the group parks: every member carries its own
        # known-issue record in the store.
        # On the SPA (issue #915): the attach form stands in the
        # standing item's actions area, behind "Attach a known issue";
        # the park act is "Park it out of the bands" and its undo
        # "Bring it back into the bands"; the verdict line carries no
        # known-issue clause (the corrected spec's forms, C2) — the
        # pool is the count's home; and there is no group park — a
        # group parks member by member, from each member's own
        # record, which is the same store state the legacy group park
        # stamped. The two edit cases queue on their VL reviews'
        # flags here, not a person's: on the SPA a wordless person
        # flag on a passed case never queues (issue #918).
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-known-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (40, 120, 200)).save(src)

        def seed(case_id, verdict, review=None):
            case = cases[case_id]
            fields = smoke_artifacts.keep(case_id, [src], verdict, None,
                                          at="2026-12-07T05:00:00-06:00",
                                          ledger_file=ledger_file)
            fields["request"] = {"prompt": "a brass compass", "negative": None,
                                 "seed": 4242, "size": [512, 512],
                                 "workflow": case.workflows[0], "models": [],
                                 "settings": {}}
            entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "e2e",
                     "profile": "rtx3080-16gb", "verdict": verdict, "seconds": 9.0,
                     "vram_mib": 8000, "fingerprint": case.fingerprint,
                     "measurements": {"saturation": 0.8}, "problems": [],
                     "notProven": [], **fields}
            if review is not None:
                entry["review"] = review
            smoke_ledger.record(case_id, entry, ledger_file)
            return entry

        def vl_review(case_id):
            return {
                "at": "2026-12-07T05:05:00-06:00",
                "fingerprint": cases[case_id].fingerprint,
                "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                "outcome": "fail",
                "answers": {"performed": True, "looks_correct": False, "clear": True},
                "explanation": "The compass is square, not round."}

        entry_a = seed("workflow:klein-base-4b", "pass", review=vl_review("workflow:klein-base-4b"))
        entry_b = seed("workflow:qwen-int8-edit", "pass", review=vl_review("workflow:qwen-int8-edit"))
        entry_c = seed("workflow:klein-base-4b-edit", "pass", review=vl_review("workflow:klein-base-4b-edit"))
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        for cid, entry in (("workflow:klein-base-4b", entry_a),
                           ("workflow:qwen-int8-edit", entry_b),
                           ("workflow:klein-base-4b-edit", entry_c)):
            smoke_notes.add(notes_doc, cid,
                            "VL review flagged this result — the reviewing model answered No.",
                            flagged=True, by="VL review", entry=entry)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        def rows_by_case():
            return {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}

        labels = {cid: row["label"] for cid, row in rows_by_case().items()}
        by_label = {row["label"]: cid for cid, row in rows_by_case().items()}
        return {"labels": labels, "by_label": by_label, "rows_by_case": rows_by_case, "cases": cases, "seed": seed, "vl_review": vl_review, "entry_a": entry_a, "entry_b": entry_b, "entry_c": entry_c, "notes_doc": notes_doc, "ledger_file": ledger_file}

    _known_holder = {}
    _known = staged(_known_holder, _known_setup)

    def known_attach():
        ctx = _known()
        labels = ctx["labels"]
        by_label = ctx["by_label"]; rows_by_case = ctx["rows_by_case"]
        cases = ctx["cases"]; seed = ctx["seed"]; vl_review = ctx["vl_review"]
        entry_a = ctx["entry_a"]; entry_b = ctx["entry_b"]; entry_c = ctx["entry_c"]
        notes_doc = ctx["notes_doc"]; ledger_file = ctx["ledger_file"]
        spa_goto(pg, base)
        assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()
        item = pg.locator(".smoke-review-item")
        item.wait_for()
        first_label = spa_current_label(pg)
        first = by_label[first_label]
        assert "Case 1 of 3" in pg.locator(".smoke-review-progress").inner_text()

        # Attach an issue to the standing case, by number, from
        # its actions area: the record gains the issue, and the
        # park stands offered.
        spa_tap(item.locator("details.smoke-actions-area > summary"))
        known = item.locator(".smoke-known")
        spa_tap(known.get_by_role("button", name="Attach a known issue"))
        known.locator("input[placeholder^='Issue number']").fill("607")
        known.locator("input[placeholder^='Title']").fill(
            "Proportion measurer degenerates on real renders")
        spa_tap(known.get_by_role("button", name="Attach", exact=True))
        for _ in range(24):
            row = rows_by_case()[first]
            if row["known"] and [i["number"] for i in row["known"]["issues"]] == [607]:
                break
            pg.wait_for_timeout(250)
        row = rows_by_case()[first]
        assert row["known"] and [i["number"] for i in row["known"]["issues"]] == [607], row
        assert row["known"]["issues"][0]["title"].startswith("Proportion measurer"), row
        assert row["known"]["issues"][0]["by"] == "E2E", row
        ctx["first_label"] = first_label
        ctx["first"] = first

    def known_park():
        ctx = _known()
        first_label = ctx["first_label"]
        first = ctx["first"]
        labels = ctx["labels"]
        by_label = ctx["by_label"]; rows_by_case = ctx["rows_by_case"]
        cases = ctx["cases"]; seed = ctx["seed"]; vl_review = ctx["vl_review"]
        entry_a = ctx["entry_a"]; entry_b = ctx["entry_b"]; entry_c = ctx["entry_c"]
        notes_doc = ctx["notes_doc"]; ledger_file = ctx["ledger_file"]
        item = pg.locator(".smoke-review-item")
        # Park it: the node advances to the next case, and the
        # parked one is out of the queue — two to go.
        for _ in range(24):
            if item.locator(".smoke-known button", has_text="Park it out of the bands").count():
                break
            pg.wait_for_timeout(250)
        spa_tap(item.locator(".smoke-known button", has_text="Park it out of the bands"))
        for _ in range(24):
            if spa_current_label(pg) != first_label and \
                    "Case 1 of 2" in pg.locator(".smoke-review-progress").inner_text():
                break
            pg.wait_for_timeout(250)
        assert spa_current_label(pg) != first_label, "parking did not advance the node"
        assert "Case 1 of 2" in pg.locator(".smoke-review-progress").inner_text()
        row = rows_by_case()[first]
        assert row["known"]["parked"] is not None, row

        # The node's head counts the two left, the verdict's eyes
        # clause agrees, and the Known issues pool holds the
        # parked one.
        assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert "2 need your eyes" in verdict, verdict
        assert spa_pool_labels(pg, "Known issues") == [first_label], \
            spa_pool_labels(pg, "Known issues")


    def known_unpark():
        ctx = _known()
        first_label = ctx["first_label"]
        first = ctx["first"]
        labels = ctx["labels"]
        by_label = ctx["by_label"]; rows_by_case = ctx["rows_by_case"]
        cases = ctx["cases"]; seed = ctx["seed"]; vl_review = ctx["vl_review"]
        entry_a = ctx["entry_a"]; entry_b = ctx["entry_b"]; entry_c = ctx["entry_c"]
        notes_doc = ctx["notes_doc"]; ledger_file = ctx["ledger_file"]
        # Un-park it from its record in the pool: it returns to
        # the queue, and the pool leaves the page.
        band = spa_pool(pg, "Known issues")
        if band.evaluate("d => d.open") is False:
            spa_tap(band.locator(":scope > summary"))
        prow = band.locator(".smoke-row", has=pg.locator(f'b:text-is("{first_label}")'))
        spa_open_item(prow)
        spa_tap(prow.locator(".smoke-known button", has_text="Bring it back into the bands").first)
        for _ in range(24):
            if rows_by_case()[first]["known"]["parked"] is None:
                break
            pg.wait_for_timeout(250)
        assert rows_by_case()[first]["known"]["parked"] is None
        for _ in range(24):
            if "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text() \
                    and spa_pool(pg, "Known issues") is None:
                break
            pg.wait_for_timeout(250)
        assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()
        assert spa_pool(pg, "Known issues") is None, \
            "the Known issues pool stands with nothing parked"


    def known_group():
        ctx = _known()
        first_label = ctx["first_label"]
        labels = ctx["labels"]
        by_label = ctx["by_label"]; rows_by_case = ctx["rows_by_case"]
        cases = ctx["cases"]; seed = ctx["seed"]; vl_review = ctx["vl_review"]
        entry_a = ctx["entry_a"]; entry_b = ctx["entry_b"]; entry_c = ctx["entry_c"]
        notes_doc = ctx["notes_doc"]; ledger_file = ctx["ledger_file"]
        # Grouped by method: attach one issue to the whole edit
        # group, then park the group — member by member, from
        # each member's own record — and the group leaves the
        # queue whole.
        pg.locator(".smoke-review-item").wait_for()
        spa_open_panel(pg, "Settings")
        spa_tap(pg.locator(".smoke-toparea button.chip", has_text="In groups"))
        pg.locator("details.smoke-review-group").first.wait_for()
        for _ in range(24):
            if pg.locator("details.smoke-review-group").count() == 2:
                break
            pg.wait_for_timeout(250)
        assert pg.locator("details.smoke-review-group").count() == 2
        edit = pg.locator("details.smoke-review-group", has_text="Changing pictures").first
        if edit.evaluate("d => d.open") is False:
            spa_tap(edit.locator(":scope > summary"))
        spa_tap(edit.locator("details.smoke-actions-area > summary"))
        edit.locator(".smoke-review-group-known input[placeholder^='Issue number']").fill("608")
        spa_tap(edit.locator(".smoke-review-group-known").get_by_role("button", name="Attach to all"))
        members = ("workflow:qwen-int8-edit", "workflow:klein-base-4b-edit")
        # A member may already carry the issue attached one at a
        # time above (whichever case stood first in the queue):
        # the group attach joins its record, so 608 stands among
        # each member's issues, not necessarily alone.
        for _ in range(24):
            rows = rows_by_case()
            if all(rows[c]["known"] and
                   608 in [i["number"] for i in rows[c]["known"]["issues"]]
                   for c in members):
                break
            pg.wait_for_timeout(250)
        rows = rows_by_case()
        for cid in members:
            assert rows[cid]["known"] and \
                608 in [i["number"] for i in rows[cid]["known"]["issues"]], rows[cid]
        for cid in members:
            member = pg.locator(".smoke-group-member",
                                has=pg.locator(f'b:text-is("{labels[cid]}")'))
            fold = member.locator("details", has_text="Full record and notes").first
            if fold.evaluate("d => d.open") is False:
                spa_tap(fold.locator(":scope > summary"))
            spa_tap(member.locator(".smoke-known button",
                                   has_text="Park it out of the bands"))
            for _ in range(24):
                if rows_by_case()[cid]["known"]["parked"] is not None:
                    break
                pg.wait_for_timeout(250)
            assert rows_by_case()[cid]["known"]["parked"] is not None, rows_by_case()[cid]
        for _ in range(24):
            if pg.locator("details.smoke-review-group").count() == 1:
                break
            pg.wait_for_timeout(250)
        assert pg.locator("details.smoke-review-group").count() == 1, \
            "the parked group is still in the queue"
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert "1 need your eyes" in verdict, verdict
        assert set(spa_pool_labels(pg, "Known issues")) == {labels[c] for c in members}, \
            spa_pool_labels(pg, "Known issues")
        pg.screenshot(path=str(shots / "59-smoke-known-issue.png"), full_page=True)
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke review known issue: attach + park leaves the queue but stays counted, un-park returns it, group park stamps members', known_attach)
    r.step('smoke review known issue: parked, the case leaves the queue and the pool holds it, counted', known_park)
    r.step('smoke review known issue: un-park returns the case to the queue', known_unpark)
    r.step('smoke review known issue: grouped, one issue attaches to the whole group and every member carries the record', known_group)
    def known_cleanup():
        unstaged(_known_holder)
    r.step('smoke review known issue: the ledger swap is restored', known_cleanup)

    def _disp_setup(holder):
        # Dispositioned cases stand down (issue #695), in real mode
        # against this step's own seeded ledger: three cases need
        # eyes — one on the VL review's flag alone, one on a review
        # flag of its own, one on two review objections. Resolving
        # the first case's VL flag with a filed-issue disposition
        # takes it out of the queue into the Dispositioned pool: the
        # pool names it, its record carries the disposition, and it
        # stays in the results area under its category. Resolving one
        # of the third case's objections changes nothing — the other
        # is still outstanding, so the case stays in the queue. Then
        # the first case's fresh run lands, flagged again by a new
        # review, and the case is back in the queue on its own merits.
        # Two seed substitutions ride on the SPA (issue #915): the
        # legacy seeds queued the second and third cases on a
        # PERSON's outstanding flag, but on the SPA a wordless person
        # flag on a passed case misreads as a fail verdict and never
        # queues at all (issue #918) — so the second case queues on
        # its own VL review's flag, and the third case's "still
        # outstanding" objection is a second review flag beside the
        # resolved one. The person-flag form of both assertions
        # returns when #918 lands. And the SPA's verdict line carries
        # no dispositioned clause (the corrected spec's forms, C2):
        # the stand-down is counted in the Dispositioned pool, which
        # is where this step reads it; the case's face likewise
        # carries no "waits for its re-run" words — the disposition
        # stands in its record.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-dispositioned-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (40, 120, 200)).save(src)
        A = "workflow:klein-base-4b"
        B = "workflow:qwen-int8-edit"
        C = "workflow:klein-base-4b-edit"

        def seed(case_id, at, review_at=None):
            case = cases[case_id]
            fields = smoke_artifacts.keep(case_id, [src], "pass", None,
                                          at=at, ledger_file=ledger_file)
            fields["request"] = {"prompt": "a brass compass", "negative": None,
                                 "seed": 4242, "size": [512, 512],
                                 "workflow": case.workflows[0], "models": [],
                                 "settings": {}}
            entry = {"at": at, "by": None, "machine": "e2e",
                     "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 9.0,
                     "vram_mib": 8000, "fingerprint": case.fingerprint,
                     "measurements": {"saturation": 0.8}, "problems": [],
                     "notProven": [], **fields}
            if review_at is not None:
                entry["review"] = {
                    "at": review_at, "fingerprint": case.fingerprint,
                    "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                    "outcome": "fail",
                    "answers": {"performed": True, "looks_correct": False, "clear": True},
                    "explanation": "The compass is square, not round."}
            smoke_ledger.record(case_id, entry, ledger_file)
            return entry

        entry_a = seed(A, "2026-12-07T05:00:00-06:00", "2026-12-07T05:05:00-06:00")
        entry_b = seed(B, "2026-12-07T05:00:00-06:00", "2026-12-07T05:05:00-06:00")
        entry_c = seed(C, "2026-12-07T05:00:00-06:00", "2026-12-07T05:05:00-06:00")
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, A,
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_a)
        smoke_notes.add(notes_doc, B,
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_b)
        smoke_notes.add(notes_doc, C,
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_c)
        smoke_notes.add(notes_doc, C,
                        "VL review flagged this result again on a recheck — the same No.",
                        flagged=True, by="VL review", entry=entry_c)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        def vl_note_id(case_id):
            doc = json.loads((td / "smoke-notes.json").read_text(encoding="utf-8"))
            return next(n["id"] for n in doc["cases"][case_id] if n.get("by") == "VL review")

        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        labels = {row["case"]: row["label"]
                  for row in r.api("/smoke")[1]["workflows"]}
        return {"labels": labels, "A": A, "B": B, "C": C, "cases": cases, "seed": seed, "vl_note_id": vl_note_id, "notes_doc": notes_doc, "ledger_file": ledger_file, "entry_a": entry_a, "entry_b": entry_b, "entry_c": entry_c, "smoke_notes": smoke_notes, "td": td}

    _disp_holder = {}
    _disp = staged(_disp_holder, _disp_setup)

    def disp_resolve():
        ctx = _disp()
        labels = ctx["labels"]
        A = ctx["A"]; B = ctx["B"]; C = ctx["C"]; cases = ctx["cases"]
        seed = ctx["seed"]; vl_note_id = ctx["vl_note_id"]
        notes_doc = ctx["notes_doc"]; ledger_file = ctx["ledger_file"]
        entry_a = ctx["entry_a"]; entry_b = ctx["entry_b"]; entry_c = ctx["entry_c"]
        spa_goto(pg, base)
        assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()

        # Resolve A's VL flag with a filed-issue disposition, the
        # burn-down's own act, through the same endpoint the
        # page's Mark done posts to.
        status, _ = r.api(f"/smoke/notes/{vl_note_id(A)}/resolve",
                          {"case": A, "resolution":
                           "Filed as issue #682 — the fault is understood, its fix "
                           "is in flight, and this case re-runs when it lands."})
        assert status == 200, status
        pg.reload()
        pg.wait_for_selector(".smoke-status-btn")


    def disp_stands_down():
        ctx = _disp()
        labels = ctx["labels"]
        A = ctx["A"]; B = ctx["B"]; C = ctx["C"]; cases = ctx["cases"]
        seed = ctx["seed"]; vl_note_id = ctx["vl_note_id"]
        notes_doc = ctx["notes_doc"]; ledger_file = ctx["ledger_file"]
        entry_a = ctx["entry_a"]; entry_b = ctx["entry_b"]; entry_c = ctx["entry_c"]
        # A is out of the queue; the Dispositioned pool holds A
        # alone, and the eyes count drops to the two left.
        assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert "2 need your eyes" in verdict, verdict
        assert spa_pool_labels(pg, "Dispositioned") == [labels[A]], \
            spa_pool_labels(pg, "Dispositioned")

        # A's record in the pool quotes the disposition account,
        # and its face still wears its one badge.
        band = spa_pool(pg, "Dispositioned")
        if band.evaluate("d => d.open") is False:
            spa_tap(band.locator(":scope > summary"))
        a_row = band.locator(".smoke-row", has=pg.locator(f'b:text-is("{labels[A]}")'))
        assert a_row.locator(".row.between .badge").count() == 1
        spa_open_item(a_row)
        record_text = a_row.inner_text()
        assert "Dispositioned:" in record_text and "issue #682" in record_text, record_text

        # A stays in the results area under its category: tap
        # Needs a look in the top area's chips, and A's item
        # stands there; Show everything clears the selection.
        spa_open_panel(pg, "Filters")
        spa_tap(pg.locator(".smoke-filters .chip", has_text="Needs a look"))
        for _ in range(24):
            if spa_item(pg, labels[A]).count() == 1:
                break
            pg.wait_for_timeout(250)
        assert spa_item(pg, labels[A]).count() == 1
        spa_tap(pg.locator(".smoke-browse-head button", has_text="Show everything"))
        assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()


    def disp_partial():
        ctx = _disp()
        labels = ctx["labels"]
        A = ctx["A"]; B = ctx["B"]; C = ctx["C"]; cases = ctx["cases"]
        seed = ctx["seed"]; vl_note_id = ctx["vl_note_id"]
        notes_doc = ctx["notes_doc"]; ledger_file = ctx["ledger_file"]
        entry_a = ctx["entry_a"]; entry_b = ctx["entry_b"]; entry_c = ctx["entry_c"]
        # Resolving one of C's objections changes nothing: the
        # second is still outstanding, so C stays in the queue
        # and out of the Dispositioned pool.
        status, _ = r.api(f"/smoke/notes/{vl_note_id(C)}/resolve",
                          {"case": C, "resolution":
                           "Filed as issue #682 — same fault as the case above."})
        assert status == 200, status
        pg.reload()
        pg.wait_for_selector(".smoke-status-btn")
        assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()
        assert spa_pool_labels(pg, "Dispositioned") == [labels[A]], \
            spa_pool_labels(pg, "Dispositioned")
        browser = pg.locator("details.smoke-review-browser")
        if browser.evaluate("d => d.open") is False:
            spa_tap(browser.locator(":scope > summary"))
        spa_tap(pg.locator(".smoke-review-browser-group", has_text="Needs a look"))
        for _ in range(8):
            if pg.locator(".smoke-review-jump").count() == 2:
                break
            pg.wait_for_timeout(250)
        assert pg.locator(".smoke-review-jump").count() == 2, \
            pg.locator(".smoke-review-jump").all_inner_texts()


    def disp_fresh_run():
        ctx = _disp()
        labels = ctx["labels"]
        A = ctx["A"]; B = ctx["B"]; C = ctx["C"]; cases = ctx["cases"]
        seed = ctx["seed"]; vl_note_id = ctx["vl_note_id"]
        notes_doc = ctx["notes_doc"]; ledger_file = ctx["ledger_file"]
        entry_a = ctx["entry_a"]; entry_b = ctx["entry_b"]; entry_c = ctx["entry_c"]
        smoke_notes = ctx["smoke_notes"]
        td = ctx["td"]
        # A's fresh run lands, flagged again by a new review: the
        # disposition was the old run's, and A is back in the
        # queue on the new run's merits — the pool empties.
        entry_a2 = seed(A, "2026-12-07T06:00:00-06:00", "2026-12-07T06:05:00-06:00")
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, A,
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_a2)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")
        pg.reload()
        pg.wait_for_selector(".smoke-status-btn")
        assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()
        assert spa_pool(pg, "Dispositioned") is None, \
            "the Dispositioned pool stands with nothing dispositioned"
        pg.screenshot(path=str(shots / "63-smoke-dispositioned.png"), full_page=True)
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke review dispositioned: a resolved VL flag stands the case down to the Dispositioned pool, an outstanding person flag keeps its case queued, a fresh flagged run returns', disp_resolve)
    r.step('smoke review dispositioned: the case stands in the Dispositioned pool, its record quoting the disposition, and in the results under its category', disp_stands_down)
    r.step('smoke review dispositioned: resolving one of two objections changes nothing — the case still stands down', disp_partial)
    r.step('smoke review dispositioned: a fresh run flagged again queues the case afresh', disp_fresh_run)
    def disp_cleanup():
        unstaged(_disp_holder)
    r.step('smoke review dispositioned: the ledger swap is restored', disp_cleanup)

    def _stale_setup(holder):
        # A stale case waits for its run, not a review (issue #646),
        # in real mode against this step's own seeded ledger: two
        # cases whose last runs were recorded under a shape of the
        # case that no longer stands — one passed, one the checks
        # failed, the failed one carrying a person's outstanding
        # flag. Neither stands in the review queue or the eyes count;
        # both stand in the Out of date pool, counted there and in
        # the still-to-run figure. Then the passed one's fresh run
        # lands and still needs eyes (the VL review fails it): it
        # enters the queue, alone — the still-stale failure stays
        # out.
        # On the SPA (issue #915) the pools are the bands below the
        # results area, named by their summary words, and the header
        # counts stand in the header's Filters panel (issue
        # #1066), opened before they are read. The
        # flag rides on the failed case only: on the SPA a person's
        # note on a case whose current run passed reads as her fail
        # verdict on that run, whatever run the note was written on
        # (issue #918) — a flagged passed case would stand in the
        # Reviewed pool after its fresh run instead of queueing, and
        # the fresh run's queueing is this step's second half. The
        # backend's rule (the note's run snapshot must match) keeps
        # the flag outstanding-but-not-a-verdict; the SPA's port
        # drops that condition, which is #918's filing.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-stale-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (200, 40, 40)).save(src)

        def seed(case_id, verdict, fingerprint, review=None):
            case = cases[case_id]
            fields = smoke_artifacts.keep(case_id, [src], verdict, None,
                                          at="2026-12-07T05:00:00-06:00",
                                          ledger_file=ledger_file)
            fields["request"] = {"prompt": "a brass compass", "negative": None,
                                 "seed": 4242, "size": [512, 512],
                                 "workflow": case.workflows[0], "models": [],
                                 "settings": {}}
            entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "e2e",
                     "profile": "rtx3080-16gb", "verdict": verdict, "seconds": 9.0,
                     "vram_mib": 8000, "fingerprint": fingerprint,
                     "measurements": {"saturation": 0.8}, "problems": [],
                     "notProven": [], **fields}
            if review is not None:
                entry["review"] = review
            smoke_ledger.record(case_id, entry, ledger_file)
            return entry

        old = "an-older-shape-of-the-case"
        seed("workflow:qwen-int8-edit", "pass", old)
        entry_e = seed("workflow:guide-redraw", "fail", old)
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, "workflow:guide-redraw", "This one came out blank.",
                        flagged=True, by="Vira", entry=entry_e)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
        d, e = rows["workflow:qwen-int8-edit"], rows["workflow:guide-redraw"]
        assert d["state"] == "stale", d
        assert e["state"] == "stale" and e["flagged"] == 1, e
        assert e["proof_failed"] is False, \
            "a stale failure read as proven on current evidence"

        return {"d": d, "e": e, "cases": cases, "seed": seed}

    _stale_holder = {}
    _stale = staged(_stale_holder, _stale_setup)

    def stale_waits():
        ctx = _stale()
        d = ctx["d"]
        e = ctx["e"]
        spa_goto(pg, base)
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert "need your eyes" not in verdict, verdict
        assert pg.locator(".smoke-review-node").count() == 0, \
            "the review node stands for cases that are only stale"
        assert set(spa_pool_labels(pg, "Out of date")) == {d["label"], e["label"]}, \
            spa_pool_labels(pg, "Out of date")
        assert spa_pool(pg, "Reviewed") is None and spa_pool(pg, "Known issues") is None, \
            "a stale case stands in a queue pool"

        # The header counts them as what they are: Out of date —
        # not Needs a look. (The chips stand in the header's
        # Filters panel — issue #1066 — open it before reading
        # them.)
        spa_open_panel(pg, "Filters")
        chips = pg.inner_text(".smoke-filters")
        assert "Out of date · 2" in chips, chips
        # Not Needs a look: the category holds no case, so it
        # takes no chip at all (issue #1048) — the zero the old
        # chip printed is now read as the chip's absence.
        assert pg.locator(".smoke-filters button", has_text="Needs a look").count() == 0, chips


    def stale_fresh_run():
        ctx = _stale()
        d = ctx["d"]
        cases = ctx["cases"]
        seed = ctx["seed"]
        # The fresh run lands for the edit case and still needs
        # eyes: the VL review fails it. It enters the queue —
        # alone; the still-stale failure stays out.
        case_d = cases["workflow:qwen-int8-edit"]
        seed("workflow:qwen-int8-edit", "pass", case_d.fingerprint, review={
            "at": "2026-12-07T06:05:00-06:00",
            "fingerprint": case_d.fingerprint,
            "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
            "outcome": "fail",
            "answers": {"performed": True, "looks_correct": False, "clear": True},
            "explanation": "The compass is square, not round."})
        spa_goto(pg, base)
        pg.wait_for_selector(".smoke-review-item")
        assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert "1 need your eyes" in verdict, verdict
        assert spa_current_label(pg) == d["label"]
        assert "Case 1 of 1" in pg.locator(".smoke-review-progress").inner_text()
        pg.screenshot(path=str(shots / "60-smoke-stale-queue.png"), full_page=True)
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke review queue: a stale case waits for its run, not a review; the fresh run that still flags queues it', stale_waits)
    r.step('smoke review queue: the fresh run that still flags queues the case, alone', stale_fresh_run)
    def stale_cleanup():
        unstaged(_stale_holder)
    r.step('smoke review stale: the ledger swap is restored', stale_cleanup)

    def _browse_setup(holder):
        # The non-review flow (issues #655, #661, and the audit's
        # J3): the passed cases are viewable — the verdict line's
        # passing clause is itself the door, and the single-category
        # browse stands with its method folds open — a case's face
        # carries its current state as its one badge, and the
        # browse view's find narrows the catalogue to a case whose
        # method the reader does not know. Seeded like the status
        # step: two passes in two methods, one plain failure, and
        # one pass the VL review failed (its face used to stack
        # three badges; it now carries one, with the review as its
        # qualifier).
        # On the SPA (issue #915) the browse is the results area,
        # standing on the surface under the verdict's selection; the
        # VL-failed pass is read on the review node's standing item,
        # reached through the queue browser as before; and the find's
        # count reads as matches ("1 match") with the head line
        # carrying the shown-of-total figure.
        import datetime

        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import notes as smoke_notes

        all_cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-browse-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")

        def entry(case, verdict="pass", review=None):
            e = {"at": now, "by": None, "machine": "e2e", "profile": "16gb",
                 "verdict": verdict, "seconds": 9.0, "vram_mib": 8000,
                 "fingerprint": case.fingerprint,
                 "measurements": {"saturation": 0.8}, "problems": [], "notProven": [],
                 "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                             "size": [512, 512],
                             "workflow": case.workflows[0] if case.workflows else None,
                             "models": [], "settings": {}},
                 "artifacts": []}
            if review is not None:
                e["review"] = review
            return e

        a = all_cases["workflow:klein-base-4b"]       # a still pass
        b = all_cases["workflow:qwen-int8-edit"]      # an edit pass
        c = all_cases["workflow:guide-redraw"]        # a plain failure
        d = next(case for cid, case in sorted(all_cases.items())
                 if cid.startswith("workflow:") and cid not in
                 ("workflow:klein-base-4b", "workflow:qwen-int8-edit",
                  "workflow:guide-redraw") and case.workflows)
        entry_d = entry(d, review={
            "at": now, "fingerprint": d.fingerprint,
            "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf", "outcome": "fail",
            "answers": {"performed": True, "looks_correct": False, "clear": True},
            "explanation": "The result is not what was asked for."})
        ledger_file.write_text(json.dumps({"schema": "dd.smoke/1", "cases": {
            a.id: entry(a), b.id: entry(b), c.id: entry(c, "fail"), d.id: entry_d}}),
            encoding="utf-8")
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, d.id,
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_d)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        data = r.api("/smoke")[1]
        rows = {row["case"]: row for row in data["workflows"]}
        all_rows = (data["workflows"] + data["actions"]
                    + (data.get("territory") or []) + (data.get("ops") or []))

        def bucket(rw):
            # The one bucketing, mirrored from the smoke categories module:
            # a failure first, then staleness, then a flag or a
            # VL review asking for eyes, then the rest.
            e = rw.get("entry") or {}
            review = e.get("review") or {}
            if rw["state"] == "fail":
                return "failed"
            if rw["state"] == "stale":
                return "stale"
            if (rw.get("flagged") or 0) > 0 or rw["state"] == "unjudged" or (
                    rw.get("entry_current") and review.get("outcome") in ("fail", "unparseable")):
                return "look"
            if rw["state"] in ("pass", "workflow-only"):
                return "passed"
            if rw["state"] == "skipped":
                return "skipped"
            if rw["state"] in ("missing", "not-wired"):
                return "cantrun"
            return "notrun"

        passed_rows = [rw for rw in all_rows if bucket(rw) == "passed"]
        assert {a.id, b.id} <= {rw["case"] for rw in passed_rows}, \
            [rw["case"] for rw in passed_rows]
        return {"a": a, "b": b, "c": c, "d": d, "rows": rows, "all_rows": all_rows, "passed_rows": passed_rows, "bucket": bucket}

    _browse_holder = {}
    _browse = staged(_browse_holder, _browse_setup)

    def browse_standing():
        ctx = _browse()
        a = ctx["a"]
        b = ctx["b"]
        c = ctx["c"]
        d = ctx["d"]
        rows = ctx["rows"]
        all_rows = ctx["all_rows"]
        passed_rows = ctx["passed_rows"]
        bucket = ctx["bucket"]
        spa_goto(pg, base)
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        # The failure is machine-proven (it stands in Reviewed);
        # only the VL-failed pass needs eyes.
        assert "1 need your eyes" in verdict, verdict
        assert pg.locator(".smoke-verdict-link").inner_text() == \
            f"{len(passed_rows)} of {len(all_rows)} passing", verdict

        # The VL-failed pass stands in the review node: stand on
        # it through the queue browser and read its face — one
        # badge (its current state, Needs a look) and the review
        # as its qualifier, not a stack of three badges.
        browser = pg.locator("details.smoke-review-browser")
        spa_tap(browser.locator(":scope > summary"))
        spa_tap(pg.locator(".smoke-review-browser-group", has_text="Needs a look"))
        spa_tap(pg.locator(".smoke-review-jump", has_text=rows[d.id]["label"]))
        for _ in range(24):
            if pg.locator(".smoke-review-progress").count() and \
                    spa_current_label(pg) == rows[d.id]["label"]:
                break
            pg.wait_for_timeout(250)
        assert spa_current_label(pg) == rows[d.id]["label"]
        item = pg.locator(".smoke-review-item")
        head = item.locator(".row.between").first
        head_badges = head.locator(".badge")
        assert head_badges.count() == 1, head_badges.all_inner_texts()
        assert "needs a look" in head_badges.first.inner_text().lower()
        assert item.locator(".smoke-face-qual").first.inner_text() == "VL review failed", \
            item.inner_text()


    def browse_door():
        ctx = _browse()
        a = ctx["a"]
        b = ctx["b"]
        c = ctx["c"]
        d = ctx["d"]
        rows = ctx["rows"]
        all_rows = ctx["all_rows"]
        passed_rows = ctx["passed_rows"]
        bucket = ctx["bucket"]
        # The verdict's passing clause is the door (issue #655):
        # tapping it stands the results area on the passed cases,
        # their method folds open, both faces on show.
        spa_tap(pg.locator(".smoke-verdict-link"))
        pg.wait_for_selector(".smoke-browse-head")
        head_text = pg.locator(".smoke-browse-head").inner_text()
        assert "Passed" in head_text, head_text
        folds = pg.locator("details.smoke-cat")
        assert folds.count() >= 1, "the passed browse stands no method folds"
        for _ in range(24):
            if all(folds.nth(i).evaluate("d => d.open") for i in range(folds.count())):
                break
            pg.wait_for_timeout(250)
        for i in range(folds.count()):
            assert folds.nth(i).evaluate("d => d.open"), \
                "a single-category browse fold stands shut"
        a_item = spa_item(pg, rows[a.id]["label"])
        assert a_item.count() == 1
        a_badges = a_item.locator(".row.between .badge")
        assert a_badges.count() == 1
        assert "passed" in a_badges.first.inner_text().lower()
        pg.screenshot(path=str(shots / "62-smoke-browse-passed.png"), full_page=True)


    def browse_find():
        ctx = _browse()
        a = ctx["a"]
        b = ctx["b"]
        c = ctx["c"]
        d = ctx["d"]
        rows = ctx["rows"]
        all_rows = ctx["all_rows"]
        passed_rows = ctx["passed_rows"]
        bucket = ctx["bucket"]
        # The find (the audit's J3): typing the other pass's
        # model narrows the catalogue to it alone, the count on
        # the control says so, and clearing the words restores
        # the set.
        n = len(passed_rows)
        total = len(all_rows)
        find = pg.locator(".smoke-find input")
        find.fill("qwen")
        for _ in range(24):
            if pg.locator(".smoke-find-count").count() and \
                    pg.locator(".smoke-find-count").inner_text() == "1 match":
                break
            pg.wait_for_timeout(250)
        assert pg.locator(".smoke-find-count").inner_text() == "1 match", \
            pg.locator(".smoke-find-count").inner_text()
        assert f"1 of {total} cases shown." in pg.locator(".smoke-browse-head").inner_text()
        assert spa_item(pg, rows[b.id]["label"]).count() == 1
        assert spa_item(pg, rows[a.id]["label"]).count() == 0
        find.fill("")
        for _ in range(24):
            if pg.locator(".smoke-find-count").count() == 0 and \
                    f"{n} of {total} cases shown." in pg.locator(".smoke-browse-head").inner_text():
                break
            pg.wait_for_timeout(250)
        assert pg.locator(".smoke-find-count").count() == 0
        assert spa_item(pg, rows[a.id]["label"]).count() == 1
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke browse: passed viewable from the verdict, one badge per face, the find narrows the catalogue', browse_standing)
    r.step("smoke browse: the verdict's passing clause opens the passed cases", browse_door)
    r.step('smoke browse: the find narrows the list and counts its matches', browse_find)
    def browse_cleanup():
        unstaged(_browse_holder)
    r.step('smoke browse: the ledger swap is restored', browse_cleanup)

    def _status_setup(holder):
        # The one-glance status (issue #581), in real mode, derived
        # from the watch's own record beside this step's ledger: owed
        # work with no watch reads Blocked, with its remedy standing in
        # the line; a live watch on a case reads Running and names the
        # case; the same watch between cases reads Waiting; and a
        # ledger with nothing owed reads Complete. On the SPA (issue
        # #915) the status is the top area's watcher line itself — the
        # corrected spec's Status (C2) carries no second status element:
        # the blocked sentence, the heartbeat's words for a live watch,
        # each standing as the page's first line, with the verdict
        # line's own "All clear" for the complete read. The header's
        # server ticker is exercised here too: it is a popout expander,
        # and this machine has no generation server, so its words read
        # Not connected and its popout carries the detail behind them.
        import datetime

        from depthdriver.smoke import cases as smoke_cases

        all_cases = smoke_cases.derive_cases()
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-status-"))
        holder["td"] = td
        ledger_file = td / "smoke.json"
        lock_file = td / "smoke-watch.lock"
        now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")

        def entry(case, verdict="pass"):
            return {"at": now, "by": None, "machine": "e2e", "profile": "16gb",
                    "verdict": verdict, "seconds": 9.0, "vram_mib": 8000,
                    "fingerprint": case.fingerprint,
                    "measurements": {"saturation": 0.8}, "problems": [], "notProven": [],
                    "request": {"prompt": "a brass compass", "negative": None, "seed": 4242,
                                "size": [512, 512],
                                "workflow": case.workflows[0] if case.workflows else None,
                                "models": [], "settings": {}},
                    "artifacts": []}

        def write_ledger(entries):
            ledger_file.write_text(json.dumps({"schema": "dd.smoke/1", "cases": entries}),
                                   encoding="utf-8")

        def write_lock(activity):
            lock_file.write_text(json.dumps(
                {"pid": os.getpid(), "started": now, "activity": activity}), encoding="utf-8")

        one = next(c for c in all_cases if c.id == "workflow:klein-base-4b")
        write_ledger({one.id: entry(one)})
        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        return {"write_ledger": write_ledger, "write_lock": write_lock, "entry": entry, "one": one, "all_cases": all_cases, "now": now}

    _status_holder = {}
    _status = staged(_status_holder, _status_setup)

    def status_blocked():
        ctx = _status()
        one = ctx["one"]
        now = ctx["now"]
        write_lock = ctx["write_lock"]
        write_ledger = ctx["write_ledger"]
        entry = ctx["entry"]
        all_cases = ctx["all_cases"]
        spa_goto(pg, base)
        # Blocked: owed work and no watcher on this PC — the line
        # carries the remedy's words. The line stands nowhere on
        # the Smoke page any more (issue #1066): the banner is
        # gone, and the shell's page-top status indicator relays
        # the line in its popout — read it there, and read its
        # absence here.
        assert pg.locator(".smoke-watcher-line").count() == 0, \
            "the watcher line stands on the Smoke page again"
        line = spa_ticker_watch(pg)
        assert "no smoke watcher is running on this PC" in line, line
        assert "dd smoke --watch" in line, line
        # One name names one number (issue #662): the watcher line
        # spends the watcher's owed count in its own words — "owed
        # a run" — and never in the verdict line's "still to run",
        # which names the partition's smaller subset on the same
        # screen.
        assert "owed a run" in line, line
        assert "still to run" not in line, line
        # The line names the queue in the watcher's order, and the
        # last case that finished with its outcome (issue #861).
        # This ledger's one recorded run passed.
        assert "Next owed:" in line, line
        assert f"Last completed: {one.label}, passed" in line, line
        spa_open_status(pg)
        assert "still to run" in pg.locator(".smoke-verdict").inner_text()
        pg.screenshot(path=str(shots / "58-smoke-status-blocked.png"), full_page=True)


    def status_running_waiting():
        ctx = _status()
        write_lock = ctx["write_lock"]
        one = ctx["one"]
        now = ctx["now"]
        write_lock({"kind": "running", "case": one.id, "label": one.label, "since": now})
        pg.reload()
        pg.wait_for_selector(".smoke-status-btn")
        line = spa_ticker_watch(pg)
        assert one.label in line, line
        assert "now" in line, line
        assert "no smoke watcher is running" not in line, \
            "a running page carries the blocked sentence"

        write_lock({"kind": "waiting", "since": now})
        pg.reload()
        pg.wait_for_selector(".smoke-status-btn")
        waiting_line = spa_ticker_watch(pg)
        assert "waiting for a quiet moment" in waiting_line, waiting_line
        assert "owed a run" in waiting_line, waiting_line
        assert "still to run" not in waiting_line, waiting_line

        # A waiting record that carries its blocker (issue #1039) —
        # the line says why the wait is waiting, in the watch's own
        # words, between the posture and the last-run fact.
        write_lock({"kind": "waiting", "since": now,
                    "reason": "ComfyUI is busy (2 in the queue)"})
        pg.reload()
        pg.wait_for_selector(".smoke-status-btn")
        reasoned_line = spa_ticker_watch(pg)
        assert "waiting for a quiet moment" in reasoned_line, reasoned_line
        assert "ComfyUI is busy (2 in the queue)" in reasoned_line, reasoned_line
        assert "owed a run" in reasoned_line, reasoned_line
        assert "Next owed:" in reasoned_line, reasoned_line
        assert f"Last completed: {one.label}, passed" in reasoned_line, reasoned_line


    def status_complete_ticker():
        ctx = _status()
        write_ledger = ctx["write_ledger"]
        entry = ctx["entry"]
        all_cases = ctx["all_cases"]
        write_ledger({c.id: entry(c) for c in all_cases if not c.skip})
        pg.reload()
        pg.wait_for_selector(".smoke-status-btn")
        spa_open_status(pg)
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert verdict.startswith("All clear —"), verdict
        assert "cases passing." in verdict, verdict
        pg.screenshot(path=str(shots / "58b-smoke-status-complete.png"), full_page=True)

        # The ticker's popout: closed until tapped, carrying the
        # detail behind its words, closed by a tap outside it (its
        # own backdrop is the tap target while it stands open).
        ticker = pg.locator("button[aria-haspopup='true']:not([aria-label])")
        ticker.wait_for(state="visible")
        assert "Not connected" in ticker.inner_text(), ticker.inner_text()
        assert ticker.get_attribute("aria-expanded") == "false"
        panel = ticker.locator("xpath=ancestor::span[1]").locator("span.rounded-card")
        assert panel.count() == 0, "the ticker popout starts open"
        ticker.click()
        assert panel.count() == 1 and panel.is_visible(), \
            "tapping the ticker did not open its popout"
        assert "prompts in the server's queue" in panel.inner_text(), panel.inner_text()
        # The popout's Smoke watch section relays the watcher
        # line itself (issue #1066): nothing owed, in the line's
        # own words.
        watch_line = panel.locator(".smoke-watch-line")
        watch_line.wait_for()
        assert "0 owed a run" in watch_line.inner_text(), watch_line.inner_text()
        assert "Last completed:" in watch_line.inner_text(), watch_line.inner_text()
        assert "Next owed:" not in watch_line.inner_text(), watch_line.inner_text()
        assert ticker.get_attribute("aria-expanded") == "true"
        pg.screenshot(path=str(shots / "58c-ticker-popout.png"))
        ticker.locator("xpath=ancestor::span[1]").locator("> span[aria-hidden='true']").click()
        for _ in range(8):
            if panel.count() == 0:
                break
            pg.wait_for_timeout(250)
        assert panel.count() == 0, "a tap outside did not close the popout"
        assert ticker.get_attribute("aria-expanded") == "false"
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('smoke status: blocked, running, waiting, complete — and the ticker popout', status_blocked)
    r.step('smoke status: a live watch reads running on its case, then waiting between cases', status_running_waiting)
    r.step('smoke status: nothing owed reads complete, and the ticker popout carries its detail', status_complete_ticker)
    def status_cleanup():
        unstaged(_status_holder)
    r.step('smoke status: the ledger swap is restored', status_cleanup)

    def inputs_edit_group():
        # What a run was given, beside what it made: the seeded edit runs
        # were fed the test card, the refine run its picture and its
        # mesh, and the run recorded before inputs were kept words the
        # missing record instead of reconstructing it. The two seeded
        # edit cases are both instruction editors, so they share the one
        # instruction ask and sit in one comparison group, their shared
        # card shown once, at the group — not once per model. (The edit
        # kind groups by mechanism since the repaint rework: the SD
        # repaints and Krea's reference generation carry asks of their
        # own and group separately, as the unit tests pin.)
        # On the SPA (issue #915) a group's shared given stands in its
        # prompt fold under "What they were given", and a member's
        # results area never repeats it (its record fold may — the
        # record is the member's own). The refine group's mesh input
        # stands as its own "Look at the mesh" fold: the SPA names no
        # input by its role — the fixture captions were retired by
        # #852 point 2 — so the mesh is read by what it is, not by the
        # legacy caption "The mesh it worked on".
        data = r.api("/smoke")[1]
        rows = {row["id"]: row for row in data["workflows"]}
        edit = rows["qwen-int8-edit"]
        assert edit["entry"]["inputs"][0]["role"] == "The test card", edit["entry"].get("inputs")
        assert edit["entry"]["inputs"][0]["exists"], "the kept test card is not on disk"
        assert "inputs" not in rows["guide-redraw"]["entry"], "the old entry grew an inputs record"
        labels = {row["id"]: row["label"] for row in data["workflows"]}
        spa_goto(pg, base)
        pg.evaluate("document.querySelectorAll('details.smoke-cat, details.smoke-group')"
                    ".forEach(d => { d.open = true; })")
        group = pg.locator("details.smoke-group",
                           has=pg.locator(f'b:text-is("{labels["qwen-int8-edit"]}")'))
        assert group.count() == 1, "the two edit cases are not in one comparison group"
        assert group.locator(".compare-cell",
                             has=pg.locator(f'b:text-is("{labels["klein-base-4b-edit"]}")')).count() == 1, \
            "the second edit case is not in the same group"
        # The page updates itself on a beat, so the group can be
        # replaced — or caught with its fold not yet restored — between
        # opening it and reading it; locate it again and retry, the way
        # the refine group below rides out the same beat.
        ask_text = ""
        for attempt in range(3):
            group = pg.locator("details.smoke-group",
                               has=pg.locator(f'b:text-is("{labels["qwen-int8-edit"]}")'))
            area = group.locator(":scope > details.smoke-prompt-area")
            area.evaluate("d => { d.open = true; }")
            ask_text = area.inner_text()
            if "What they were given" in ask_text:
                break
            pg.wait_for_timeout(300)
        assert "What they were given" in ask_text, \
            "the group shows no shared input area"
        assert group.locator(":scope > details.smoke-prompt-area .smoke-input img").count() == 1, \
            "the group's shared test card is not shown exactly once"
        assert group.locator(".compare-cell .smoke-results-area .smoke-input").count() == 0, \
            "a grouped case's results repeat the shared input"
        # The card loads lazily, like every kept output on the page:
        # bring it on screen and let it arrive before judging it. The
        # page updates itself on a beat, so the group can be replaced
        # mid-gesture — locate the picture again and retry, the way the
        # smoke save step rides out the same beat.
        loaded = False
        for attempt in range(3):
            card = group.locator(":scope > details.smoke-prompt-area .smoke-input img")
            try:
                card.scroll_into_view_if_needed()
                for _ in range(40):
                    if card.evaluate("i => i.complete && i.naturalWidth > 0"):
                        loaded = True
                        break
                    pg.wait_for_timeout(200)
            except Exception:
                if attempt == 2:
                    raise
                pg.wait_for_timeout(300)
                group = pg.locator("details.smoke-group",
                                   has=pg.locator(f'b:text-is("{labels["qwen-int8-edit"]}")'))
            if loaded:
                break
        assert loaded, "the test card picture did not load"

    def inputs_refine_group():
        data = r.api("/smoke")[1]
        labels = {row["id"]: row["label"] for row in data["workflows"]}
        # The two refine cases share one ask too (the same silhouette
        # and mesh), so their inputs also show once, at their group.
        # The page updates itself on a beat, so the group can be
        # replaced — or caught with its fold not yet restored — between
        # opening it and reading it; locate it again and retry, like
        # the card load above.
        refine_text = ""
        rgroup = None
        for attempt in range(3):
            rgroup = pg.locator("details.smoke-group",
                                has=pg.locator(f'b:text-is("{labels["hi3d-int8"]}")'))
            assert rgroup.count() == 1, "the refine cases are not in one comparison group"
            area = rgroup.locator(":scope > details.smoke-prompt-area")
            area.evaluate("d => { d.open = true; }")
            refine_text = area.inner_text()
            if "What they were given" in refine_text:
                break
            pg.wait_for_timeout(300)
        assert "What they were given" in refine_text, \
            "the refine group shows no shared input area"
        assert rgroup.locator(":scope > details.smoke-prompt-area .smoke-input").count() == 2, \
            "the refine group does not show both shared inputs"
        assert rgroup.locator(":scope > details.smoke-prompt-area .smoke-input details.smoke-mesh").count() == 1, \
            "the refine group's shared mesh input does not stand as its mesh fold"
        assert rgroup.locator(".compare-cell .smoke-results-area .smoke-input").count() == 0, \
            "a grouped refine case's results repeat the shared inputs"

    def inputs_unrecorded():
        data = r.api("/smoke")[1]
        labels = {row["id"]: row["label"] for row in data["workflows"]}
        guide = spa_item(pg, labels["guide-redraw"])
        assert guide.count() == 1, "the guide-redraw case does not stand in the results"
        spa_open_item(guide)
        assert "The reference media wasn't recorded for this run" in guide.inner_text(), \
            "the pre-recording run does not word its missing inputs"
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(shots / "56-real-smoke-inputs.png"))
        # Leave the page on Home, where the next step expects to start:
        # it navigates to the Smoke surface itself, and a same-address
        # goto would not reload the page — the comparison step would
        # read this step's payload until the next live beat.
        pg.goto(base + "/")
        pg.wait_for_selector("a:has-text('Start something new')")

    r.step('real mode: the Smoke page shows what each run was given, beside what it made', inputs_edit_group)
    r.step("real mode: the refine group's shared inputs stand once at their group, the mesh as its own fold", inputs_refine_group)
    r.step('real mode: a run from before input recording words its missing inputs instead of reconstructing them', inputs_unrecorded)

    def _compare_setup(holder):
        # A real ledger with two still runs in it, seeded through the
        # ledger's own DD_SMOKE_FILE override, with fingerprints taken
        # from the case definitions so the runs read as fresh passes.
        # The two models were asked the same thing, so their kept outputs
        # must sit side by side in one comparison group, under the shared
        # ask shown once.
        # On the SPA (issue #915) a comparison cell carries the member's
        # whole surface (corrected spec C4), so the glance the legacy
        # page rationed — first output only, the rest counted as "1 more
        # in its record" — is not the SPA's shape: the first still kept
        # two outputs, and its cell's results area shows both, standing
        # in the grid itself.
        from depthdriver.smoke import cases as smoke_cases

        stills = [c for c in smoke_cases.derive_cases()
                  if c.kind == "workflow" and c.run.get("driver_kind") == "still" and not c.skip][:2]
        assert len(stills) == 2, "fewer than two still cases to compare"
        home = Path(tempfile.mkdtemp(prefix="dd-e2e-smoke-"))
        entries = {}
        for i, c in enumerate(stills):
            wid = c.workflows[0]
            png = home / "smoke-artifacts" / f"workflow--{wid}" / "latest" / "output.png"
            png.parent.mkdir(parents=True)
            png.write_bytes(_solid_png((198, 44, 44) if i == 0 else (44, 44, 198)))
            if i == 0:
                # The first run kept a second output too: on the SPA
                # the whole set stands in the member's cell, asserted
                # below.
                extra = png.parent / "output-2.png"
                extra.write_bytes(_solid_png((44, 198, 44)))
            entries[c.id] = {
                "at": "2026-12-07T08:00:00-06:00", "by": None, "machine": "e2e",
                "profile": "16gb", "verdict": "pass", "seconds": 11.0 + i,
                "vram_mib": 8100 + 100 * i, "fingerprint": c.fingerprint,
                "measurements": {"width": 512, "height": 512, "saturation": 0.5},
                "problems": [], "notProven": ["Whether the picture looks right."],
                "request": {"prompt": "Game art, one clear subject. " + (c.run.get("prompt") or ""),
                            "negative": c.run.get("negative"), "seed": 4242, "size": [512, 512],
                            "workflow": wid, "models": list(c.models), "settings": {}},
                "artifacts": [{"name": "output.png", "kind": "image", "slot": "latest",
                               "path": f"smoke-artifacts/workflow--{wid}/latest/output.png"}]
                + ([{"name": "output-2.png", "kind": "image", "slot": "latest",
                     "path": f"smoke-artifacts/workflow--{wid}/latest/output-2.png"}] if i == 0 else [])}
        (home / "smoke.json").write_text(json.dumps({"schema": "dd.smoke/1", "cases": entries}))
        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(home / "smoke.json")
        data = r.api("/smoke")[1]
        rows = {row["id"]: row for row in data["workflows"]}
        for c in stills:
            assert rows[c.workflows[0]]["state"] == "pass", "the seeded run does not read as a pass"
            assert rows[c.workflows[0]]["ask"] == rows[stills[0].workflows[0]]["ask"], \
                "the two still cases do not carry the same ask"
        return {"rows": rows, "stills": stills}

    _compare_holder = {}
    _compare = staged(_compare_holder, _compare_setup)

    def compare_phone():
        ctx = _compare()
        rows = ctx["rows"]
        stills = ctx["stills"]
        spa_goto(pg, base)
        grp = pg.locator("details.smoke-group",
                         has=pg.locator(f'b:text-is("{rows[stills[0].workflows[0]]["label"]}")'))
        grp.wait_for()
        assert grp.count() == 1, "the two still cases are not in one comparison group"
        assert grp.evaluate("d => d.open"), "the still comparison group does not start open"
        # The cells stand side by side in the grid, each carrying
        # its member's whole made side in its results area: the
        # first still's two kept outputs both stand in its cell.
        first_cell = grp.locator(".compare-cell",
                                 has=pg.locator(f'b:text-is("{rows[stills[0].workflows[0]]["label"]}")'))
        second_cell = grp.locator(".compare-cell",
                                  has=pg.locator(f'b:text-is("{rows[stills[1].workflows[0]]["label"]}")'))
        assert first_cell.count() == 1 and second_cell.count() == 1, \
            "the two stills do not stand as cells in the group"
        assert first_cell.locator(".smoke-results-area img.smoke-img").count() == 2, \
            "the first still's cell does not carry both of its kept outputs"
        assert second_cell.locator(".smoke-results-area img.smoke-img").count() == 1, \
            "the second still's cell does not carry its kept output"
        # The page updates itself on a beat, so the located group can
        # be replaced mid-gesture; locate it again and retry, like the
        # other steps that touch the live page. The scroll comes
        # first: the pictures load lazily, so the ones below the
        # fold have not started until the group is on screen — the
        # load wait below can only be met once a person could see
        # them.
        for attempt in range(3):
            try:
                grp.scroll_into_view_if_needed()
                break
            except Exception:
                if attempt == 2:
                    raise
                pg.wait_for_timeout(300)
                grp = pg.locator("details.smoke-group",
                                 has=pg.locator(f'b:text-is("{rows[stills[0].workflows[0]]["label"]}")'))
        # The load wait is scoped to this group: the page holds
        # every comparison group at once, and the pictures in
        # the groups below the fold are lazy — they cannot
        # complete until someone scrolls to them, so a
        # page-wide wait could never be met.
        for _ in range(40):
            if grp.evaluate(
                    "el => [...el.querySelectorAll('.smoke-results-area img')]"
                    ".every(i => i.complete && i.naturalWidth > 0)"):
                break
            pg.wait_for_timeout(250)
        assert grp.evaluate(
            "el => [...el.querySelectorAll('.smoke-results-area img')]"
            ".every(i => i.complete && i.naturalWidth > 0)"), \
            "the group's pictures never finished loading"
        # Each cell's made picture is named exactly once (issues
        # #1048, #1050). With the reference pictures on, the
        # pair's own "Made — {label}" head above the picture is
        # the naming, and no caption stands beneath it repeating
        # the head's words around the one picture. With the
        # references off the head vanishes (#698 point 3) and
        # the caption under the picture becomes its only name —
        # the caption's reads (its words, its place below the
        # picture) run in that state. The step stands the
        # references on itself first (the view settings persist
        # across the scenario's steps) and restores them after.
        refs_chip = pg.locator(".smoke-toparea button.chip",
                               has_text="Reference pictures")

        def refs_on():
            return "on" in (refs_chip.get_attribute("class") or "").split()

        spa_open_panel(pg, "Settings")
        if not refs_on():
            spa_tap(refs_chip)
            for _ in range(8):
                if refs_on():
                    break
                pg.wait_for_timeout(250)
        assert refs_on(), refs_chip.inner_text()
        for cell, wf in ((first_cell, stills[0].workflows[0]),
                         (second_cell, stills[1].workflows[0])):
            label = rows[wf]["label"]
            heads = cell.locator(".smoke-results-area .smoke-media-head",
                                 has_text=f"Made — {label}")
            assert heads.count() == 1, \
                "the cell's made picture lost its pair head"
            assert cell.locator(".smoke-caption").count() == 0, \
                "the caption repeats the pair head's naming"
        spa_tap(refs_chip)
        for _ in range(24):
            if first_cell.locator(".smoke-caption").count() == 1:
                break
            pg.wait_for_timeout(250)
        for cell, wf in ((first_cell, stills[0].workflows[0]),
                         (second_cell, stills[1].workflows[0])):
            cap = cell.locator(".smoke-caption")
            assert cap.count() == 1, \
                "with the references off, the cell's made picture carries no caption"
            assert cap.inner_text() == rows[wf]["label"], cap.inner_text()
            img_box = cell.locator(".smoke-results-area img.smoke-img").first.bounding_box()
            cap_box = cap.bounding_box()
            assert img_box and cap_box and \
                cap_box["y"] >= img_box["y"] + img_box["height"] - 2, (img_box, cap_box)
        spa_tap(refs_chip)
        for _ in range(24):
            if first_cell.locator(".smoke-results-area .smoke-media-head",
                                   has_text="Made — ").count() == 1:
                break
            pg.wait_for_timeout(250)
        assert refs_on(), "the references did not come back on"
        # The shared ask stands once, at the group: open its prompt
        # fold and read it there.
        area = grp.locator(":scope > details.smoke-prompt-area")
        area.evaluate("d => { d.open = true; }")
        assert area.locator(".smoke-prompt").inner_text().count("red glass potion bottle") == 1, \
            "the shared ask is not shown exactly once above the grid"
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(shots / "43-real-smoke-compare.png"))

    def compare_wide():
        ctx = _compare()
        rows = ctx["rows"]
        stills = ctx["stills"]
        wide = browser.new_context(viewport={"width": 1280, "height": 800})
        wpg = wide.new_page()
        wpg.on("pageerror", lambda e: r.errs.append("pageerror (wide): " + str(e)))
        spa_goto(wpg, base)
        wgrp = wpg.locator("details.smoke-group",
                           has=wpg.locator(f'b:text-is("{rows[stills[0].workflows[0]]["label"]}")'))
        wgrp.wait_for()
        for attempt in range(3):
            try:
                wgrp.scroll_into_view_if_needed()
                break
            except Exception:
                if attempt == 2:
                    raise
                wpg.wait_for_timeout(300)
                wgrp = wpg.locator("details.smoke-group",
                                   has=wpg.locator(f'b:text-is("{rows[stills[0].workflows[0]]["label"]}")'))
        # The wait covers the results area's pictures, as on
        # the phone page: the group's other pictures stand
        # inside folds that start shut (the prompt fold's
        # given side), and a lazy picture inside a shut fold
        # cannot complete until the fold opens — it is not
        # part of what this comparison shows.
        for _ in range(40):
            if wgrp.evaluate(
                    "el => [...el.querySelectorAll('.smoke-results-area img')]"
                    ".every(i => i.complete && i.naturalWidth > 0)"):
                break
            wgrp.evaluate(
                "el => { const i = [...el.querySelectorAll('.smoke-results-area img')]"
                ".find(i => !(i.complete && i.naturalWidth > 0));"
                " if (i) i.scrollIntoView({block: 'center'}); }")
            wpg.wait_for_timeout(250)
        assert wgrp.evaluate(
            "el => [...el.querySelectorAll('.smoke-results-area img')]"
            ".every(i => i.complete && i.naturalWidth > 0)"), \
            "the group's pictures never finished loading on the wide page"
        wpg.wait_for_timeout(300)
        wpg.screenshot(path=str(shots / "44-real-smoke-compare-wide.png"))
        wide.close()

    r.step('real mode: two models asked the same thing compare side by side on the Smoke page', compare_phone)
    r.step('real mode: the comparison stands side by side on a wide page too', compare_wide)
    def compare_cleanup():
        os.environ.pop("DD_SMOKE_FILE", None)
    r.step('real mode compare: the ledger override is lifted', compare_cleanup)

    def _foreign_setup(holder):
        # A words-only still group where one member's ledger entry was
        # recorded under a different shape of its case — a redefined
        # case, run anywhere — and kept a picture that shape was fed.
        # The group must not present that picture as what they were all
        # given: no input picture renders anywhere in the group, the
        # stale member's own item included, and the stale member's item
        # words why its kept inputs are not shown as this test's. The
        # fresh members' entries are marked current; the foreign one
        # is not.
        # On the SPA (issue #915) the group's shared area is its prompt
        # fold; the "different shape" wording lives on the stale
        # member's own item, in its results area, where the SPA's
        # record pair stands in place of the superseded inputs.
        from depthdriver.smoke import cases as smoke_cases

        stills = [c for c in smoke_cases.derive_cases()
                  if c.kind == "workflow" and c.run.get("driver_kind") == "still" and not c.skip
                  and c.run.get("prompt") == smoke_cases.STILL_PROMPT][:3]
        assert len(stills) == 3, "fewer than three words-only still cases"
        home = Path(tempfile.mkdtemp(prefix="dd-e2e-smoke-foreign-"))
        entries = {}
        for i, c in enumerate(stills):
            wid = c.workflows[0]
            png = home / "smoke-artifacts" / f"workflow--{wid}" / "latest" / "output.png"
            png.parent.mkdir(parents=True)
            png.write_bytes(_solid_png((198, 44, 44)))
            entry = {
                "at": "2026-12-07T08:00:00-06:00", "by": None, "machine": "e2e",
                "profile": "16gb", "verdict": "pass", "seconds": 11.0,
                "vram_mib": 8100, "fingerprint": c.fingerprint,
                "measurements": {"width": 512, "height": 512, "saturation": 0.5},
                "problems": [], "notProven": [],
                "request": {"prompt": "Game art, one clear subject. " + (c.run.get("prompt") or ""),
                            "negative": c.run.get("negative"), "seed": 4242, "size": [512, 512],
                            "workflow": wid, "models": list(c.models), "settings": {}},
                "artifacts": [{"name": "output.png", "kind": "image", "slot": "latest",
                               "path": f"smoke-artifacts/workflow--{wid}/latest/output.png"}]}
            if i == 2:
                entry["fingerprint"] = "recorded-under-a-different-shape"
                sil = home / "smoke-artifacts" / f"workflow--{wid}" / "inputs" / "silhouette.png"
                sil.parent.mkdir(parents=True)
                sil.write_bytes(_solid_png((255, 0, 255)))
                entry["inputs"] = [{"name": "silhouette.png", "kind": "image", "slot": "inputs",
                                    "path": f"smoke-artifacts/workflow--{wid}/inputs/silhouette.png",
                                    "role": "The picture it started from"}]
            entries[c.id] = entry
        (home / "smoke.json").write_text(json.dumps({"schema": "dd.smoke/1", "cases": entries}))
        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(home / "smoke.json")
        data = r.api("/smoke")[1]
        rows = {row["id"]: row for row in data["workflows"]}
        stale_wid = stills[2].workflows[0]
        assert rows[stale_wid]["state"] == "stale", "the foreign entry does not read stale"
        assert rows[stale_wid]["entry_current"] is False, "the foreign entry is marked current"
        assert rows[stills[0].workflows[0]]["entry_current"] is True, \
            "a fresh entry is not marked current"
        return {"rows": rows, "stills": stills, "stale_wid": stale_wid}

    _foreign_holder = {}
    _foreign = staged(_foreign_holder, _foreign_setup)

    def foreign_group():
        ctx = _foreign()
        rows = ctx["rows"]
        stills = ctx["stills"]
        spa_goto(pg, base)
        grp = pg.locator("details.smoke-group",
                         has=pg.locator(f'b:text-is("{rows[stills[0].workflows[0]]["label"]}")'))
        assert grp.count() == 1, "the still cases are not in one comparison group"
        grp.evaluate("d => { d.open = true; }")
        area = grp.locator(":scope > details.smoke-prompt-area")
        area.evaluate("d => { d.open = true; }")
        ask_text = area.inner_text()
        assert "What they were given" not in ask_text, \
            "the group presents a different shape's kept picture as what they were all given"
        assert grp.locator(".smoke-input").count() == 0, \
            "an input picture renders somewhere in the group"
        ctx["grp"] = grp

    def foreign_member():
        ctx = _foreign()
        rows = ctx["rows"]
        stills = ctx["stills"]
        stale_wid = ctx["stale_wid"]
        grp = ctx["grp"]
        stale_cell = grp.locator(".compare-cell",
                                 has=pg.locator(f'b:text-is("{rows[stale_wid]["label"]}")'))
        assert stale_cell.count() == 1, "the stale member is not in the group"
        spa_open_item(stale_cell)
        assert "different shape of this test" in stale_cell.inner_text(), \
            "the stale member's item does not word why its recorded inputs are not shown"
        pg.screenshot(path=str(shots / "45-real-smoke-foreign-inputs.png"))

    r.step('real mode: a run recorded under a different shape of a case never lends its inputs to the group', foreign_group)
    r.step("real mode: the stale member's item words why its recorded inputs are not shown as this test's", foreign_member)
    def foreign_cleanup():
        os.environ.pop("DD_SMOKE_FILE", None)
    r.step('real mode foreign inputs: the ledger override is lifted', foreign_cleanup)

    def _mixed_setup(holder):
        # The incident of 2026-12-07 (issue #298): a words-only still
        # group where one member's CURRENT entry carries an input the
        # ask never declared — a reference its setup auto-attached at
        # run time — while the other members' current entries record
        # that they were fed nothing. The group must not present that
        # one member's input as what they were all given: the shared
        # area words the disagreement instead, and the unfed rows show
        # no input at all.
        # On the SPA (issue #915) the group's shared area is its prompt
        # fold, and its wording is the SPA's own: "They were not all
        # fed the same thing — each case shows what it was given." The
        # fed member's own showing keeps that promise since issue
        # #919: the item's given side stands on what the run was
        # actually fed (the entry's kept inputs), not on the case
        # definition's expectations — this definition declares no
        # inputs, and the recorded input renders on the member's own
        # item, asserted in mixed_members below.
        from depthdriver.smoke import cases as smoke_cases

        stills = [c for c in smoke_cases.derive_cases()
                  if c.kind == "workflow" and c.run.get("driver_kind") == "still" and not c.skip
                  and c.run.get("prompt") == smoke_cases.STILL_PROMPT][:3]
        assert len(stills) == 3, "fewer than three words-only still cases"
        home = Path(tempfile.mkdtemp(prefix="dd-e2e-smoke-mixed-"))
        entries = {}
        for i, c in enumerate(stills):
            wid = c.workflows[0]
            png = home / "smoke-artifacts" / f"workflow--{wid}" / "latest" / "output.png"
            png.parent.mkdir(parents=True)
            png.write_bytes(_solid_png((198, 44, 44)))
            entry = {
                "at": "2026-12-07T08:00:00-06:00", "by": None, "machine": "e2e",
                "profile": "16gb", "verdict": "pass", "seconds": 11.0,
                "vram_mib": 8100, "fingerprint": c.fingerprint,
                "measurements": {"width": 512, "height": 512, "saturation": 0.5},
                "problems": [], "notProven": [],
                "request": {"prompt": "Game art, one clear subject. " + (c.run.get("prompt") or ""),
                            "negative": c.run.get("negative"), "seed": 4242, "size": [512, 512],
                            "workflow": wid, "models": list(c.models), "settings": {}},
                "artifacts": [{"name": "output.png", "kind": "image", "slot": "latest",
                               "path": f"smoke-artifacts/workflow--{wid}/latest/output.png"}],
                "inputs": []}
            if i == 2:
                card = home / "smoke-artifacts" / f"workflow--{wid}" / "inputs" / "card.png"
                card.parent.mkdir(parents=True)
                card.write_bytes(_solid_png((44, 198, 44)))
                entry["inputs"] = [{"name": "card.png", "kind": "image", "slot": "inputs",
                                    "path": f"smoke-artifacts/workflow--{wid}/inputs/card.png",
                                    "role": "The test card"}]
            entries[c.id] = entry
        (home / "smoke.json").write_text(json.dumps({"schema": "dd.smoke/1", "cases": entries}))
        holder["prev_smoke_file"] = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(home / "smoke.json")
        data = r.api("/smoke")[1]
        rows = {row["id"]: row for row in data["workflows"]}
        for c in stills:
            assert rows[c.workflows[0]]["entry_current"] is True, \
                "a seeded entry does not read as current"
        fed_wid = stills[2].workflows[0]
        assert len(rows[fed_wid]["entry"]["inputs"]) == 1, \
            "the fed member's recorded input is not in the payload"
        assert rows[stills[0].workflows[0]]["entry"]["inputs"] == [], \
            "an unfed member's entry does not record that it was fed nothing"
        return {"rows": rows, "stills": stills, "fed_wid": fed_wid}

    _mixed_holder = {}
    _mixed = staged(_mixed_holder, _mixed_setup)

    def mixed_group():
        ctx = _mixed()
        rows = ctx["rows"]
        stills = ctx["stills"]
        spa_goto(pg, base)
        grp = pg.locator("details.smoke-group",
                         has=pg.locator(f'b:text-is("{rows[stills[0].workflows[0]]["label"]}")'))
        assert grp.count() == 1, "the still cases are not in one comparison group"
        grp.evaluate("d => { d.open = true; }")
        area = grp.locator(":scope > details.smoke-prompt-area")
        area.evaluate("d => { d.open = true; }")
        ask_text = area.inner_text()
        assert "They were not all fed the same thing" in ask_text, \
            "the group does not word that its runs were fed differently"
        assert "What they were given" not in ask_text, \
            "the group presents one member's input as what they were all given"
        assert area.locator(".smoke-input").count() == 0, \
            "an input picture renders in the group's shared area"
        ctx["grp"] = grp

    def mixed_members():
        ctx = _mixed()
        rows = ctx["rows"]
        stills = ctx["stills"]
        fed_wid = ctx["fed_wid"]
        grp = ctx["grp"]
        # The fed member stands in the group, and its own item
        # shows what it was given (issue #919): the recorded input
        # renders on the member's item under its Given head, even
        # though its case definition declares no inputs.
        fed_cell = grp.locator(".compare-cell",
                               has=pg.locator(f'b:text-is("{rows[fed_wid]["label"]}")'))
        assert fed_cell.count() == 1, "the fed member is not in the group"
        # The counts read the cell's results area — where the
        # pair stands — the same scoping the shared-inputs steps
        # use (".compare-cell .smoke-results-area .smoke-input"):
        # a whole-cell count also reads whatever else the item
        # carries, and the first form of this assertion failed on
        # that wider count, not on the pair.
        assert fed_cell.locator(".smoke-results-area .smoke-input").count() == 1, \
            "the fed member's recorded input does not render in its results area"
        assert "Given" in fed_cell.locator(".smoke-results-area").inner_text(), \
            "the fed member's item carries no Given side"
        for c in stills[:2]:
            cell = grp.locator(".compare-cell",
                               has=pg.locator(f'b:text-is("{rows[c.workflows[0]]["label"]}")'))
            assert cell.count() == 1, "an unfed member is not in the group"
            assert cell.locator(".smoke-results-area .smoke-input").count() == 0, \
                "an input picture renders on an unfed member's item"
            assert "What this one was given" not in cell.inner_text(), \
                "an unfed member's item claims an input"
        pg.screenshot(path=str(shots / "46-real-smoke-mixed-inputs.png"))

    r.step("real mode: one member's auto-attached input is that member's, never the group's", mixed_group)
    r.step('real mode: the fed member shows what it was given; the unfed members claim no input', mixed_members)
    def mixed_cleanup():
        os.environ.pop("DD_SMOKE_FILE", None)
    r.step('real mode mixed inputs: the ledger override is lifted', mixed_cleanup)

    def note_form():
        # A note left through the page on a case with a run on record
        # (the seeded guide-redraw pass) — and, since issue #849, the
        # acceptance walk for the person's verdict: the checks passed
        # this result, so the form carries no flag tick (adding the
        # note is the act), the saved note stands as her fail verdict
        # on the row while the machine state stays pass, and marking
        # the note done restores the pass. This is the flow the
        # practice page cannot offer — since the F1 fix its rows have
        # no result, so they carry no note form; the form lives where
        # a result does. The second half is the draft the practice
        # live-updates step used to type into a never-run row's box:
        # words half-typed in the new-note box survive the live beat,
        # focus and caret included.
        # On the SPA (issue #915) the note is left on the case's item
        # in the results area, through the actions area's note block —
        # the form there opens on the reader's act ("Add a note"), the
        # contingent-controls shape of the corrected spec. A plain
        # passed case carries no note controls on the SPA until it has
        # a note or a queue standing (issue #917), so the step first
        # leaves the case a wordless flag through the API: the flag
        # asks for the look, and the words below are the verdict left
        # against it, exactly as before.
        # The steps before this one point the ledger env at their own
        # temp ledgers and pop it when they finish, leaving the backend
        # reading the default (empty) ledger: point it back at this
        # scenario's seeded ledger, whose entries these last two steps
        # stand on.
        os.environ["DD_SMOKE_FILE"] = str(seed_dir / "smoke.json")
        case = "workflow:guide-redraw"
        st, out = r.api("/smoke/notes", {"case": case, "text": "", "flagged": True})
        assert st == 200, out
        data = r.api("/smoke")[1]
        before = data["flagged"]
        brow = next(row for row in data["workflows"] if row["case"] == case)
        assert brow["state"] == "pass" and brow["person_fail"] is None, brow
        spa_goto(pg, base)
        item = spa_item(pg, brow["label"])
        assert item.count() == 1, "the guide-redraw case does not stand in the results"
        spa_open_item(item)
        block = item.locator(".smoke-notes").first
        spa_tap(block.get_by_role("button", name="Add a note"))
        box = block.locator("textarea.note-input")
        assert box.count() == 1, "a row with a result does not offer the note form"
        assert block.locator("input[type='checkbox']").count() == 0, \
            "a passed case's note form still asks for a separate flag tick"

    def note_verdict():
        case = "workflow:guide-redraw"
        data = r.api("/smoke")[1]
        brow = next(row for row in data["workflows"] if row["case"] == case)
        item = spa_item(pg, brow["label"])
        before = data["flagged"]
        spa_open_item(item)
        block = item.locator(".smoke-notes").first
        box = block.locator("textarea.note-input")
        box.scroll_into_view_if_needed()
        box.fill("The checks passed this, but the pose is wrong.")
        save = block.get_by_role("button", name="Save the note")
        # The button sits deep in a long page: bring it into view and let
        # the scroll come to rest first, like a person who has stopped
        # scrolling — a tap mid-scroll is swallowed by the browser and
        # the note never saves.
        save.scroll_into_view_if_needed()
        last_y = None
        for _ in range(40):
            y = pg.evaluate("window.scrollY")
            if y == last_y:
                break
            last_y = y
            pg.wait_for_timeout(100)
        spa_tap(save)
        # Wait for the note itself on the redrawn row, and read the
        # verdict through the API — the toast says the result stands
        # failed on the note and fades, so it is not the arbiter.
        pg.wait_for_selector("text=The checks passed this, but the pose is wrong.", state="attached")
        for _ in range(20):
            data = r.api("/smoke")[1]
            brow = next(row for row in data["workflows"] if row["case"] == case)
            if brow["person_fail"] is not None:
                break
            pg.wait_for_timeout(500)
        assert brow["state"] == "pass", brow
        assert brow["person_fail"] is not None and \
            brow["person_fail"]["text"] == "The checks passed this, but the pose is wrong.", brow
        assert data["flagged"] == before, \
            "the note was saved as a flag instead of standing as the verdict"
        assert item.locator(".smoke-face-qual").first.inner_text() == "person fail", \
            item.inner_text()

    def note_close_out():
        case = "workflow:guide-redraw"
        data = r.api("/smoke")[1]
        brow = next(row for row in data["workflows"] if row["case"] == case)
        item = spa_item(pg, brow["label"])
        before = data["flagged"]
        # Marking the note done is the deliberate close-out: the
        # verdict lifts and the case is simply passed again. The
        # exchange is driven on the note's own line in the history
        # fold, and the whole exchange retries if a redraw cut into
        # it; the API poll is the arbiter.
        words = "Re-posed and re-run: it stands right now."
        for attempt in range(3):
            spa_open_item(item)
            hist = item.locator("details.smoke-notes-history")
            line = hist.locator("ul.notes > li",
                                has_text="The checks passed this, but the pose is wrong.").first
            spa_tap(line.get_by_role("button", name="Mark done"))
            line.locator("textarea.note-input").fill(words)
            spa_tap(line.get_by_role("button", name="Close it out"))
            for _ in range(20):
                data = r.api("/smoke")[1]
                brow = next(row for row in data["workflows"] if row["case"] == case)
                if brow["person_fail"] is None:
                    break
                pg.wait_for_timeout(500)
            if brow["person_fail"] is None:
                break
            if attempt == 2:
                raise AssertionError("the marked-done note still stands as the verdict")
        assert brow["person_fail"] is None, \
            "the marked-done note still stands as the verdict"
        assert brow["state"] == "pass", brow
        assert data["flagged"] == before, "closing the note out changed the flag count"
        pg.wait_for_selector("text=Closed out by", state="attached")
        pg.wait_for_selector(f"text={words}", state="attached")

    def note_draft():
        case = "workflow:guide-redraw"
        data = r.api("/smoke")[1]
        brow = next(row for row in data["workflows"] if row["case"] == case)
        item = spa_item(pg, brow["label"])
        block = item.locator(".smoke-notes").first
        # A draft in the fresh note box, typed while another note lands
        # through the API: the live beat rebuilds the row around it and
        # the words, the focus and the caret stay exactly as typed.
        block = item.locator(".smoke-notes").first
        if block.locator("textarea.note-input").count() == 0:
            spa_tap(block.get_by_role("button", name="Add a note"))
        box = block.locator("textarea.note-input")
        spa_tap(box)
        box.fill("A draft that must not be lost")
        box.evaluate("el => el.setSelectionRange(el.value.length, el.value.length)")
        caret = box.evaluate("el => el.selectionStart")
        st, out = r.api("/smoke/notes", {"case": case, "text": "A second note, posted while a draft was being typed.", "flagged": False})
        assert st == 200, out
        pg.wait_for_selector("text=A second note, posted while a draft was being typed.", state="attached", timeout=60000)
        assert box.input_value() == "A draft that must not be lost", "an update overwrote a half-typed note"
        assert box.evaluate("el => document.activeElement === el"), "the update stole focus from the note box"
        assert box.evaluate("el => el.selectionStart") == caret, "the update moved the caret in the note box"
        pg.keyboard.type(" — still typing")
        assert box.input_value() == "A draft that must not be lost — still typing", \
            "typing through the refresh lost or reordered words"
        pg.screenshot(path=str(shots / "57-real-smoke-note.png"), full_page=True)

    r.step('real mode: a note on a passed result is her fail verdict until marked done; a draft survives the live beat', note_form)
    r.step('real mode: the note saved on the page stands as her fail verdict while the machine state stays pass', note_verdict)
    r.step('real mode: marking the note done lifts the verdict and keeps its resolution on the record', note_close_out)
    r.step('real mode: a draft in the note box survives the live beat — words, focus and caret', note_draft)

    def save_editor():
        # Saving a smoke note used to redraw the whole page (focus fell
        # to the page body) while the toast's room-making padded the view
        # by the scroll depth — the page leapt away and snapped back.
        # Scroll deep, save, and watch the save's whole life. The leap
        # is what is measured: what the person is looking at may not
        # wander (a leap away and a snap back is a wide spread) nor end
        # displaced by more than a small allowance, and focus may not
        # fall off the controls.
        # On the SPA (issue #915) the measured thing is the notes
        # block's own position on screen, not the raw scroll number:
        # the browser's scroll anchoring moves window.scrollY by
        # exactly the growth above the fold when a save lands (probe-
        # measured during this migration: scrollY +166 while the
        # block's screen position moved 0), so the scroll offset is
        # the anchoring arithmetic, not the view. The block's screen
        # position is the view, and it is held to the legacy numbers —
        # spread of 4, displacement of 90. (The SPA's toast is an
        # overlay that makes no room, so there is no padding left to
        # measure.) The box this step saves from is the record's own
        # note form, inside the case's "Full record and notes" fold.
        # This step lives in real mode since the F1 fix: the note box
        # it saves from exists only on a row with a result, so it drives
        # one of the seeded rows — the qwen edit case, inside its
        # comparison group. A plain passed case carries no note controls
        # on the SPA until it has a note (issue #917), so the step first
        # leaves the case a note through the API — unflagged, so the
        # case keeps its passed standing and nothing else on the page
        # moves when the save lands.
        os.environ["DD_SMOKE_FILE"] = str(seed_dir / "smoke.json")
        case = "workflow:qwen-int8-edit"
        st, out = r.api("/smoke/notes", {"case": case, "text": "A first note, left through the API.", "flagged": False})
        assert st == 200, out
        spa_goto(pg, base)
        labels = {row["case"]: row["label"] for row in r.api("/smoke")[1]["workflows"]}
        cell = spa_item(pg, labels[case])
        assert cell.count() == 1, "the qwen edit case does not stand in the results"
        # The page updates itself on a beat, so an element can be
        # replaced mid-gesture; locate and fill again if one lands in
        # the way. The update preserves folds a person has opened, so
        # folds opened here stay open for the save.
        save = None
        block = None
        for attempt in range(3):
            spa_open_item(cell)
            block = cell.locator(".smoke-notes").last
            box = block.locator("textarea.note-input")
            save = block.get_by_role("button", name="Save the note")
            try:
                box.scroll_into_view_if_needed()
                box.fill("A note saved without the page jumping")
                break
            except Exception:
                if attempt == 2:
                    raise
                pg.wait_for_timeout(300)
        # Let the page finish becoming itself before the save: the
        # cell's pictures load lazily, and a picture still loading
        # when the save is clicked finishes during the sample window
        # and grows the cell around the form — that growth is the
        # page settling, not the save leaping, so it is waited out
        # here (the document's height steady, the cell's pictures
        # all in), the way it has settled for a person who has been
        # reading the case before writing in it.
        last_h = None
        for _ in range(60):
            settled = cell.evaluate(
                "el => [...el.querySelectorAll('img')].every(i => i.complete)")
            h = pg.evaluate("document.documentElement.scrollHeight")
            if settled and h == last_h:
                break
            last_h = h
            pg.wait_for_timeout(150)

    def save_measured():
        case = "workflow:qwen-int8-edit"
        labels = {row["case"]: row["label"] for row in r.api("/smoke")[1]["workflows"]}
        cell = spa_item(pg, labels[case])
        block = cell.locator(".smoke-notes").last
        save = block.get_by_role("button", name="Save the note")
        save.evaluate("el => el.scrollIntoView({block: 'center'})")

        def block_top():
            try:
                return block.evaluate("el => Math.round(el.getBoundingClientRect().top)")
            except Exception:
                return None

        top0 = block_top()
        assert top0 is not None, "the notes block is not on screen to save from"
        spa_tap(save)
        tops, focus_lost = [], False
        for _ in range(35):
            s = pg.evaluate("({y: window.scrollY,"
                            " ae: document.activeElement ? document.activeElement.tagName : 'none'})")
            t = block_top()
            if t is not None:
                tops.append(t)
            if s["ae"] in ("BODY", "none"):
                focus_lost = True
            pg.wait_for_timeout(100)
        assert tops, "the notes block left the page across its own save"
        spread = max(tops) - min(tops)
        assert spread <= 4, f"the view wandered while saving — a leap and a snap back: {sorted(set(tops))} around {top0}"
        assert all(abs(t - top0) <= 90 for t in tops), \
            f"the view ended displaced while saving: {sorted(set(tops))} around {top0}"
        assert not focus_lost, "focus fell off the controls while saving"
        pg.wait_for_selector("text=A note saved without the page jumping", state="attached")
        assert cell.locator("textarea.note-input").count() >= 1, \
            "the note box left the page across its own save"
        rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
        assert any(n["text"] == "A note saved without the page jumping"
                   for n in rows[case]["notes"]), rows[case]["notes"]
        pg.screenshot(path=str(shots / "58-real-smoke-save.png"), full_page=True)

    r.step('real mode: smoke save — scroll and focus stay put, the toast makes no leap', save_editor)
    r.step("real mode: smoke save — the notes block's screen position and the focus hold across the save", save_measured)
    ctx.close()
    server.shutdown()
    server.server_close()
    os.environ.pop("DD_SMOKE_FILE", None)
    shutil.rmtree(seed_dir, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default=str(REPO / "tests" / "fixtures" / "minigame"))
    ap.add_argument("--shots", default=str(REPO / "e2e-shots"))
    ap.add_argument("--chrome", default=os.environ.get("DD_E2E_CHROME") or None)
    args = ap.parse_args()
    src = Path(args.game).resolve()
    tmp = Path(tempfile.mkdtemp(prefix="dd-e2e-"))
    game = tmp / src.name
    shutil.copytree(src, game, ignore=shutil.ignore_patterns("wip"))
    shots = Path(args.shots)
    # These scenarios belong to a named person: their marks and notes carry
    # the name, and the name prompt (issue #577) stays out of them — it has
    # its own scenario below, run against an empty host file. A host file
    # the caller already chose wins.
    if not os.environ.get("DD_HOST_FILE"):
        host = tmp / "host.toml"
        host.write_text('[me]\nname = "E2E"\n', encoding="utf-8")
        os.environ["DD_HOST_FILE"] = str(host)
    server, base = start(game)
    api = server.api

    def seed_protected(sid: str, type_id: str) -> None:  # a protected id is also reserved, so it is made behind the API
        api.b.store.save(api.b.store.blank(type_id, sid, sid.capitalize()), propagate=False)

    runs: list[Run] = []

    def collect(name: str, fn) -> None:
        # The same catch-and-tally Run.step gives steps, one level up
        # (issue #999): a scenario that raises outside a step call — server
        # or browser setup, inter-step state code, teardown — is collected
        # as a failure in the Run it registered when it was created, so the
        # steps it did finish keep their tallies; the remaining scenarios
        # still run and the tally below still prints.
        before = len(runs)
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            if len(runs) == before:
                runs.append(Run(base, shots, name))
            runs[-1].fails.append((f"{name}: scenario crashed outside a step", repr(e)[:600]))
            print("FAIL", name, "scenario crashed outside a step", repr(e)[:600])

    try:
        with sync_playwright() as p:
            launch = {"args": ["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]}
            if args.chrome:
                launch["executable_path"] = args.chrome
            browser = p.chromium.launch(**launch)
            collect(src.name, lambda: scenario(p, browser, base, shots, src.name, game, seed_protected, runs))
            collect(src.name + " pin", lambda: pin_scenario(p, browser, game, shots, src.name + " pin", runs))
            collect(src.name + " real", lambda: real_mode_scenario(p, browser, game, shots, src.name + " real", runs))
            collect(src.name + " name", lambda: name_scenario(p, browser, game, shots, src.name + " name", runs))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)
    errs = [e for r in runs for e in r.errs]
    fails = [f for r in runs for f in r.fails]
    skipped = [s for r in runs for s in r.skipped]
    passed = sum(r.passed for r in runs)
    print(f"\n{src.name}: {passed} passed, {len(fails)} failed, {len(skipped)} skipped, {len(errs)} page problems. Screenshots: {shots}")
    for e in errs:
        print("  ERROR", e)
    for name, why in fails:
        print("  FAIL ", name, why)
    for name, why in skipped:
        print("  SKIP ", name, why)
    return 1 if errs or fails else 0


if __name__ == "__main__":
    sys.exit(main())
