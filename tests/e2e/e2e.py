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
from depthdriver.core import catalog, chain  # noqa: E402
from depthdriver.studio.fastapi_server import make_fastapi_server  # noqa: E402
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

# Words that mean a screen leaked internals. Hidden "Details" panels are left out on purpose.
TECH = re.compile(r"\.png\b|\.glb\b|\.json\b|\bwip/|\bhard\b|\bsoft\b|\bnot_wired\b|\bundefined\b|\bnull\b|\[object|[{}]")

# Action and step-kind ids are internal names: on a screen they must always
# arrive as their plain-words labels (the audit #3 Verify leak — "A step kind,
# used by: animate" — is the class this catches). Ids that are also ordinary
# words in the studio's own copy (a step called Body, "Edit as text",
# "previews are smooth") cannot be told from the words themselves, so they
# stay out; a leaked list still trips on the ids around them. "wang" is one
# too, by way of a proper name: the catalog's own field label "Wang tilesets"
# (named for Hao Wang) reaches a button as "Add to wang tilesets". And
# "proportion": the starter template's own field help says "Width ratios the
# proportion check allows" — the ordinary noun, not the action id. And
# "sheet": the overlay action's own inputs text says "one captured sheet per
# piece" — the ordinary noun for a frame strip, on screen since overlay was
# wired in the M7 batch. And "rig": the cutout action's own label is "Cut into
# a 2D rig" — the ordinary noun for the thing it makes, on screen since cutout
# was wired in the M7 batch. And "outline": the outline action's own label is
# "Add a derived outline" — the ordinary noun again; the strengthened scan
# (#529) reads block boundaries the old glued scan could not, and this label
# is one of the words that surfaced.
_PLAIN_ID_WORDS = {"body", "edit", "export", "frame", "generate", "icon", "mesh", "outline", "pixel", "preview",
                   "proportion", "reference", "review", "rig", "sheet", "smooth", "sound", "tile", "tune", "variant", "wang"}
_ID_WORDS = sorted((set(catalog.actions()) | set(chain.kinds())) - _PLAIN_ID_WORDS)
TECH_IDS = re.compile(r"\b(" + "|".join(re.escape(w) for w in _ID_WORDS) + r")\b")


def start(game: Path, pin: str = "", simulate: bool = True):
    # The browser walks run against the production shell (FastAPI + uvicorn,
    # #712 slice 4): make_fastapi_server presents the studio server handle —
    # same arguments, same serve_forever/shutdown/server_address shape.
    server = make_fastapi_server(load_game(game), host="127.0.0.1", port=0, simulate=simulate, pin=pin)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def assert_tabs_one_row(pg) -> None:
    """All the bottom tabs must share one row (issue #184: the bar's grid
    still declared four columns after Smoke became the fifth tab, so Smoke
    wrapped onto a row of its own and the bar stood two rows tall; the same
    trap when Benchmarks became the sixth — the count is read from the bar
    itself now, so the next tab cannot silently re-break it. Since the
    declutter (issue #422) the bar holds exactly the primary loop — Home,
    Build, Smoke — so the count is pinned at three: a fourth tab coming
    back is a deliberate act, not a drift.)"""
    tops = pg.evaluate("[...document.querySelectorAll('.tabs a')].map(a => Math.round(a.getBoundingClientRect().top))")
    assert len(tops) == 3 and len(set(tops)) == 1, f"the tabs are not on one row (tops: {tops})"
    bar_h = pg.evaluate("document.querySelector('.tabs').getBoundingClientRect().height")
    assert bar_h < 70, f"the tab bar is {bar_h:.0f}px tall — more than one row of tabs"


class Run:
    def __init__(self, base: str, shots: Path, tag: str) -> None:
        self.base, self.shots, self.tag = base, shots, tag
        self.errs: list[str] = []
        self.fails: list[tuple[str, str]] = []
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

    def step(self, name: str, fn) -> None:
        try:
            fn()
            self.passed += 1
            print("ok  ", self.tag, name)
        except Exception as e:  # noqa: BLE001
            self.fails.append((name, repr(e)[:600]))
            print("FAIL", self.tag, name, repr(e)[:600])


def scenario(p, browser, base: str, shots: Path, tag: str, game_root: Path, seed) -> Run:
    r = Run(base, shots, tag)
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
            r.errs.append(f"{name}: technical words {sorted(set(bad))}")
        ids = TECH_IDS.findall(plain)
        if ids:
            r.errs.append(f"{name}: action ids on screen {sorted(set(ids))}")
        if pg.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"):
            r.errs.append(f"{name}: sideways overflow")
        small = pg.evaluate("""() => [...document.querySelectorAll('button, a.btn, a.item, select, input[type=text], input[type=number], input[type=password], summary, .tabs a')]
            .filter(e => { const b = e.getBoundingClientRect(); return b.width && b.height && getComputedStyle(e).visibility !== 'hidden' && (b.height < 36 || b.width < 36); })
            .map(e => (e.innerText || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 24))""")
        if small:
            r.errs.append(f"{name}: small tap targets {sorted(set(small))[:6]}")

    def shot(name: str, full: bool = False) -> None:
        check(name)
        retry(lambda: pg.screenshot(path=str(shots / f"{name}.png"), full_page=full, timeout=30000))

    def go(h: str) -> None:
        same = pg.url == base + "/#" + h

        def nav():
            pg.goto(base + "/#" + h)
            if same:
                pg.reload()

        retry(nav, attempts=2)
        pg.wait_for_timeout(450)

    def away() -> None:
        go("/jobs")
        pg.wait_for_timeout(150)

    state: dict = {"seed_protected": seed}

    def home():
        pg.goto(base + "/")
        pg.wait_for_selector("a.start-row")
        assert pg.is_visible("#sim-banner"), "practice banner missing"
        assert pg.locator(".tabs a").count() == 3
        assert pg.locator(".tabs a[data-tab='build']").count() == 1
        assert pg.locator(".tabs a[data-tab='smoke']").count() == 1
        assert pg.locator(".tabs a[data-tab='bench']").count() == 0
        assert pg.locator(".tabs a[data-tab='verify']").count() == 0
        assert pg.locator(".tabs a[data-tab='coverage']").count() == 0
        assert_tabs_one_row(pg)
        assert pg.inner_text("#title") == info["game"]
        assert "Might need a look" not in pg.inner_text("#view"), "practice store starts with a flag"
        shot("01-home", full=True)
        # The type catalogue is its own screen (design §7.1): Home's one
        # row leads to it, and the tiles live there.
        pg.click("a.start-row")
        pg.wait_for_selector(f".tile:has-text('{label(types[-1])}')")
        assert pg.locator(".tile[href^='#/type/']").count() == len(types), (pg.locator(".tile[href^='#/type/']").count(), len(types))
        assert pg.locator(".tile[href='#/scenarios']").count() == 1, "the scenario door has no tile of its own"
        go("/")
        pg.wait_for_selector("a.start-row")
    r.step(f"home: {len(types)} types from config, practice banner, the tabs share one row", home)

    def menu():
        pg.click("#menu-btn")
        pg.wait_for_selector("#menu:not([hidden])")
        for key in ("verify", "coverage", "bench", "hardware", "setups", "jobs", "feedback"):
            assert pg.locator(f"#menu a[data-menu='{key}']").count() == 1, f"the menu is missing its {key} row"
        pg.click("#menu a[data-menu='bench']")
        pg.wait_for_function("() => location.hash.startsWith('#/bench')")
        assert pg.is_hidden("#menu"), "the menu stayed open after choosing Benchmarks"
        pg.wait_for_function("() => document.getElementById('title').textContent === 'Benchmarks'")
        pg.click("#menu-btn")
        pg.wait_for_selector("#menu a[data-menu='bench'].on")
        pg.keyboard.press("Escape")
        assert pg.is_hidden("#menu"), "Escape did not close the menu"
        go("/")
    r.step("menu: the hamburger lists the moved sections, reaches Benchmarks, marks it, closes cleanly", menu)

    def create():
        pg.click("a.start-row")
        pg.wait_for_selector(f".tile:has-text('{label(deep)}')")
        pg.click(f".tile:has-text('{label(deep)}')")
        pg.wait_for_selector("a.btn.primary")
        shot("02-type-list")
        pg.click("a.btn.primary")
        pg.fill("input[placeholder='Name (required)']", "Test Subject")
        shot("03-new-subject")
        pg.click("button:has-text('Create')")
        pg.wait_for_url("**/step/start")
        pg.wait_for_selector("text=Approve this step")
        state["sid"] = pg.url.split("#/s/")[1].split("/")[0]
        shot("04-start-step")
    r.step(f"new {label(deep).lower()} lands on Start", create)
    sid = state.get("sid", "test-subject")
    plan = steps[deep]

    def overview():
        go(f"/s/{sid}")
        pg.wait_for_selector("text=Step 1 of")
        assert pg.locator(".step-row").count() == len(plan), pg.locator(".step-row").count()
        assert pg.locator(".step-row.locked").count() == len(plan) - 1
        shot("05-subject-steps", full=True)
    r.step(f"overview: {len(plan)} steps, all but Start locked", overview)

    def hold(locator):
        # Raw mouse events need viewport coordinates: scroll the target into view first,
        # or a long press below the fold (the linked-subject chip on a long overview)
        # lands outside the viewport and never reaches the element.
        locator.scroll_into_view_if_needed()
        box = locator.bounding_box()
        assert box, "nothing to hold"
        pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        pg.mouse.down()
        pg.wait_for_timeout(700)
        pg.mouse.up()
        pg.wait_for_selector("#sheet button:has-text('Edit')")

    def hold_to_edit():
        st, out = r.api("/subjects", {"type": deep, "name": "Linked Subject", "id": "linked-subject"})
        assert st == 200, out
        st, out = r.api(f"/subjects/{sid}/links", {"rel": "drops", "to": "linked-subject"})
        assert st == 200, out
        # A long press on a subject row offers Edit to its first open step.
        go(f"/type/{deep}")
        pg.wait_for_selector("a.item:has-text('Test Subject')")
        hold(pg.locator("a.item:has-text('Test Subject')").first)
        shot("32-hold-subject")
        pg.click("#sheet button:has-text('Edit')")
        pg.wait_for_url("**/step/start")
        # A long press on a step row offers Edit to that step; a normal tap still opens it.
        go(f"/s/{sid}")
        pg.wait_for_selector(".step-row")
        hold(pg.locator(".step-row").nth(1))
        shot("33-hold-step")
        pg.click("#sheet button:has-text('Edit')")
        pg.wait_for_url(f"**/step/{plan[1]['id']}")
        go(f"/s/{sid}")
        pg.wait_for_selector(".step-row")
        pg.locator(".step-row").first.click()
        pg.wait_for_url("**/step/start")
        # A long press on a linked subject offers Edit to that subject's first open step.
        go(f"/s/{sid}")
        pg.locator("details.door[data-door='links'] > summary").click()
        pg.wait_for_selector(".chip.link")
        hold(pg.locator(".chip.link").first)
        shot("34-hold-link")
        pg.click("#sheet button:has-text('Edit')")
        pg.wait_for_url("**/s/linked-subject/step/start")
    r.step("hold to edit: long-press a subject row, a step row and a linked subject, each offers Edit to its step", hold_to_edit)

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
        go("/")
        pg.wait_for_selector("a.start-row")
        go(f"/s/{sid}")
        door = pg.locator("details.door[data-door='links']")
        if not door.evaluate("el => el.open"):
            door.locator("> summary").click()
        row = door.locator(".link-row:has-text('Guarded Subject')")
        row.locator(".chip.prop").first.wait_for()
        chips = row.locator(".chip.prop").all_inner_texts()
        assert chips == ["Stance: lethal", "Stance: dutiful", "two-word radio orders"], chips
        shot("40-link-props", full=True)
        # The Connect form: stance is picked from the declared scale, in its
        # declared order — the eight words, lowest disposition first.
        form = door.locator("details.card", has_text="Link to something")
        form.locator("> summary").click()
        form.locator("select").first.select_option("guards")
        pick = form.locator(".chips-pick .chip")
        scale = ["lethal", "hostile", "resentful", "wary", "instrumental", "dutiful", "fond", "devoted"]
        assert pick.all_inner_texts() == scale, pick.all_inner_texts()
        pick.filter(has_text="lethal").click()
        pick.filter(has_text="fond").click()
        form.locator("input[type='text']").first.fill("short orders only")
        form.locator("select").nth(1).select_option(f"{deep}/second-guard")
        form.locator("button:has-text('Connect')").click()
        made = door.locator(".link-row:has-text('Second Guard')")
        made.locator(".chip.prop").first.wait_for()
        chips = made.locator(".chip.prop").all_inner_texts()
        assert chips == ["Stance: lethal", "Stance: fond", "short orders only"], chips
        shot("41-link-form", full=True)
    r.step("link props: stance and register read as chips on the subject page; the Connect form picks stance from the declared scale", link_props)

    def locked():
        third = plan[2]
        go(f"/s/{sid}/step/{third['id']}")
        pg.wait_for_selector("text=Finish Start first")
        shot("06-locked-step")
        if third["actions"]:
            st, out = r.api("/jobs", {"cmd": third["actions"][0], "subject": sid, "step": third["id"], "args": {}})
            assert st == 409 and out["gate"] == "steps", out
    r.step("a later step says Finish Start first (page and server)", locked)

    def start_and_fields():
        go(f"/s/{sid}/step/start")
        pg.click("button.primary:has-text('Approve this step')")
        nxt = plan[1]
        pg.wait_for_url(f"**/step/{nxt['id']}")
        if nxt["kind"] == "fields" and any(f.get("required") for f in nxt["fields"]):
            pg.click("button.primary:has-text('Approve this step')")
            pg.wait_for_selector("text=Fill in:")
            shot("07-needs-fields")
            away()
            r.fill(sid, nxt["id"])
            go(f"/s/{sid}/step/{nxt['id']}")
            shot("08-fields-filled", full=True)
            pg.click("button.primary:has-text('Approve this step')")
            pg.wait_for_url(f"**/step/{plan[2]['id']}")
    r.step("Start, then a field step that asks for its fields first", start_and_fields)

    mesh_step = next((s for s in plan if "mesh" in s["needs"]), None)
    pic_step = mesh_step or next((s for s in plan if s["kind"] == "pictures"), None)

    def make_pictures():
        away()
        r.walk_to(sid, pic_step["id"])
        go(f"/s/{sid}/step/{pic_step['id']}")
        shot("09-picture-step-empty")
        btn = pg.locator("button.primary").first
        btn.click()
        if "/do/" in pg.url:
            shot("10-action-form", full=True)
            pg.locator("button.primary").last.click()
        pg.wait_for_url("**/#/job/**")
        shot("11-job-running")
        pg.wait_for_selector("text=Finished", timeout=30000)
        shot("12-job-done")
        pg.click("text=Back to the step")
        pg.wait_for_selector("button.primary:has-text('Review pictures')")
        shot("13-step-with-pictures", full=True)
    r.step(f"make pictures from the {pic_step['label'] if pic_step else '?'} step", make_pictures)

    def hold_picture():
        go(f"/s/{sid}/step/{pic_step['id']}")
        pg.wait_for_selector(".thumb")
        hold(pg.locator(".thumb").first)
        shot("37-hold-picture")
        pg.click("#sheet button:has-text('Edit')")
        pg.wait_for_timeout(500)
        assert "#sheet" and pg.locator("#sheet").is_hidden(), "Edit sheet stayed open"
        assert f"/step/{pic_step['id']}" in pg.url, pg.url
    r.step("hold to edit: long-press a picture offers Edit to its step", hold_picture)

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
        go(f"/job/{last['id']}")
        # §7.13: the question waits until the run's pictures are judged —
        # the handover names what is still waiting, and no card is there.
        pg.wait_for_selector("text=waiting for your verdict")
        assert not pg.locator(".ask-card").count(), "asked before the pictures were judged"
        for s in r.subj(asid)["stills"]:
            if s.get("step") == pic_step["id"] and s["state"] == "pending":
                r.api(f"/subjects/{asid}/stills", {"path": s["path"], "state": "approved"})
        go(f"/job/{last['id']}")
        pg.wait_for_selector("text=every picture from this run has your verdict")
        pg.wait_for_selector(".ask-card:has-text('Did that work?')")
        pg.fill(".ask-card textarea", broken_note)
        shot("26-did-that-work", full=True)
        pg.click(".ask-card button.bad:has-text('broken')")
        pg.wait_for_selector("text=You said")
        assert not pg.locator(".ask-card").count(), "asked again after an answer"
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
        go(f"/job/{job['id']}")
        pg.wait_for_selector(".ask-card:has-text('Did that work?')")
        pg.wait_for_selector(".ask-card label.check:has-text('Mark the model too')")
        pg.locator(".ask-card label.check input[type=checkbox]").uncheck()
        shot("28-did-that-work-model-off", full=True)
        pg.click(".ask-card button.good:has-text('It worked')")
        pg.wait_for_selector("text=You said")
        about = job["ask_about"]
        marks = r.api("/status")[1]["marks"]
        assert marks["actions"][about["action"]]["state"] == "working", marks
        assert marks["workflows"][about["workflow"]]["state"] == "broken", marks  # the workflow keeps its old mark
    r.step("answering with Mark the model too off marks only the action", did_that_work_model_off)

    def needs_ok():
        go("/")
        pg.wait_for_selector(".attn-head")
        shot("14-home-needs-ok")
    r.step("home lists what needs your OK", needs_ok)

    def review():
        go(f"/s/{sid}/step/{pic_step['id']}")
        pg.click("button.primary:has-text('Review pictures')")
        pg.wait_for_url("**/pic?**")
        shot("15-picture")
        for _ in range(12):
            if "/pic?" not in pg.url:
                break
            if pg.locator(".viewer").count():
                pg.wait_for_timeout(800)
                shot("16-picture-3d")
            if pg.locator(".seg button.on").count() == 0 and pg.locator(".seg").count():
                pg.click(".seg button:has-text('Other')")
            before = pg.url
            pg.click("button.good:has-text('Approve')")
            # Approving deals in the next picture; after the last one the
            # queue says Done, once, and its button goes back to the step.
            # Wait for the move itself, not a fixed sleep: when the server
            # answered slowly, the sleep ran out first and the next click
            # landed on a screen that was about to be replaced — the button
            # detached mid-click and the click timed out (issue #325).
            try:
                pg.wait_for_url(lambda u: u != before, timeout=5000)
            except PlaywrightTimeoutError:
                pass  # no move (a refusal toast, say): the loop's own checks decide what happens next
            if pg.locator(".done-view").count():
                pg.click(".done-view a:has-text('Back to')")
                break
        pg.wait_for_url(f"**/step/{pic_step['id']}")
        if mesh_step:  # a mesh step wants the 3D model approved too; make it from the API if the page has not
            if pg.locator("button.primary:has-text('Approve this step')").count() == 0:
                away()
                r.make(sid, pic_step["id"])
                return
        pg.wait_for_selector("button.primary:has-text('Approve this step')")
        shot("17-step-ready")
        pg.click("button.primary:has-text('Approve this step')")
        pg.wait_for_timeout(600)
    r.step("approve each picture, then the step", review)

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
        go(f"/job/{job['id']}")
        pg.wait_for_selector(".sound-row audio")
        shot("54-sound-job")
        go(f"/s/sound-check/step/{sound_step}")
        pg.wait_for_selector(".sound-row audio")
        shot("55-sound-step", full=True)
        pg.click("button.primary:has-text('Review sounds'), button.primary:has-text('Review pictures')")
        pg.wait_for_url("**/pic?**")
        pg.wait_for_selector(".pic-screen audio")
        shot("56-sound-review")
        pg.click("button.good:has-text('Approve')")
        # The queue of one empties: it says Done, and its button goes back.
        pg.wait_for_selector(".done-view")
        pg.click(".done-view a:has-text('Back to')")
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
        go(f"/s/{vsid}/step/{var_step['id']}/pic?path={urllib.parse.quote(added)}")
        # The settings that were used expand from the provenance line.
        pg.wait_for_selector("details.prov > summary")
        pg.click("details.prov > summary")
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
        go(f"/s/{sid}/step/{prompt_step['id']}")
        shot("18-step-actions")
        # Adjust is a sheet over the step page now (§7.6): it opens from
        # the actions list and saves as she types — there is no Save button.
        pg.click("text=Adjust how pictures are made")
        pg.wait_for_selector("#sheet:not([hidden])")
        pg.fill("#sheet label.field:has-text('Describe what to make') textarea", "Longer legs, green hood.")
        pg.fill("#sheet label.field:has-text('What to avoid') textarea", "No cape.")
        pg.fill("#sheet label.field:has-text('Variation number') input", "42")
        # The lock's heading is a micro heading (uppercase by style), so
        # rendered text reads "STYLE LOCK": compare case-insensitively.
        assert "style lock" in pg.inner_text("#sheet").lower()
        for lora in r.api("/info")[1]["registry"]["loras"]:
            assert lora["name"] in pg.inner_text("#sheet"), "adjust panel lacks the lock's LoRA"
        shot("19-adjust", full=True)
        for _ in range(50):
            ov = r.subj(sid)["overrides"].get(prompt_step["id"]) or {}
            if (ov.get("settings") or {}).get("seed") == 42:
                break
            pg.wait_for_timeout(200)
        assert r.subj(sid)["overrides"][prompt_step["id"]]["settings"]["seed"] == 42
        pg.click("#sheet button.primary:has-text('Done')")
        pg.wait_for_selector("#sheet", state="hidden")
    if prompt_step:
        r.step("adjust sheet saves per-step settings as she types", adjust)

    def lore_upload():
        # A markdown file uploaded on the Lore type page becomes a lore subject: its text is
        # the lore, the original file is kept, it links to the subject with a declared relation,
        # and its tags show where a prompt is written. This sits here, not at the end, because
        # the tag chips need the prompt step still open: export walks every step to done.
        lore_dir = Path(tempfile.mkdtemp(prefix="dd-lore-"))
        lore_file = lore_dir / "fall.md"
        lore_file.write_text("# The Fall\n\nAsh covered the city, grey and still.", encoding="utf-8")
        go("/type/lore")
        pg.wait_for_selector("summary:has-text('Upload a markdown file')")
        pg.set_input_files("details:has(summary:has-text('Upload a markdown file')) input[type=file]", str(lore_file))
        pg.click("details:has(summary:has-text('Upload a markdown file')) button:has-text('Upload')")
        pg.wait_for_url("**/s/the-fall")
        pg.wait_for_selector("text=About")
        pg.locator("details.door[data-door='about'] > summary").click()
        view = pg.inner_text("#view")
        # A textarea's value is not in innerText, so read the lore field itself.
        lore_text = pg.locator("div.card:has(b:has-text('About')) textarea").nth(1).input_value()
        assert "Ash covered the city" in lore_text, lore_text
        assert "Original file" in view, view
        shot("48-lore-upload", full=True)
        # Tag suggestions (Q42): practice mode fakes them from the subject's own
        # words; nothing is saved until the ticked ones are added, and a word
        # can be changed first. Accept ash and grey (edited to "grey city").
        tags_card = pg.locator("div.card:has(b:has-text('Tags'))")
        pg.click("div.card:has(b:has-text('Tags')) button:has-text('Suggest tags')")
        pg.wait_for_selector("text=Suggested tags")
        sug_inputs = tags_card.locator("label.row input[type='text']")
        values = [sug_inputs.nth(i).input_value() for i in range(sug_inputs.count())]
        assert values == ["fall", "ash", "covered", "city", "grey", "still"], values
        assert r.api("/data/lore/the-fall/tags")[1]["tags"] == [], "asking saved tags"
        sug_boxes = tags_card.locator("label.row input[type='checkbox']")
        for i in range(sug_boxes.count()):
            if values[i] not in ("ash", "grey"):
                sug_boxes.nth(i).uncheck()
        sug_inputs.nth(values.index("grey")).fill("grey city")
        shot("50-tag-suggestions", full=True)
        pg.click("div.card:has(b:has-text('Tags')) button:has-text('Add the ticked tags')")
        pg.wait_for_timeout(600)
        pool = r.api("/data/lore/the-fall/tags")[1]
        assert [t["tag"] for t in pool["tags"]] == ["ash", "grey city"], pool
        pg.fill("div.card:has(b:has-text('Tags')) textarea", "ash\ngrey city")
        pg.click("div.card:has(b:has-text('Tags')) button:has-text('Save tags')")
        pg.wait_for_timeout(600)
        pool = r.api("/data/lore/the-fall/tags")[1]
        assert [t["tag"] for t in pool["tags"]] == ["ash", "grey city"], pool
        pg.locator("details.door[data-door='links'] > summary").click()
        form = pg.locator("details:has(> summary:has-text('Link to something'))")
        form.locator("summary").click()
        form.locator("select").nth(0).select_option(label="Describes")
        form.locator("select").nth(1).select_option(label=f"Test Subject ({deep})")
        form.locator("button:has-text('Connect')").click()
        pg.wait_for_timeout(600)
        graph = r.api("/data/lore/the-fall/graph")[1]
        assert ("describes", sid, "out") in [(n["rel"], n["id"], n["direction"]) for n in graph["neighbours"]], graph
        # The Text step approves with the notes empty: the lore text is the content.
        r.walk_to("the-fall", "text")
        go("/s/the-fall/step/text")
        pg.wait_for_selector("text=Approve this step")
        pg.click("button.primary:has-text('Approve this step')")
        pg.wait_for_timeout(600)
        # The lore subject is linked to the hero, so the save flags it:
        # the first tap turns the button into the warning (§7.3's confirm
        # rule) and the deliberate second tap finishes.
        if pg.locator("button.primary:has-text('approve anyway')").count():
            pg.click("button.primary:has-text('approve anyway')")
            pg.wait_for_timeout(600)
        rows = {s["id"]: s for s in r.subj("the-fall")["steps"]}
        assert rows["text"]["status"] == "done", rows["text"]
        if prompt_step:
            # The old adjust address lands on the step page with the
            # Adjust sheet summoned over it.
            go(f"/s/{sid}/step/{prompt_step['id']}/adjust")
            pg.wait_for_selector("#sheet b:has-text('Tags to use')")
            assert "ash" in pg.inner_text("#sheet")
            pg.click("#sheet button.chip:has-text('ash')")
            assert "ash" in pg.locator("#sheet label.field:has-text('Describe what to make') textarea").input_value()
            shot("49-lore-tags", full=True)
    r.step("lore: a markdown upload becomes a lore subject, links with a relation, tags show in adjust", lore_upload)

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
        go(f"/s/{asid}/step/{ask_step['id']}")
        pg.wait_for_selector(".standing-line")
        pg.evaluate("""async ([sid, step]) => { const jobs = await import('/js/jobs.js');
            await jobs.start('generate', sid, { count: 1 }, { step, ackSoft: true }); }""", [asid, ask_step["id"]])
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
        assert pg.locator("#sheet:has-text('Did that work?')").count() == 0, "a sheet asked over the step page"
        shot("28-ask-sheet")
        # On the job page, after its picture is judged, the question is there.
        for s in r.subj(asid)["stills"]:
            if s.get("step") == ask_step["id"] and s["state"] == "pending":
                r.api(f"/subjects/{asid}/stills", {"path": s["path"], "state": "approved"})
        go(f"/job/{job['id']}")
        pg.wait_for_selector(".ask-card:has-text('Did that work?')")
        # Answer for the action only: the workflow's Broken mark from
        # the did-that-work step is the Build page's fixture later, and
        # this step's claim is about the action's mark.
        pg.locator(".ask-card label.check input[type=checkbox]").uncheck()
        pg.click(".ask-card button.good:has-text('It worked')")
        pg.wait_for_selector("text=You said")
        key = f"{ask_type}/{ask_step['id']}/generate"
        assert r.api("/status")[1]["marks"]["actions"][key]["state"] == "working"
        state["working"] = (asid, ask_step)
    if ask_type:
        r.step("a run started from this phone asks on its job page, never in a sheet elsewhere", ask_sheet)

    step_note = "The hood should match the boots."

    def step_marks():
        msid, st = state.get("working") or (sid, prompt_step or pic_step)
        go(f"/s/{msid}/step/{st['id']}")
        pg.wait_for_selector(".standing-line")
        # Notes live folded at the bottom of the step page (§7.3).
        pg.click("summary:has-text('Notes on this step')")
        pg.fill(".step-notes textarea", step_note)
        pg.click(".step-notes button:has-text('Save the note')")
        pg.wait_for_selector(f".step-notes li:has-text('{step_note}')")
        shot("29-step-marks", full=True)
        # Marks have left the work list (§7.3): no mark chips ride the
        # action rows — but an action marked broken says so on its own
        # row, because that changes what she should do.
        assert pg.locator(".actions-list .chip").count() == 0, "mark chips still ride the step page's actions"
        typ = r.subj(msid)["subject"]["type"]
        href = pg.locator(".actions-list a.item").first.get_attribute("href")
        assert href and "/do/" in href, "the step page lists no runnable action"
        cmd = href.rsplit("/do/", 1)[1]
        key = f"{typ}/{st['id']}/{cmd}"
        st_code, out = r.api("/status", {"scope": "actions", "key": key, "state": "broken", "note": "E2E: checking the step page says so."})
        assert st_code == 200, out
        go(f"/s/{msid}/step/{st['id']}")
        pg.wait_for_selector(".standing-line")
        row = pg.locator(".actions-list .item", has_text="Broken")
        assert row.count() >= 1, "the broken action does not say so on its row"
        shot("35-step-broken", full=True)
        st_code, out = r.api("/status", {"scope": "actions", "key": key, "state": "untested"})
        assert st_code == 200, out
        assert step_note in (sim_root / "BUILD.md").read_text(encoding="utf-8")
    r.step("the step page lists its actions plainly — no mark chips, a broken action says so — and keeps notes", step_marks)

    def export():
        away()
        r.walk_to(sid, "export")
        r.api(f"/subjects/{sid}/mark", {"reason": plan[1]["id"]})
        go(f"/s/{sid}/step/export")
        pg.wait_for_selector(".banner.redo")
        shot("20-export-step", full=True)
        pg.click("button.primary:has-text('Send to the game')")
        pg.wait_for_selector("text=Something needs a redo")
        pg.check("label.check:has-text('Send anyway') input")
        pg.click("button.primary:has-text('Send to the game')")
        pg.wait_for_url("**/#/job/**")
        pg.wait_for_selector("text=Finished", timeout=30000)
        go(f"/s/{sid}")
        pg.wait_for_selector("text=Every step is done.")
        shot("21-all-done", full=True)
        assert (game_root / load_game(game_root).wip.relative_to(game_root) / "_sim" / "export" / deep / f"{sid}.json").is_file()
    r.step("Send to the game opens after every step; a redo can be sent anyway", export)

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
        go(f"/s/{gid}/step/{target['id']}")
        pg.wait_for_selector("#view h2, #view .card")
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
        pg.wait_for_function("() => document.getElementById('view').innerText.includes('slots')")
        shot("23-coverage-slots", full=True)
        go("/build")
        pg.wait_for_selector("text=setups marked working")
        heads = pg.locator(".build-sec h3").all_inner_texts()
        assert heads[0].lower().startswith("broken"), heads
        # The readiness line is the page's only count (§7.7.1, C3): no group
        # heading repeats a number.
        for hd in heads:
            assert not any(ch.isdigit() for ch in hd), hd
        if state.get("broken"):
            assert broken_note in pg.locator(".build-sec[data-sec=broken]").inner_text(), "Broken row lacks its note"
        # Unmarked setups are listed by name on the Build page, each row a
        # door to Verify — the one place marks are made. The list shows the
        # plan; it does not grow a second marking ritual (§7.7.2).
        unmarked = pg.locator(".build-sec[data-sec=unmarked]")
        if unmarked.count():
            assert unmarked.locator('a[href="#/verify"]').count() > 0, "unmarked setups are not listed as Verify doors"
        # The hardware split headings show only where a section mixes both
        # kinds; the Missing workflows section is all one kind, so it shows
        # none — the heading would only repeat over every row.
        groups = pg.locator(".build-sec[data-sec=missing] .build-group h4").all_inner_texts()
        assert groups == [], groups
        # One row per catalog workflow with no saved file yet. The expected set
        # is derived from the catalog here, not pinned as a count, so saving a
        # workflow (frames-2d and wan2.2-ti2v-5b were the last two, saved with
        # the M7 animation batch) updates this check by itself. An empty set
        # means the section is absent — a healthy area is silent (§7.7.3).
        from depthdriver import shared

        expected_missing = sorted(w["id"] for w in catalog.workflows()
                                  if not w.get("file")
                                  or not (shared("workflows") / w["file"]).is_file())
        missing = pg.locator(".build-sec[data-sec=missing] .build-group .item").count()
        assert missing == len(expected_missing), (missing, expected_missing)
        if expected_missing:
            labels = {w["id"]: w["label"] for w in catalog.workflows()}
            missing_text = pg.locator(".build-sec[data-sec=missing]").inner_text()
            for wid in expected_missing:
                title = re.split(r" \(|\. ", labels[wid])[0].strip()
                assert title in missing_text, (wid, missing_text)
        shot("24-build-list", full=True)
        # Marking happens on Verify, the one ritual: mark qwen-bf16 there,
        # and the mark lands in /status and rewrites BUILD.md.
        go("/verify")
        vrow = pg.locator(".verify-row[data-key='qwen-bf16']")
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
        go("/build?show=setups")
        pg.wait_for_selector("details.kind-row[data-kind='still']")
        still = pg.locator("details.kind-row[data-kind='still']")
        # Each kind is one fold; open it before reaching for a row inside,
        # and again after a redraw that may have rebuilt it.
        def open_fold(loc):
            loc.evaluate("el => { el.open = true; }")
        open_fold(still)
        # The pick is the checked radio in the kind's candidate list:
        # choosing zimage-turbo's radio makes it the game's pick, and the
        # fold's summary line names it.
        still.locator("[data-workflow='zimage-turbo'] input[type=radio]").click()
        pg.wait_for_function("() => document.querySelector(\"details.kind-row[data-kind='still'] summary\").textContent.includes('Z-Image Turbo')")
        assert r.api("/info")[1]["registry"]["picks"]["still"] == {"id": "zimage-turbo", "by": "game"}
        shot("37-model-picker-picked", full=True)
        lora_fold = pg.locator("details.kind-row[data-kind='loras']")
        assert lora_fold.count() == 1, "Setups page lacks the LoRA row"
        open_fold(lora_fold)
        assert "Takes a LoRA" in lora_fold.inner_text()
        for lora in r.api("/info")[1]["registry"]["loras"]:
            assert lora["name"] in lora_fold.inner_text(), "Setups page lacks the lock's LoRA"
        lora_fold.locator("input[type=text]").fill("e2e-added.safetensors")
        lora_fold.locator("input[type=number]").fill("0.6")
        lora_fold.locator("button:has-text('Add')").click()
        pg.wait_for_selector("text=e2e-added.safetensors")
        assert any(l["name"] == "e2e-added.safetensors" for l in r.api("/info")[1]["registry"]["loras"])
        # Remove the added LoRA by its own row's button: reaching for the
        # row waits out the redraw the add causes (the toast names the
        # LoRA before the list rebuilds, and the pre-add list's last
        # Remove belongs to another LoRA), and the fold's own text is the
        # wait's target, not a fixed pause.
        added_row = lora_fold.locator(".item", has_text="e2e-added.safetensors")
        added_row.locator("button:has-text('Remove')").click()
        pg.wait_for_function("""() => {
          const fold = document.querySelector('details.kind-row[data-kind="loras"]');
          return fold && !fold.textContent.includes('e2e-added.safetensors');
        }""")
        assert "e2e-added.safetensors" not in lora_fold.inner_text()
        shot("50-lora-card", full=True)
        pack_fold = pg.locator("details.kind-row[data-kind='style-pack']")
        assert pack_fold.count() == 1, "Setups page lacks the style pack row"
        open_fold(pack_fold)
        assert "Pixel art" in pack_fold.inner_text(), "Setups page lacks the shipped pixel-art pack"
        pack_fold.locator("label.cand:has-text('Pixel art') input[type=radio]").click()
        pg.wait_for_selector("text=Preview: crisp")
        assert r.api("/info")[1]["registry"]["pack"]["id"] == "pixel-art"
        # The pack's suggested setups say so in the kind's candidate list,
        # not only on the pack row.
        open_fold(still)
        assert "Suggested by" in still.locator("[data-workflow='qwen-int8']").inner_text()
        assert "preview-crisp" in pg.evaluate("document.body.className"), "picking a crisp pack did not set the preview class"
        shot("51-pack-card", full=True)
        open_fold(pack_fold)
        pack_fold.locator("label.cand:has-text('No pack') input[type=radio]").click()
        # The fold's summary names the pick, so it is the wait's target:
        # it reads "No pack" only once the clear has landed and redrawn.
        pg.wait_for_selector("details.kind-row[data-kind='style-pack'] summary:has-text('No pack')")
        assert r.api("/info")[1]["registry"]["pack"] is None
        assert "preview-crisp" not in pg.evaluate("document.body.className")
        go("/build?show=setups")  # same page: reloads, so the pick must survive a fresh /info
        pg.wait_for_selector("details.kind-row[data-kind='still'] summary:has-text('Z-Image Turbo')")
        go("/jobs")
        pg.wait_for_selector("text=Tell me when work finishes")
        shot("25-work-list")
    r.step("coverage: game slots; the Build page (list Broken first, mark a setup on Verify, pick on Model setups); work list", coverage)

    def recipe_door():
        # §7.7.4's "open the recipe" door (#497): the first missing recipe on
        # the Build list opens in its sheet, the sheet says there is none
        # yet, and creating it from the starter recipe takes the row off the
        # list and makes the read serve the new words. (Refusals — a save
        # the loader would not accept — are pinned by the unit tests; a
        # browser 400 would be recorded as a page problem here by design.)
        build = r.api("/build")[1]
        rows = [row for sec in build["sections"] for row in sec["rows"]
                if row.get("kind") == "recipe" and row.get("type") and row.get("step")]
        if not rows:
            return  # this game has every recipe it needs; nothing to open
        row = rows[0]
        go("/build")
        pg.wait_for_selector("text=setups marked working")
        fold = pg.locator('.build-sec[data-sec="recipes"] details.fold-row', has_text=row["label"]).first
        fold.locator("summary").click()
        fold.get_by_role("button", name="Open the recipe").click()
        sheet = pg.locator("#sheet")
        sheet.get_by_text("This step has no recipe yet.").wait_for()
        box = sheet.locator("textarea")
        box.fill(box.input_value().replace('prompt: ""', 'prompt: "One figure, front view, full body."'))
        sheet.get_by_role("button", name="Create the recipe").click()
        sheet.get_by_text("The words it fills the run form with").wait_for()
        assert "One figure, front view, full body." in sheet.inner_text()
        shot("52-recipe-sheet")
        sheet.get_by_role("button", name="Close").click()
        pg.wait_for_timeout(600)
        code, out = r.api(f"/recipes/{row['type']}/{row['step']}")
        assert code == 200 and out["recipe"]["exists"], out
        assert out["recipe"]["prompt"] == "One figure, front view, full body."
        build = r.api("/build")[1]
        left = [x for sec in build["sections"] for x in sec["rows"]
                if x.get("kind") == "recipe" and x.get("type") == row["type"] and x.get("step") == row["step"]]
        assert not left, left
    r.step("build: a missing recipe opens in its sheet and is created from the starter", recipe_door)

    def verify():
        before = r.api("/verify")[1]
        assert before["pending"], "nothing pending to verify"
        go("/verify")
        pg.wait_for_selector(f"text={before['checked']} of {before['total']} marked")
        assert pg.locator(".verify-row").count() == len(before["pending"]) + len(before["plan"])
        assert pg.locator(".verify-row button.good").count() == len(before["pending"])
        assert f"{before['checked']} of {before['total']} marked" in pg.inner_text("#view")
        shot("38-verify", full=True)
        pg.locator(".verify-row button.good").first.click()
        pg.wait_for_selector(f"text={before['checked'] + 1} of {before['total']} marked")
        after = r.api("/verify")[1]
        assert after["checked"] == before["checked"] + 1, (before, after)
        assert len(after["pending"]) == len(before["pending"]) - 1
        assert after["pending"][0]["key"] != before["pending"][0]["key"]
        assert r.api("/build")[1]["counts"]["working"] >= 1, "the Build list did not move"
        shot("39-verify-checked", full=True)
    r.step("verify: confirm one check, the count moves and the Build list updates", verify)

    def smoke_page():
        data = r.api("/smoke")[1]
        assert data["total"] > 0, "no smoke cases listed"
        assert data["covered"] == 0, "practice mode claims a real smoke run"
        go("/smoke")
        pg.wait_for_selector(".smoke-verdict")
        # The one-glance status stands at the very top (issue #581):
        # practice owes every case a run and no watcher ever runs
        # there, so the run reads Waiting.
        status = pg.locator(".smoke-status")
        assert status.get_attribute("data-status") == "waiting", \
            "the practice run does not read Waiting at the top of the page"
        assert "waiting" in status.inner_text().lower(), "the status word is not on show"
        # The fields beneath the bar start hidden; the bar is their tap
        # target (the browse helper below opens them on its way).
        assert pg.locator(".smoke-fields").is_hidden(), "the header fields start on show"
        assert pg.locator("button.smoke-bar").get_attribute("aria-expanded") == "false"
        # The landing is the review view, and only the review view
        # (issue #584): Everything else is not a band on it any more,
        # and with nothing run and nothing flagged no band stands at
        # all — the fresh page is the header alone, and no case row
        # stands on it. The population lives in the browse view,
        # behind a category selection in the header's fields.
        assert pg.locator('details.smoke-band[data-group="queue:rest"]').count() == 0, \
            "Everything else is still a band on the landing"
        assert pg.locator(".smoke-row").count() == 0, \
            "case rows stand on the fresh landing"
        # No mesh review has run here, so the reviewer reliability
        # readout (issue #800) stands nowhere: no reviewer line in
        # the header's counts, and no corroboration words on any face.
        assert data["reviewers"] == [], "practice mode claims a mesh review record"
        assert pg.locator(".smoke-reviewers-line").count() == 0, \
            "a reviewer reliability line stands with no reviews on record"
        smoke_browse_all(pg)
        pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]')
        # The browse view names itself and its selection in its head,
        # and the cases stand in it grouped by method — the workflow
        # kinds, then the actions — every case the selection selects.
        head = pg.locator(".smoke-browse-head")
        assert head.count() == 1, "the browse view has no head"
        assert "grouped by method" in head.inner_text().lower(), head.inner_text()
        rows = pg.locator(".smoke-row").count()
        assert rows >= data["total"], (rows, data["total"])
        pg.locator("details.verify-group").evaluate_all(
            "els => els.forEach(d => { d.open = true; })")
        # Badges render in capitals (the studio's badge style), so compare loosely.
        assert "not run yet" in pg.inner_text("#view").lower(), "practice smoke page does not show the not-run state"
        # Cases that share one ask sit in a comparison group: every still
        # case under one group, its shared ask shown once for all of them,
        # one grid cell and one full row per member. A case whose ask is
        # unique in its kind (the inpaint case) keeps a plain row.
        grp = pg.locator('details.smoke-group[data-group="kind:still/compare:1"]')
        assert grp.count() == 1, "the still cases are not in one comparison group"
        assert grp.evaluate("d => d.open"), "the first comparison group does not start open"
        cells = grp.locator(".compare-cell").count()
        members = grp.locator(".smoke-row").count()
        assert cells >= 2 and members == cells, (cells, members)
        assert grp.locator(".smoke-ask").count() == 1, "the group does not carry one shared ask block"
        assert grp.locator(".smoke-ask").inner_text().count("red glass potion bottle") == 1, \
            "the shared ask is not shown exactly once for the group"
        assert pg.locator('details.smoke-group[data-group="kind:edit/compare:1"]').count() == 1, \
            "the edit cases are not in one comparison group"
        assert pg.locator('details[data-group="kind:inpaint"] details.smoke-group').count() == 0, \
            "a case with a unique ask was grouped anyway"
        # The multi-reference cases state their purpose on the face
        # (issue #869): what the case proves stands under the face's
        # head, not behind the record fold, so a reviewer meets the
        # intent before the result. The two cases share one ask, so
        # they sit in one comparison group; each cell's face carries
        # its own case's purpose (the statements name their own model).
        mgrp = pg.locator('details.smoke-group[data-group="kind:multi-ref-still/compare:1"]')
        assert mgrp.count() == 1, "the multi-ref cases are not in one comparison group"
        mgrp.evaluate("d => { d.open = true; }")
        purposes = mgrp.locator(".compare-cell .smoke-purpose")
        assert purposes.count() == 2, "each multi-ref case's face carries its purpose"
        texts = purposes.all_inner_texts()
        assert any("Flux 2 Klein" in t and "genuinely steer" in t for t in texts), texts
        assert any("Krea 2 Turbo" in t and "genuinely steer" in t for t in texts), texts
        for i in range(2):
            el = purposes.nth(i)
            assert el.is_visible(), "a purpose is not on show on its case's face"
            on_face = el.evaluate(
                "el => { let n = el.parentElement; while (n) {"
                " if (n.tagName === 'DETAILS' && !n.classList.contains('smoke-group')) return false;"
                " n = n.parentElement; } return true; }")
            assert on_face, "a purpose hides behind a fold instead of standing on the face"
        # A group member is its cell: face, run facts and kept output,
        # and nothing else on show — the record and the notes sit
        # behind the member's own fold, inside the cell, and there are
        # no member rows under the grid anymore. Practice has no runs
        # and no notes, so there is no record to fold yet: the cell
        # carries no fold at all. (Notes reached and used inside an
        # expanded member are exercised in real mode, on a result.)
        assert grp.locator("details.smoke-member").count() == 0, \
            "a member with nothing on record carries a record fold"
        # No case here has a result (practice mode), so no row offers the
        # note/flag form: a note is written about a run, and the flag's
        # words ("the checks passed this, but it is wrong") would state
        # something untrue on a row where no check has run — the form
        # waits for a run (UX audit F1). The write/flag/count flow itself
        # is exercised in real mode, on a case with a run on record.
        assert pg.locator('.smoke-notes [data-field="note-new"]').count() == 0, \
            "a row with no result offers the note form"
        assert pg.locator('.smoke-notes button:text("Save the note")').count() == 0, \
            "a row with no result offers the note form's save button"
        shot("52-smoke", full=True)
        # The header is one accounting (issue #581): the verdict line's
        # numbers, the combined bar's segments and the category toggles
        # all count the same rows through the one partition — every case
        # in exactly one category, the counts summing to the total. The
        # old single-fill bar stays off the page (its two proportions
        # read as one scale and mapped to no decision — Vira had it
        # removed, 2026-12-08), and the overlapping Completed/Queued
        # chips are gone: Completed and Everything are select actions
        # over the categories now. Queued is not a chip either (issue
        # #604): after Vira's ruling that it "should just actually
        # show things that are waiting to be run", it stands in the
        # fields as a figure — the still-to-run subset of the
        # partition (Not run yet + Out of date), counted from the
        # same bucketing, never the watcher's wider owed set whose
        # failed re-runs made the old chip read the same number as
        # Failed. Every expectation below is derived from the API's
        # own rows, bucketed the way the page buckets them.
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
        reviewed = sum(1 for rw in all_rows if bucket(rw) in ("failed", "look")
                       and (rw.get("review") or rw.get("proof_failed")))
        still = counts["notrun"] + counts["stale"]
        if not eyes and not counts["failed"] and not still and not counts["cantrun"]:
            want_verdict = f"All clear — {counts['passed']} of {total} cases passing."
            if counts["skipped"]:
                want_verdict += f" {counts['skipped']} skipped."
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
            want_verdict = "Not proven yet — " + " · ".join(parts) + "."
        want_verdict += " Practice — nothing here ran on a PC."
        verdict = pg.locator(".smoke-verdict").inner_text()
        assert verdict == want_verdict, (verdict, want_verdict)
        assert pg.locator(".bar").count() == 0, "a single-fill bar is encoding the header counts again"
        assert pg.locator(".aggbar").count() == 1, "the combined bar is missing from the header"
        # The bar shows the whole partition: one segment per standing
        # category, in the categories' order, widths summing to the
        # whole track — the not-run-yet share included.
        seg_want = [(cls, counts[k]) for cls, k in
                    (("seg-ok", "passed"), ("seg-fail", "failed"), ("seg-warn", "look"),
                     ("seg-stale", "stale"), ("seg-run", "notrun"), ("seg-skip", "skipped"),
                     ("seg-cant", "cantrun")) if counts[k] > 0]
        segs = pg.locator(".aggbar > div").all()
        assert [s.get_attribute("class") for s in segs] == [cls for cls, _ in seg_want], \
            "the bar's segments are not the partition in order"
        widths = [float((s.get_attribute("style") or "width: 0%").split(":")[1].strip().rstrip("%;"))
                  for s in segs]
        assert all(abs(w - 100.0 * n / total) < 0.6 for w, (_, n) in zip(widths, seg_want)), widths
        assert abs(sum(widths) - 100.0) < 0.6, f"the bar does not account for every case: {widths}"
        # The fields stand open by now (the browse above opened them):
        # the toggles carry the partition's counts, the two actions
        # carry their sets' sizes, and the Queued figure reads the
        # still-to-run subset — here the whole set, while Failed
        # reads 0: the figure is not the failed set wearing a second
        # name, and Failed does not absorb it (issue #604).
        chips = pg.inner_text(".smoke-filters")
        for word, k in (("Passed", "passed"), ("Failed", "failed"), ("Needs a look", "look"),
                        ("Out of date", "stale"), ("Not run yet", "notrun"),
                        ("Skipped", "skipped"), ("Can't run", "cantrun")):
            assert f"{word} · {counts[k]}" in chips, f"the {word} toggle does not carry its count"
        completed_n = sum(counts[k] for k in ("passed", "failed", "look", "stale"))
        assert f"Completed · {completed_n}" in chips, "the Completed action does not count its set"
        assert f"Everything · {total}" in chips, "the Everything action does not count the whole set"
        assert f"Queued · {still}" in chips, "the Queued figure does not read the still-to-run subset"
        assert pg.locator(".smoke-queued").count() == 1, "the Queued figure is missing or doubled"
        assert pg.locator(".smoke-filters button", has_text="Queued").count() == 0, \
            "Queued is a toggle again — it is a figure, not a category"
        shot("52c-smoke-filters", full=True)
        # The toggles drive what is listed: back on the landing first
        # (a tap there selects the one category), Failed alone shows
        # none of practice's cases and says so; adding Not run yet
        # brings the groups back; the Completed action selects the
        # result categories (empty here); Everything selects all; and
        # the Review queue button returns to the landing. (Left
        # browsing everything at the end: the selection is a page
        # state, and the steps after this one read the full page.)
        pg.locator(".smoke-filters button", has_text="Review queue").click()
        pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]',
                             state="detached")
        pg.locator(".smoke-filters button", has_text="Failed").click()
        pg.wait_for_selector("text=No cases match this filter.")
        assert pg.locator("details.verify-group[data-group^='kind:']").count() == 0, \
            "the Failed toggle left case groups on the page"
        pg.locator(".smoke-filters button", has_text="Not run yet").click()
        pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]')
        pg.locator(".smoke-filters button", has_text="Completed").click()
        pg.wait_for_selector("text=No cases match this filter.")
        smoke_browse_all(pg)
        pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]')
        pg.locator(".smoke-filters button", has_text="Review queue").click()
        pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]',
                             state="detached")
        smoke_browse_all(pg)
        pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]')
        go("/build?show=setups")
        pg.wait_for_selector("text=This PC:")
        # Every kind is one fold; open them all, as a person checking the
        # states would, before reading the page's text.
        pg.locator("#view details.kind-row").evaluate_all("els => els.forEach(d => { d.open = true; })")
        picker_text = pg.inner_text("#view").lower()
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
    r.step("smoke: the page lists every case with its state; practice shows none run", smoke_page)

    def smoke_resolve():
        # A flagged note is closed out from the page: mark it done with an
        # account of what was done, and it leaves the outstanding count
        # while staying on the entry with its resolution showing. The flag
        # is left through the API (the same store the page writes), so the
        # step stands on its own; the resolving itself is done in the page.
        data = r.api("/smoke")[1]
        before = data["flagged"]
        case = next(row["case"] for row in data["workflows"] if row.get("case"))
        st, out = r.api("/smoke/notes", {"case": case, "flagged": True,
                                         "text": "A flag left by the resolve step, to be marked done."})
        assert st == 200, out
        go("/smoke")
        pg.wait_for_selector(".smoke-verdict")
        # The flagged case stands in the review queue's first band, open
        # on landing; its notes live behind its record fold: open the
        # row's folds — its own and the ones around it — so the note is
        # on show, as it is for a person who has expanded the case to
        # read it.
        pg.locator(f'[data-case="{case}"]').evaluate("""el => {
          el.querySelectorAll("details").forEach(d => { d.open = true; });
          let d = el.closest("details");
          while (d) { d.open = true; d = d.parentElement.closest("details"); }
        }""")
        pg.wait_for_selector("text=A flag left by the resolve step, to be marked done.")
        # The page redraws itself every few seconds (the live beat), and
        # each redraw rebuilds every row: a click sequence spread over
        # several round trips keeps landing on elements the last redraw
        # threw away — the click runs, on a detached line, and nothing
        # shows. So the exchange — find this note's own line among the
        # row's notes (a row can carry more than one note), open its
        # form, write the account, confirm — runs as one script
        # in a single turn, which no redraw can cut into. The API poll
        # is the arbiter, and the whole exchange retries if it missed.
        words = "Looked again at game size: the pose reads fine — answered, not a fault."
        script = """(words) => {
          const row = [...document.querySelectorAll(".smoke-row")]
            .find((r) => r.textContent.includes("A flag left by the resolve step"));
          if (!row) return "no row";
          const group = row.closest("details");
          if (group && !group.open) group.open = true;
          row.querySelectorAll("details").forEach(d => { d.open = true; });
          row.scrollIntoView();
          const li = [...row.querySelectorAll("ul.notes > li")]
            .find((n) => n.textContent.includes("A flag left by the resolve step"));
          if (!li) return "no note line";
          const open = [...li.querySelectorAll("button")]
            .find((b) => b.textContent === "Mark done");
          if (!open) return "no Mark done button";
          open.click();
          const box = li.querySelector("textarea");
          if (!box) return "the form did not open";
          box.value = words;
          const confirm = [...li.querySelectorAll("button")]
            .find((b) => b.textContent === "Mark it done");
          if (!confirm) return "no confirm button";
          confirm.click();
          return "clicked";
        }"""
        for attempt in range(3):
            landed = pg.evaluate(script, words)
            for _ in range(20):
                data = r.api("/smoke")[1]
                if data["flagged"] == before:
                    break
                pg.wait_for_timeout(500)
            if data["flagged"] == before:
                break
            if attempt == 2:
                raise AssertionError(f"the resolve never landed (last try: {landed})")
            pg.wait_for_selector("text=A flag left by the resolve step, to be marked done.")
        pg.wait_for_selector("text=Addressed: Looked again at game size")
        data = r.api("/smoke")[1]
        assert data["flagged"] == before, \
            f"the resolved flag still counts as outstanding ({before} -> {data['flagged']})"
        assert "a flag left by the resolve step, to be marked done." in pg.inner_text("#view").lower(), \
            "the resolved note vanished instead of staying as history"
        shot("52c-smoke-resolved", full=True)
    r.step("smoke resolve: a flag marked done leaves the count and keeps its resolution", smoke_resolve)

    def live_updates():
        # The pages keep themselves up to date while open (live.js): a change
        # made somewhere else — here, through the API, standing in for the
        # watcher or another window — shows up without a reload, and nothing
        # the person is doing on the page is disturbed by the update.
        data = r.api("/smoke")[1]
        case = next(row["case"] for row in data["workflows"] if row.get("case"))
        go("/smoke")
        pg.wait_for_selector(".smoke-verdict")
        # The categories this step reads live in the browse view,
        # behind a category selection in the fields.
        smoke_browse_all(pg)
        pg.wait_for_selector("details.verify-group")
        pg.evaluate("window.__liveMark = 1")
        # The cases sit in collapsible categories by what they test, and
        # every fold heading wears the studio's chevron.
        cats = pg.locator("details.verify-group[data-group]")
        assert cats.count() >= 3, "the smoke cases are not grouped into categories"
        assert pg.locator('details.verify-group[data-group^="kind:"]').count() >= 1, \
            "no workflow-kind category on the smoke page"
        chev = pg.evaluate("getComputedStyle(document.querySelector('details.verify-group > summary'), '::after').borderRightWidth")
        assert chev == "2px", f"fold headings wear no chevron (border {chev})"
        # A category opened by hand must still be open after the update lands.
        actions = pg.locator('details.verify-group[data-group="actions"]')
        if not actions.evaluate("d => d.open"):
            actions.locator("summary").click()
        assert actions.evaluate("d => d.open"), "the Studio actions category would not open"
        # The same for a comparison group opened by hand inside its category.
        edit_cat = pg.locator('details.verify-group[data-group="kind:edit"]')
        if not edit_cat.evaluate("d => d.open"):
            edit_cat.locator(":scope > summary").click()
        grp = pg.locator('details.smoke-group[data-group="kind:edit/compare:1"]')
        if not grp.evaluate("d => d.open"):
            grp.locator(":scope > summary").click()
        assert grp.evaluate("d => d.open"), "the edit comparison group would not open"
        # The note about to arrive lands on the first workflow case; if
        # that case sits in a comparison group, its notes live behind
        # the member's own fold — open the row's folds (its own and the
        # ones around it) so the arriving note is on show when the
        # update lands, the way a person reading that case has it.
        pg.locator(f'[data-case="{case}"]').evaluate("""el => {
          el.querySelectorAll("details").forEach(d => { d.open = true; });
          let d = el.closest("details");
          while (d) { d.open = true; d = d.parentElement.closest("details"); }
        }""")
        st, out = r.api("/smoke/notes", {"case": case, "text": "A note from another window, arriving on its own.", "flagged": True})
        assert st == 200, out
        # Attached, not visible: the arriving note gives the case a
        # record where it had none, and the new fold starts shut — the
        # update has landed when the words are on the page, and the
        # fold-opening below puts them on show.
        pg.wait_for_selector("text=A note from another window, arriving on its own.", state="attached", timeout=20000)
        assert pg.evaluate("window.__liveMark") == 1, "the page reloaded instead of updating in place"
        assert actions.evaluate("d => d.open"), "the update closed a fold the person had opened"
        assert grp.evaluate("d => d.open"), "the update closed a comparison group the person had opened"
        # Words half-typed no longer hold an update back — and are never
        # redrawn over either: a note open in its editor reopens across
        # the redraw with the edited words, focus and caret intact, and
        # typing carries on through the refresh. (The new-note box's own
        # draft rides the same machinery and is exercised in real mode:
        # since the F1 fix a practice row has no result and so carries
        # no new-note box — the editor is the draft surface here.)
        row = pg.locator(f'[data-case="{case}"]')
        row.evaluate("el => { el.querySelectorAll('details').forEach(d => { d.open = true; }); let d = el.closest('details'); while (d) { d.open = true; d = d.parentElement.closest('details'); } }")
        row.locator("li button", has_text="Edit").first.click()
        ebox = row.locator('[data-field="note-edit"]')
        ebox.evaluate("el => { el.focus(); el.setSelectionRange(el.value.length, el.value.length); }")
        pg.keyboard.type(" — edited while updates land")
        st, out = r.api("/smoke/notes", {"case": case, "text": "A third note, posted while a note was being edited.", "flagged": False})
        assert st == 200, out
        pg.wait_for_selector("text=A third note, posted while a note was being edited.", timeout=20000)
        assert ebox.input_value().endswith(" — edited while updates land"), \
            "an update overwrote words being edited in a note"
        assert ebox.evaluate("el => document.activeElement === el"), "the update stole focus from the note editor"
        row.locator("button", has_text="Cancel").click()
        shot("54-smoke-live", full=True)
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
        pg.wait_for_selector(f"text={before['checked'] + 1} of {before['total']} marked", timeout=20000)
        assert pg.evaluate("window.__liveMark") == 1, "the Verify page reloaded instead of updating in place"
    r.step("live updates: pages show changes from elsewhere on their own, drafts and folds untouched", live_updates)

    def bench_page():
        # The Benchmarks page in practice mode shows the canned practice
        # batch as the comparison table (§7.10) — its provenance line
        # says the batch is made up — and the Run sheet offers the
        # benchmarkable setups; running one is refused in plain words,
        # since practice mode has no real ComfyUI behind it. Fit
        # verdicts are not on this page: fit lives on Model setups.
        go("/bench")
        pg.wait_for_selector(".bench-table")
        text = pg.inner_text("#view")
        assert "made up to show the page" in text, "the practice provenance never showed"
        assert "100%" in text, "the practice batch's accuracy never showed"
        assert "named a Working candidate" in text, "the mark candidate never showed"
        assert "fits the" not in text, "a fit verdict leaked onto Benchmarks"
        pg.get_by_role("button", name="Run a batch").click()
        pg.wait_for_selector("#sheet:has-text('Run a batch')")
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
        pg.wait_for_selector("text=Practice graphics card")
        text = pg.inner_text("#view")
        assert "smaller than every profile" in text, "the below-every-profile words never showed"
        assert "License check needed" in text, "no setup carries its license flag"
        shot("57-hardware", full=True)
        pg.get_by_role("button", name="Build a new profile").click()
        pg.wait_for_selector("#sheet:has-text('Build a hardware profile')")
        pg.get_by_placeholder("6 GB GPU (mine)").fill("5 GB GPU (mine)")
        pg.get_by_placeholder("6gb").fill("5gb")
        pg.locator("#sheet input[type='number']").nth(1).fill("16")
        first_kind = pg.locator("#sheet .hw-form-kind").first
        first_kind.locator("select").select_option("klein-base-4b")
        first_kind.locator("input[type='text']").fill("The smallest measured picture setup.")
        pg.get_by_role("button", name="Save this profile").click()
        pg.wait_for_selector(".card:has-text('Made here')")
        card = pg.locator(".card", has_text="Made here")
        assert "5 gb gpu (mine)" in card.inner_text().lower(), "the made profile never showed"
        assert "Untested" in card.inner_text(), "the made profile does not say it is untested"
        shot("58-hardware-profile", full=True)
        card.get_by_role("button", name="Use this profile").click()
        pg.wait_for_selector(".card:has-text('Made here'):has-text('In use')")
        row = pg.locator(".hw-setup", has_text="Picture from a description (Krea 2 Turbo)")
        row.locator("input[type='checkbox']").check()
        pg.get_by_role("button", name=re.compile(r"^Download \d+ setups?$")).click()
        pg.wait_for_selector("#sheet:has-text('License check first')")
        sheet_text = pg.inner_text("#sheet")
        assert "never accepts a license for you" in sheet_text, "the license sheet does not say who accepts"
        assert "Krea" in sheet_text, "the Krea license is not named on the sheet"
        shot("59-hardware-license")
        boxes = pg.locator("#sheet input[type='checkbox']")
        for i in range(boxes.count()):
            boxes.nth(i).check()
        pg.locator("#sheet").get_by_role("button", name="Download").click()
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
        go(f"/job/{job['id']}")
        pg.wait_for_selector("text=Finished")
        shot("42-wired-mesh")
    r.step("wired actions: the five no longer say Not set up yet on Verify; mesh runs end to end", wired_actions)

    def feedback():
        step_id, step_label = plan[1]["id"], plan[1]["label"]
        go(f"/s/{sid}/step/{step_id}")
        pg.wait_for_selector("#view .card")
        assert pg.is_visible("#feedback-btn"), "header report button missing"
        pg.click("#feedback-btn")
        pg.wait_for_selector("#sheet:has-text(\"Tell us what's wrong\")")
        assert f"Test Subject › {step_label}" in pg.inner_text("#sheet"), "sheet location line is not this subject and step"
        shot("40-feedback-sheet")
        pg.click("#sheet button:has-text('Bug')")
        pg.fill("#sheet textarea", "the picker shows the wrong fit word")
        pg.click("#sheet button:has-text('Send the report')")
        pg.wait_for_selector("#sheet:has-text('Report saved')")
        assert r.api("/verify")[1]["new_reports"] == 1, "Verify screen did not count the new report"
        pg.click("#sheet a:has-text('See your reports')")
        pg.wait_for_selector("text=1 report")
        assert "the picker shows the wrong fit word" in pg.inner_text("#view")
        assert f"Test Subject › {step_label}" in pg.inner_text("#view"), "list location line is not this subject and step"
        assert "New" in pg.inner_text("#view")
        shot("41-feedback-list", full=True)
        pg.click("button:has-text('Mark seen')")
        pg.wait_for_selector("text=Seen")
        out = r.api("/feedback")[1]
        assert out["new"] == 0 and out["reports"][0]["state"] == "seen", out
        assert out["reports"][0]["where"] == f"Test Subject › {step_label}", out["reports"][0]
        assert r.api("/verify")[1]["new_reports"] == 0, "Verify count did not drop after marking seen"
        go("/verify")
        pg.wait_for_selector("text=No new reports")
    r.step("feedback: header sheet files a gap with the right location, list shows it, mark seen sticks", feedback)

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
        go(f"/s/{msid}/step/{pic_step['id']}/pic?path={urllib.parse.quote(pic, safe='')}")
        pg.wait_for_selector("button:has-text('The checker missed this')")
        shot("43-miss-button")
        # The generation's result shows the seed it was made with, so it can be reused by hand.
        seed = pics[0]["seed"]
        assert isinstance(seed, int), pics[0]
        pg.click("details.prov > summary")
        view = pg.inner_text("#view")
        assert "Variation number" in view and str(seed) in view, view
        pg.click("button:has-text('The checker missed this')")
        pg.wait_for_selector("#sheet:has-text('The checker missed this')")
        assert "Exactly one subject" in pg.inner_text("#sheet"), "sheet did not offer the checklist traits in plain words"
        assert "one_thing" not in pg.inner_text("#sheet"), "sheet still shows a raw checklist id"
        pg.click("#sheet button:has-text('Exactly one subject')")
        pg.fill("#sheet textarea", "the arms are bent, not straight out")
        shot("44-miss-sheet", full=True)
        pg.click("#sheet button:has-text('Flag the miss')")
        pg.wait_for_selector("#sheet:has-text('Miss flagged')")
        pg.click("#sheet a:has-text('See your reports')")
        pg.wait_for_selector("text=Checker misses by trait")
        view = pg.inner_text("#view")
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
        go(f"/job/{job['id']}")
        pg.wait_for_selector("text=waiting for your verdict")
        assert not pg.locator(".ask-card").count(), "asked before the picture was judged"
        # The picture screen offers the miss; the sheet it opens lists
        # the checklist traits in plain words (the screen's own check
        # card names only the traits that failed, by design).
        go(f"/s/{asid}/step/{pic_step['id']}/pic?path={urllib.parse.quote(pic, safe='')}")
        pg.wait_for_selector("button:has-text('The checker missed this')")
        shot("46-ask-miss-sheet", full=True)
        pg.click("button:has-text('The checker missed this')")
        pg.wait_for_selector("#sheet:has-text('The checker missed this')")
        assert "Exactly one subject" in pg.inner_text("#sheet"), "the miss sheet did not offer the checklist traits in plain words"
        assert "one_thing" not in pg.inner_text("#sheet"), "the miss sheet still shows a raw checklist id"
        pg.click("#sheet button:has-text('Exactly one subject')")
        pg.fill("#sheet textarea", "the arms are bent, not straight out")
        pg.click("#sheet button:has-text('Flag the miss')")
        pg.wait_for_selector("#sheet:has-text('Miss flagged')")
        pg.click("#sheet a:has-text('See your reports')")
        pg.wait_for_selector("text=Checker misses by trait")
        view = pg.inner_text("#view")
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
        go(f"/job/{job['id']}")
        pg.wait_for_selector(".ask-card:has-text('Did that work?')")
    r.step("did that work: the review job's picture and traits live on the picture screen; the job asks after it is judged", ask_miss)

    def steps_editor():
        # The "Change the steps" editor on a subject of its own: previews switch
        # on, a step switches off and back on, and the step list follows.
        esid = "steps-editor"
        st, out = r.api("/subjects", {"type": deep, "name": "Steps Editor", "id": esid})
        assert st == 200, out
        go(f"/s/{esid}")
        pg.wait_for_selector("summary:has-text('Change the steps')")
        # The previews switch saves, and the page redraws itself with the
        # switch on; a person waits for that redraw before tapping on. The
        # click checks the box at once, so waiting for ":checked" alone would
        # pass on the page that is about to be replaced, and the taps after it
        # would race the redraw (#788). Wait for the rebuilt page instead:
        # its content node is a new one, and the switch reads on in it.
        before = pg.evaluate_handle("document.querySelector('#view').firstElementChild")
        pg.click("label.check:has-text('Step previews')")
        pg.wait_for_function("""(old) => {
          const view = document.querySelector('#view');
          if (!view || !view.firstElementChild || view.firstElementChild === old) return false;
          const label = [...view.querySelectorAll('label.check')].find((l) => l.textContent.includes('Step previews'));
          const box = label && label.querySelector('input');
          return !!box && box.checked;
        }""", arg=before)
        assert r.subj(esid)["chain_info"]["preview"], "the preview switch did not stick"
        pg.click("summary:has-text('Change the steps')")
        pg.locator(".step-edit").first.locator("summary:has-text('More')").click()
        pg.wait_for_selector(".step-edit button:has-text('Switch off')")
        pg.locator(".step-edit").first.locator("button:has-text('Switch off')").click()
        pg.wait_for_selector(".step-row:has-text('Switched off on this subject')")
        shot("48-steps-editor", full=True)
        pg.click("summary:has-text('Change the steps')")
        pg.locator(".step-edit").first.locator("summary:has-text('More')").click()
        pg.wait_for_selector(".step-edit button:has-text('Switch on')")
        pg.locator(".step-edit").first.locator("button:has-text('Switch on')").click()
        pg.wait_for_function("() => ![...document.querySelectorAll('.step-row')].some((e) => e.innerText.includes('Switched off'))")
        assert r.subj(esid)["chain_info"]["edits"] == [], "switching back on did not clear the change"
    r.step("steps editor: previews switch on; a step switches off and back on", steps_editor)

    def every_type():
        for i, t in enumerate(types):
            st, out = r.api("/subjects", {"type": t, "name": f"Look {t}", "id": f"look-{t}"})
            assert st == 200, out
            go(f"/s/look-{t}")
            pg.wait_for_selector("text=Step 1 of")
            assert pg.locator(".step-row").count() == len(steps[t]), t
            shot(f"30-{i:02d}-{t}-steps", full=True)
            r.make(f"look-{t}", "start")
            first = steps[t][1]
            go(f"/s/look-{t}/step/{first['id']}")
            pg.wait_for_selector("#view .card")
            check(f"30-{i:02d}-{t}-{first['id']}")
    r.step(f"every type ({len(types)}): steps page and first step read plainly", every_type)

    def scenario_route():
        # Only games that carry a scenario can walk this; other games skip it
        # (the starter has none yet, by design — the shipped catalog is empty).
        st, out = r.api("/scenarios")
        assert st == 200, out
        if not out["scenarios"]:
            return
        scid = out["scenarios"][0]["id"]
        st, found = r.api(f"/scenarios/find?q={urllib.parse.quote('a hero with a coin')}")
        assert st == 200 and [m["scenario"]["id"] for m in found["matches"]] == [scid], found
        go("/scenarios")
        pg.wait_for_selector("text=Start from a scenario")
        pg.fill("input[placeholder='What do you want to make?']", "a hero with a coin")
        pg.wait_for_selector("text=A hero who carries a coin")
        pg.wait_for_selector("text=You have this")
        shot("49-scenario-card", full=True)
        pg.fill("input[placeholder='Name for the first one']", "Routed Hero")
        pg.click("button:has-text('Use this')")
        pg.wait_for_selector("text=Use this route?")
        shot("50-scenario-preview", full=True)
        pg.locator("#sheet button:has-text('Use this')").click()
        pg.wait_for_url("**/s/routed-hero")
        made = r.subj("routed-hero")["subject"]
        assert made["scenario"] == f"{scid}@1.0.0", made.get("scenario")
        assert any(l["rel"] == "carries" for l in made["links"]), made["links"]
    r.step("scenario: find, route card, preview sheet, apply stamps and links the subjects", scenario_route)
    ctx.close()
    return r


def pin_scenario(p, browser, game: Path, shots: Path, tag: str) -> Run:
    server, base = start(game, pin="2468")
    r = Run(base, shots, tag)
    ctx = browser.new_context(**p.devices["Pixel 7"])
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: r.errs.append("pageerror: " + str(e)))

    def pin():
        pg.goto(base + "/")
        pg.wait_for_selector("text=Enter the studio PIN")
        pg.screenshot(path=str(shots / "40-pin.png"))
        pg.fill("input[type=password]", "1111")
        pg.click("button:has-text('Open the studio')")
        pg.wait_for_selector("text=That PIN is not right")
        pg.fill("input[type=password]", "2468")
        pg.click("button:has-text('Open the studio')")
        pg.wait_for_selector("a.start-row")
        pg.screenshot(path=str(shots / "41-after-pin.png"))
    r.step("PIN: asked once, wrong PIN refused, right PIN opens the studio", pin)
    ctx.close()
    server.shutdown()
    server.server_close()
    return r


def name_scenario(p, browser, game: Path, shots: Path, tag: str) -> Run:
    """Issue #577: with no [me] name in the host file, the first thing a
    person records asks for a name in a sheet. Saving writes the host file
    (through the shared writer) and the name lands on the record; the next
    record does not ask again. Dismissing goes ahead unnamed — the record
    says "no name" — and is not asked again that session either."""
    tmp = Path(tempfile.mkdtemp(prefix="dd-e2e-name-"))
    saved_env = os.environ.get("DD_HOST_FILE")
    merged: Run | None = None
    try:
        for label, host_file, save_name in (("saved", tmp / "host-a.toml", True),
                                            ("dismissed", tmp / "host-b.toml", False)):
            os.environ["DD_HOST_FILE"] = str(host_file)
            server, base = start(game)
            r = Run(base, shots, f"{tag} {label}")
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
                pg.goto(base + "/#" + h)
                pg.wait_for_timeout(450)

            def save_step_note(text: str) -> None:
                go(f"/s/{sid}/step/{step}")
                pg.wait_for_selector(".standing-line")
                if not pg.locator(".step-notes textarea").is_visible():
                    pg.click("summary:has-text('Notes on this step')")
                pg.fill(".step-notes textarea", text)
                pg.click(".step-notes button:has-text('Save the note')")

            def flow() -> None:
                assert r.api("/info")[1]["me"] is None
                save_step_note(first)
                pg.wait_for_selector("#sheet:not([hidden])")
                assert "What name goes on this?" in pg.inner_text("#sheet"), pg.inner_text("#sheet")
                pg.screenshot(path=str(shots / f"60-name-prompt-{label}.png"))
                if save_name:
                    pg.fill("#sheet input", "Vira")
                    pg.click("#sheet button:has-text('Save my name')")
                else:
                    pg.click("#sheet button:has-text('Not now')")
                pg.wait_for_selector(f".step-notes li:has-text('{first}')")
                item = pg.inner_text(f".step-notes li:has-text('{first}')")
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
                pg.wait_for_selector(f".step-notes li:has-text('{second}')")
                assert pg.locator("#sheet:not([hidden])").count() == 0, "the name sheet came back"
                pg.screenshot(path=str(shots / f"61-name-{label}.png"), full_page=True)

            r.step(f"name {'saved at the first record' if save_name else 'dismissed: the record says no name'}", flow)
            ctx.close()
            server.shutdown()
            server.server_close()
            if merged is None:
                merged = r
            else:
                merged.passed += r.passed
                merged.fails += r.fails
                merged.errs += r.errs
    finally:
        if saved_env is None:
            os.environ.pop("DD_HOST_FILE", None)
        else:
            os.environ["DD_HOST_FILE"] = saved_env
        shutil.rmtree(tmp, ignore_errors=True)
    assert merged is not None
    return merged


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


def smoke_browse_all(page) -> None:
    """Stand the Smoke page's browse view up: the categories
    live in the header's fields, behind a tap on the bar, and the
    Everything action selects them all (issue #581). Idempotent — a
    page a previous step already left browsing everything is left as
    it stands (the action deselects when its set already stands)."""
    everything = page.locator(".smoke-filters button", has_text="Everything")
    if "on" in (everything.get_attribute("class") or ""):
        return
    if page.locator(".smoke-fields").is_hidden():
        page.locator("button.smoke-bar").click()
    everything.click()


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


def real_mode_scenario(p, browser, game: Path, shots: Path, tag: str) -> Run:
    """The practice banner belongs to practice mode only. In real mode the
    server says simulated: false and the banner must not paint — its own
    display:flex rule once overrode the hidden attribute, so it showed on
    every page of a real studio (issue #173). The practice run above asserts
    the other side: the banner IS visible there."""
    seed_dir = Path(tempfile.mkdtemp(prefix="dd-e2e-smoke-"))
    os.environ["DD_SMOKE_FILE"] = str(_seed_smoke_ledger(seed_dir))
    server, base = start(game, simulate=False)
    r = Run(base, shots, tag)
    ctx = browser.new_context(**p.devices["Pixel 7"])
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: r.errs.append("pageerror: " + str(e)))

    def real_home():
        info = r.api("/info")[1]
        assert info["simulated"] is False, "real-mode server reports simulated"
        pg.goto(base + "/")
        pg.wait_for_selector("a.start-row")
        pg.wait_for_timeout(400)
        assert pg.is_hidden("#sim-banner"), "practice banner visible in real mode"
        display = pg.evaluate("getComputedStyle(document.getElementById('sim-banner')).display")
        assert display == "none", f"banner computed display is {display!r}, not 'none'"
        assert_tabs_one_row(pg)
        pg.screenshot(path=str(shots / "42-real-home.png"))
    r.step("real mode: home loads, the practice banner stays hidden, the tabs share one row", real_home)

    def smoke_vl_review():
        # The VL review follow-up on the page, in real mode (practice mode
        # serves no machine ledger, so this belongs here): a seeded ledger
        # entry whose run carries a failed review shows the review's badge
        # on the row, the fold with its three answers and its explanation,
        # and the payload counts the review's flag apart from a person's.
        # The ledger is this step's own temp file, named through the env
        # the backend reads per request; the machine's real ledger is
        # never touched, and the env is put back whatever happens.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        case_id = "workflow:klein-base-4b"
        case = next(c for c in smoke_cases.derive_cases() if c.id == case_id)
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-vl-"))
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
        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            data = r.api("/smoke")[1]
            assert data["vl_flagged"] == 1, f"the payload does not count the VL flag: {data.get('vl_flagged')}"
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            # The row this step reads stands in the browse view,
            # behind a category selection (on the landing it is the
            # review node's to work — one representation at a time).
            smoke_browse_all(pg)
            # Attached, not visible: the row stands inside its
            # browse folds, which the lines below open — and since
            # issue #582 the landing no longer renders a needs-eyes
            # row for a visibility wait to land on.
            pg.wait_for_selector(f'.smoke-row[data-case="{case_id}"]', state="attached")
            group = pg.locator('details.verify-group:has(.smoke-row[data-case="workflow:klein-base-4b"])')
            if not group.evaluate("d => d.open"):
                group.locator("summary").first.click()
            # The row sits inside its comparison group now (Krea's still
            # shares the multi-ref ask, so the group exists where the row
            # once stood alone): open the group too, or the row is not
            # rendered to read.
            compare = pg.locator('details.smoke-group:has(.smoke-row[data-case="workflow:klein-base-4b"])')
            if compare.count():
                compare.evaluate("d => { d.open = true; }")
            row = pg.locator('.smoke-row[data-case="workflow:klein-base-4b"]')
            # Badges render in capitals (the badge style uppercases them),
            # so the rendered text is matched case-insensitively.
            assert "vl review: needs a look" in row.inner_text().lower(), \
                "the row wears no VL review badge"
            # The review's fold sits inside the member's own fold now:
            # expand the member first, the way a person reading the
            # review has, or the review fold is not on show to open.
            row.evaluate("el => el.querySelectorAll('details.smoke-member').forEach(d => { d.open = true; })")
            row.locator("summary", has_text="VL review — flagged for a recheck").click()
            text = row.inner_text()
            assert "Does the result look correct?" in text, "the review's questions are not on the row"
            assert "The bottle is completely black, not red glass." in text, \
                "the review's explanation is not readable on the row"
            pg.screenshot(path=str(shots / "56-smoke-vl-review.png"), full_page=True)
            # Leave the page where the earlier steps left it (home): the
            # next step's goto to /#/smoke must be a real navigation, not a
            # same-address no-op that would leave it reading this ledger's
            # render.
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            # Put the scenario's seeded ledger back, not just out: the
            # steps after this one read it through the same env.
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke VL review: a failed review shows its badge, answers and explanation; its flag counts apart", smoke_vl_review)

    def smoke_mesh_stage():
        # The shared mesh stage (issue #708): a page full of mesh cases
        # holds lightweight stand-ins and exactly one WebGL context —
        # the stage moves into the mesh being looked at, claiming it
        # releases the previous model, and closing the fold lets the
        # stage go. Seeded like the VL step: this step's own ledger,
        # a dozen workflow cases each keeping the fixture mesh.
        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import fixtures as smoke_fixtures
        from depthdriver.smoke import ledger as smoke_ledger

        td = Path(tempfile.mkdtemp(prefix="dd-e2e-mesh-"))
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
        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            pg.add_init_script("""
              window.__glContexts = 0;
              const orig = HTMLCanvasElement.prototype.getContext;
              HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
                if (String(type).includes('webgl')) window.__glContexts++;
                return orig.call(this, type, ...rest);
              };
            """)
            pg.goto(base + "/#/smoke")
            # A hash-only hop from the home page would keep the old
            # document, and the init script above would never run in
            # it; a reload guarantees a fresh document carrying the
            # counter, wherever the scenario left the browser.
            pg.reload()
            pg.wait_for_selector(".smoke-verdict")
            smoke_browse_all(pg)

            def open_mesh_fold(case_id):
                row = pg.locator(f'.smoke-row[data-case="{case_id}"]')
                row.wait_for(state="attached")
                summary = row.locator("summary", has_text="Look at the mesh").first
                summary.evaluate("""s => {
                  let d = s.parentElement;
                  while (d) { if (d.tagName === 'DETAILS') d.open = true; d = d.parentElement; }
                  let own = s.closest('details');
                  if (own) own.open = false;
                }""")
                summary.click()
                return row.locator(".viewer").first

            first, second = workflow_cases[0].id, workflow_cases[1].id
            v1 = open_mesh_fold(first)
            v1.wait_for(state="visible")
            pg.wait_for_function("document.querySelectorAll('.viewer canvas').length === 1")
            pg.wait_for_selector('.viewer[data-loaded="1"]')
            assert pg.evaluate("window.__glContexts") == 1, "one mesh open must mean one WebGL context"
            assert pg.evaluate("document.querySelectorAll('.stage').length") == 1, "exactly one stage cluster exists"
            served = pg.evaluate("performance.getEntriesByType('resource').map(e => e.name)")
            assert any("smoke-preview" in u for u in served), f"the viewer did not fetch the preview copy: {served}"
            assert not any("smoke-file" in u and u.endswith(".glb") for u in served), \
                "the viewer fetched the raw mesh file instead of its preview"

            v2 = open_mesh_fold(second)
            v2.wait_for(state="visible")
            pg.wait_for_function("document.querySelectorAll('.viewer canvas').length === 1")
            assert pg.evaluate("window.__glContexts") == 1, "a second mesh must not grow a second context"
            assert v1.locator("canvas").count() == 0, "the first mesh kept the stage after the second claimed it"
            assert v1.locator(".viewer-face").is_visible(), "the first mesh did not fall back to its stand-in face"
            pg.screenshot(path=str(shots / "57-smoke-mesh-stage.png"))

            # Closing the fold lets the stage go: no canvas stands on the page.
            row2 = pg.locator(f'.smoke-row[data-case="{second}"]')
            row2.locator("summary", has_text="Look at the mesh").first.click()
            pg.wait_for_function("document.querySelectorAll('.viewer canvas').length === 0")
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
            # Whatever happened above, leave the browser at home: the
            # next step's goto to /#/smoke must be a real navigation,
            # not a same-address no-op still showing this step's ledger.
            try:
                pg.goto(base + "/")
                pg.wait_for_selector("a.start-row", timeout=10000)
            except Exception:
                pass
    r.step("smoke mesh stage: a dozen mesh cases share one stage and one context, claiming releases the last model", smoke_mesh_stage)

    def smoke_review_queue():
        # The review queue's four behaviours (issue #561), worked on
        # the review mode's surface (issue #582), in real mode against
        # this step's own seeded ledger: a run a person reviews leaves
        # the queue for the Reviewed pool; Skip sends a case to the
        # back of the queue without judging it, and the mode advances;
        # the given / made areas are standing sections, not folds
        # (issue #698); and a
        # failure the checks prove never queues for eyes at all — it
        # stands in the Reviewed pool on that proof. The env is swapped
        # and restored exactly as the VL review step above does it.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-queue-"))
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (200, 40, 40)).save(src)

        def seed(case_id, verdict, review=None, problems=(), with_inputs=False, made_src=None):
            case = cases[case_id]
            fields = smoke_artifacts.keep(case_id, [made_src or src], verdict, None,
                                          at="2026-12-07T05:00:00-06:00", ledger_file=ledger_file)
            if with_inputs:
                fields.update(smoke_artifacts.keep_inputs(
                    case_id, [("The test card", src)], verdict, None, ledger_file=ledger_file))
            fields["request"] = {"prompt": "a brass compass", "negative": None, "seed": 4242,
                                 "size": [512, 512], "workflow": case.workflows[0],
                                 "models": [], "settings": {}}
            entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "e2e",
                     "profile": "rtx3080-16gb", "verdict": verdict, "seconds": 9.0,
                     "vram_mib": 8000, "fingerprint": case.fingerprint,
                     "measurements": {"saturation": 0.8}, "problems": list(problems),
                     "notProven": [], **fields}
            if review is not None:
                entry["review"] = review
            smoke_ledger.record(case_id, entry, ledger_file)
            return entry

        # A: a pass the VL review failed — needs eyes (a judgement call).
        entry_a = seed("workflow:klein-base-4b", "pass", review={
            "at": "2026-12-07T05:05:00-06:00",
            "fingerprint": cases["workflow:klein-base-4b"].fingerprint,
            "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf", "outcome": "fail",
            "answers": {"performed": True, "looks_correct": False, "clear": True},
            "explanation": "The compass is square, not round."})
        # B: a pass a person flagged — needs eyes; it was given the card.
        # Its made picture is wide where the card it was given is square:
        # the pair's same-size frames must come out equal anyway (issue
        # #694 — the made file's aspect differing from its given's is
        # exactly the case the setting exists for).
        wide = td / "made-wide.png"
        Image.new("RGB", (96, 32), (40, 200, 40)).save(wide)
        entry_b = seed("workflow:qwen-int8-edit", "pass", with_inputs=True, made_src=wide)
        # C: a judged failure — the checks prove it; no eyes needed.
        seed("workflow:guide-redraw", "fail",
             problems=["the picture is blank (its brightness barely varies)"])
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, "workflow:klein-base-4b",
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_a)
        smoke_notes.add(notes_doc, "workflow:qwen-int8-edit", "",
                        flagged=True, by="Vira", entry=entry_b)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
            a, b, c = (rows["workflow:klein-base-4b"], rows["workflow:qwen-int8-edit"],
                       rows["workflow:guide-redraw"])
            assert c["proof_failed"] is True, "the judged failure is not marked proven"
            assert not a["proof_failed"] and not b["proof_failed"], \
                "a judgement-call case was marked proven"
            assert a["review"] is None and b["review"] is None and a["skip"] is None

            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            verdict = pg.locator(".smoke-verdict").inner_text()
            assert "2 need your eyes" in verdict and "1 reviewed" in verdict, verdict

            def band_cases(key):
                return pg.eval_on_selector_all(
                    f'details.smoke-band[data-group="queue:{key}"] .smoke-row',
                    "els => els.map(e => e.dataset.case)")

            # A band's summary carries its count, so the live beat's
            # fold preservation — keyed on the summary's words — loses
            # a band whose membership changed; opening one is a summary
            # click, repeated until it stands open to read.
            def band_open(key):
                band = pg.locator(f'details.smoke-band[data-group="queue:{key}"]')
                if band.evaluate("d => d.open") is False:
                    band.locator(":scope > summary").click()

            # The landing (issues #582, #650): what needs eyes is
            # the review node standing in the page — not a band, and
            # not an entry card into a separate mode — and the
            # proven failure stands in the Reviewed pool without
            # ever queueing for eyes.
            assert pg.locator('details.smoke-band[data-group="queue:eyes"]').count() == 0, \
                "the needs-eyes list is still a band on the landing"
            assert pg.locator(".smoke-review-entry").count() == 0, \
                "the review surface is still an entry card"
            assert pg.locator(".smoke-review-node").count() == 1, \
                "the review node does not stand on the landing"
            assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()
            assert band_cases("reviewed") == ["workflow:guide-redraw"], band_cases("reviewed")
            reviewed_band = pg.locator('details.smoke-band[data-group="queue:reviewed"]')
            assert reviewed_band.evaluate("d => d.open") is False, "the Reviewed pool starts open"
            # The face carries the case's current state only (issue
            # #661): one badge — Failed — and no history on it. The
            # proof itself is said once, in the record, behind its
            # fold: open the fold and read it there.
            band_open("reviewed")
            crow = pg.locator('.smoke-row[data-case="workflow:guide-redraw"]')
            crow_head = crow.locator(".smoke-head").inner_text().lower()
            assert "proven by the checks" not in crow_head, crow_head
            crow_badges = crow.locator(".smoke-head .badge")
            assert crow_badges.count() == 1, crow_badges.all_inner_texts()
            assert "failed" in crow_badges.first.inner_text().lower()
            crow_text = ""
            for _ in range(8):
                crow.evaluate("el => el.querySelectorAll('details.smoke-member')"
                              ".forEach(d => { d.open = true; })")
                crow_text = crow.inner_text()
                if "checks proved this failure" in crow_text.lower():
                    break
                pg.wait_for_timeout(250)
            assert "checks proved this failure" in crow_text.lower(), crow_text

            # The node stands in the page: one at a time, the head
            # of the queue standing on the judging surface — there
            # is nothing to enter.
            item = pg.locator(".smoke-review-item")
            item.wait_for()
            first = item.get_attribute("data-case")
            assert first in ("workflow:klein-base-4b", "workflow:qwen-int8-edit"), first
            assert "Case 1 of 2" in pg.locator(".smoke-review-progress").inner_text()

            # The judging surface (issue #650): the standing case
            # leads with its pictures and its working controls — the
            # flag/comment box stands open on the surface — while
            # the full record stands folded away: its fold starts
            # shut, and the record's contents (the VL review's words)
            # are not rendered on the surface. The one record fact
            # that does stand on the surface is the ask (issue
            # #691): what the case was asked is the standard the
            # made picture is judged against, so it stands in plain
            # sight with the pictures, outside the record's fold —
            # read here from the held payload, with the fold shut.
            assert item.locator("textarea[data-field='note-new']").is_visible(), \
                "the flag/comment box does not stand on the judging surface"
            record_fold = item.locator("details.smoke-review-record")
            assert record_fold.count() == 1, "the full record's fold is missing"
            assert record_fold.evaluate("d => d.open") is False, \
                "the full record starts open in review mode"
            ask_stand = item.locator(".smoke-ask-stand")
            assert ask_stand.count() == 1, "the ask does not stand on the judging surface"
            assert record_fold.locator(".smoke-ask-stand").count() == 0, \
                "the standing ask is inside the record's fold, not in plain sight"
            assert ask_stand.is_visible(), "the standing ask is not visible"
            ask_text = ask_stand.inner_text()
            assert "What it was asked" in ask_text, ask_text
            assert "a brass compass" in ask_text, ask_text
            surface_text = item.inner_text()
            assert "The compass is square" not in surface_text, surface_text
            other = "workflow:qwen-int8-edit" if first == "workflow:klein-base-4b" \
                else "workflow:klein-base-4b"

            # The browser: the whole queue behind one fold, collapsed
            # at first; a tap on an item stands the mode on it. Jump
            # to B (the flagged edit case) for the folds below.
            browser = pg.locator("details.smoke-review-browser")
            assert browser.evaluate("d => d.open") is False, "the browser starts open"
            browser.locator(":scope > summary").click()
            jump_texts = pg.eval_on_selector_all(".smoke-review-jump",
                                                 "els => els.map(e => e.textContent)")
            assert len(jump_texts) == 2, jump_texts
            assert pg.locator(".smoke-review-browser-group").count() == 0, \
                "the browser groups in the one-at-a-time arrangement"
            b_label = rows["workflow:qwen-int8-edit"]["label"]
            b_index = next(i for i, t in enumerate(jump_texts) if b_label in t)
            pg.locator(".smoke-review-jump").nth(b_index).click()
            for _ in range(24):
                if item.get_attribute("data-case") == "workflow:qwen-int8-edit":
                    break
                pg.wait_for_timeout(250)
            assert item.get_attribute("data-case") == "workflow:qwen-int8-edit"

            # The given / made areas are standing sections, not
            # folds (issue #698): on B both stand on the item's
            # surface under their headings, no fold stands on
            # either, and the made pictures are on show with
            # nothing to open — the results are never hidden.
            assert item.locator("details.smoke-fold").count() == 0, \
                "a given/made area is still a fold"
            heads = []
            for _ in range(4):
                heads = item.locator(
                    ".smoke-media > .smoke-media-head").all_inner_texts()
                if "What it was given" in heads and "What it made" in heads:
                    break
                pg.wait_for_timeout(300)
            assert "What it was given" in heads and "What it made" in heads, heads
            made = item.locator(".smoke-media", has_text="What it made")
            assert made.locator("img.smoke-img").first.is_visible(), \
                "the made pictures are not on show"

            # Same size means the frames are the same size (issue
            # #694): B's made picture is wide (96x32) and its given
            # card square (32x32), and with same-sizing on — the
            # default this item opened with — the two pictures'
            # frames must still measure equal: the given picture's
            # own 240px cap once left its frame 60px shorter than
            # the made frame's 300px in this item view. With
            # same-sizing off, each frame follows its own picture's
            # shape again. The rects are read directly: bounding_box()
            # waits for visibility and stability, which a redraw can
            # outwait; the rect is the fact being measured.
            pair = item.locator(".smoke-pair")
            assert "eq" in (pair.get_attribute("class") or "").split(), \
                "same size does not start on"

            def pair_chip(word):
                # The view switches stand on the Reviewing banner
                # (issue #698); the step's own chip() helper is
                # defined further down against the same banner.
                return pg.locator(".smoke-review-head .smoke-item-controls") \
                    .locator("button", has_text=word)

            given_img = item.locator(".smoke-media", has_text="What it was given") \
                .locator(".smoke-img").first
            made_img = made.locator(".smoke-img").first

            def pair_boxes():
                def rect(img):
                    return img.evaluate(
                        "el => { const r = el.getBoundingClientRect(); "
                        "return { width: r.width, height: r.height }; }")
                return rect(given_img), rect(made_img)

            boxes = ({"width": 0}, {"width": 0})
            for _ in range(8):
                boxes = pair_boxes()
                if boxes[0]["width"] and boxes[1]["width"]:
                    break
                pg.wait_for_timeout(250)
            gb, mb = boxes
            assert gb["width"] and mb["width"], "the pair's pictures have no boxes to measure"
            assert abs(gb["width"] - mb["width"]) <= 1 and abs(gb["height"] - mb["height"]) <= 1, \
                f"same size is on but the pair's frames differ: given {gb}, made {mb}"
            try:
                pair_chip("Same size").click()
                for _ in range(8):
                    if "eq" not in (pair.get_attribute("class") or "").split():
                        break
                    pg.wait_for_timeout(250)
                gb, mb = pair_boxes()
                assert abs(mb["width"] / mb["height"] - 3.0) < 0.3, \
                    f"same size off: the wide made picture does not stand at its own shape: {mb}"
                assert abs(gb["width"] / gb["height"] - 1.0) < 0.3, \
                    f"same size off: the square given picture does not stand at its own shape: {gb}"
            finally:
                # Whatever the measurements found, the setting goes
                # back on: the steps after this one meet the pair as
                # they left it.
                if "eq" not in (pair.get_attribute("class") or "").split():
                    pair_chip("Same size").click()
                    for _ in range(8):
                        if "eq" in (pair.get_attribute("class") or "").split():
                            break
                        pg.wait_for_timeout(250)
            assert "eq" in (pair.get_attribute("class") or "").split(), \
                "same size did not come back on"

            # The item view (issue #583): the run's bookkeeping —
            # timing, machine and measures — is not on show by
            # default. It stands behind its own fold, shut, and the
            # fold opens to the same facts the record used to lead
            # with (B ran 9.0s on the e2e machine, 8,000 MB peak,
            # saturation measured). Since the rework (issue #650)
            # the bookkeeping fold stands inside the full record's
            # fold: open that first, and the recorded prompt is in
            # the opened record.
            record_fold.locator(":scope > summary").click()
            for _ in range(8):
                if record_fold.evaluate("d => d.open"):
                    break
                pg.wait_for_timeout(250)
            assert record_fold.evaluate("d => d.open"), "the full record did not open"
            # The request stands behind its own fold inside the
            # record (it always did): open it to read the prompt.
            req_fold = record_fold.locator("details.details", has_text="What was asked").first
            if req_fold.evaluate("d => d.open") is False:
                req_fold.locator(":scope > summary").click()
            for _ in range(8):
                if "a brass compass" in item.inner_text():
                    break
                pg.wait_for_timeout(250)
            assert "a brass compass" in item.inner_text(), \
                "the recorded prompt is not in the opened record"
            details_fold = item.locator("details.smoke-run-details")
            assert details_fold.count() == 1, "the run-details fold is missing"
            assert details_fold.evaluate("d => d.open") is False, \
                "the run-details fold starts open"
            assert details_fold.get_by_text("peak card memory", exact=False).is_hidden(), \
                "the bookkeeping shows before its fold is opened"
            details_fold.locator(":scope > summary").click()
            for _ in range(8):
                if details_fold.get_by_text("peak card memory", exact=False).is_visible():
                    break
                pg.wait_for_timeout(250)
            assert details_fold.get_by_text("8,000 MB", exact=False).is_visible()
            assert details_fold.get_by_text("Saturation", exact=False).is_visible()

            # Given and made stand as one pair — side by side and
            # sized the same by default. The item view's controls
            # stand on the Reviewing banner (issue #698), not in
            # the case's area: the item itself carries none, and
            # the banner's toggles govern it from there.
            pair = item.locator(".smoke-pair")
            assert pair.count() == 1, "given and made do not stand as a pair"
            pair_class = pair.get_attribute("class") or ""
            assert "side" in pair_class and "eq" in pair_class, pair_class
            assert item.locator(".smoke-item-controls").count() == 0, \
                "the item view's controls still stand in the case's area"
            controls = pg.locator(".smoke-review-head .smoke-item-controls")
            assert controls.count() == 1, "the item view's controls are not on the banner"

            def chip(word):
                return controls.locator("button", has_text=word)

            # The node is one node in one order (issue #698): the
            # banner, then the case being worked, then Browse the
            # queue — in document order, inside the one node.
            in_order = pg.evaluate("""() => {
              const q = (s) => document.querySelector(s);
              const before = (a, b) => !!(a && b &&
                (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING));
              return before(q('.smoke-review-head'), q('.smoke-review-item'))
                && before(q('.smoke-review-item'), q('.smoke-review-browser'));
            }""")
            assert in_order, "the node's pieces are out of order"

            # The reference pictures switch off: the given section
            # leaves the surface — and the media headings go with
            # the references (issue #698): no "What it was given",
            # no "What it made", no "The test card"; the made
            # section stands alone, unlabelled, its pictures still
            # on show. The standing ask is not a media heading: it
            # stays. And back on: the given returns, headings and
            # all.
            chip("Reference images").click()
            for _ in range(8):
                if item.locator(".smoke-media", has_text="What it was given").count() == 0:
                    break
                pg.wait_for_timeout(250)
            assert item.locator(".smoke-input").count() == 0, \
                "the given pictures stand with the references switched off"
            assert item.locator(".smoke-media-head").count() == 0, \
                "a media heading stands with the references switched off"
            media_text = " ".join(
                item.locator(".smoke-media").all_inner_texts())
            assert "The test card" not in media_text, media_text
            assert item.locator(".smoke-media .smoke-img").first.is_visible(), \
                "the results are not on show with the references switched off"
            assert item.locator(".smoke-ask-stand").count() == 1, \
                "the standing ask left with the reference pictures"
            chip("Reference images").click()
            for _ in range(8):
                if item.locator(".smoke-media", has_text="What it was given").count() == 1:
                    break
                pg.wait_for_timeout(250)
            assert item.locator(".smoke-media", has_text="What it was given").count() == 1, \
                "the given section did not come back with the references"

            # Same size off: the pair loses its equal sizing. And on.
            chip("Same size").click()
            for _ in range(8):
                if "eq" not in (pair.get_attribute("class") or ""):
                    break
                pg.wait_for_timeout(250)
            assert "eq" not in (pair.get_attribute("class") or ""), \
                "the pair kept its equal sizing after the switch-off"
            chip("Same size").click()
            for _ in range(8):
                if "eq" in (pair.get_attribute("class") or ""):
                    break
                pg.wait_for_timeout(250)
            assert "eq" in (pair.get_attribute("class") or "")

            # Top and bottom: the pair stacks — and the choice is the
            # item view's, not this item's: it still stands on the
            # other case's controls, and on this pair when we return.
            chip("Top and bottom").click()
            for _ in range(8):
                if "stack" in (pair.get_attribute("class") or ""):
                    break
                pg.wait_for_timeout(250)
            assert "stack" in (pair.get_attribute("class") or ""), \
                "the pair did not stack"
            a_index = next(i for i, t in enumerate(jump_texts)
                           if rows[first]["label"] in t)
            pg.locator(".smoke-review-jump").nth(a_index).click()
            for _ in range(24):
                if item.get_attribute("data-case") == first:
                    break
                pg.wait_for_timeout(250)
            assert item.get_attribute("data-case") == first
            pressed = pg.locator(
                '.smoke-review-head .smoke-item-controls '
                'button[aria-pressed="true"]').all_inner_texts()
            assert any("Top and bottom" in t for t in pressed), pressed
            b_index = next(i for i, t in enumerate(jump_texts) if b_label in t)
            pg.locator(".smoke-review-jump").nth(b_index).click()
            for _ in range(24):
                if item.get_attribute("data-case") == "workflow:qwen-int8-edit":
                    break
                pg.wait_for_timeout(250)
            assert "stack" in (pair.get_attribute("class") or ""), \
                "the arrangement did not hold across item views"
            chip("Side by side").click()
            for _ in range(8):
                if "side" in (pair.get_attribute("class") or ""):
                    break
                pg.wait_for_timeout(250)
            assert "side" in (pair.get_attribute("class") or "")

            # The three choices survive a full reload (issue #659):
            # set them all away from their defaults, reload the page
            # outright, and the item view opens as they were left —
            # then put them back, so what follows finds the defaults.
            chip("Top and bottom").click()
            chip("Same size").click()
            chip("Reference images").click()
            pg.reload()
            pg.wait_for_selector(".smoke-review-item")
            item = pg.locator(".smoke-review-item")
            assert item.get_attribute("data-case") == "workflow:qwen-int8-edit"
            controls = pg.locator(".smoke-review-head .smoke-item-controls")

            def chip(word):
                return controls.locator("button", has_text=word)

            assert chip("Top and bottom").get_attribute("aria-pressed") == "true", \
                "the arrangement did not survive the reload"
            assert chip("Reference images").get_attribute("aria-pressed") == "false", \
                "the reference toggle did not survive the reload"
            assert chip("Same size").get_attribute("aria-pressed") == "false", \
                "the same-size toggle did not survive the reload"
            assert item.locator(".smoke-media",
                                has_text="What it was given").count() == 0, \
                "the given stands with the references switched off after the reload"
            chip("Reference images").click()
            for _ in range(8):
                if item.locator(".smoke-pair").count() == 1:
                    break
                pg.wait_for_timeout(250)
            pair = item.locator(".smoke-pair")
            pair_class = pair.get_attribute("class") or ""
            assert "stack" in pair_class and "eq" not in pair_class.split(), pair_class
            chip("Side by side").click()
            chip("Same size").click()
            for _ in range(8):
                pair_class = pair.get_attribute("class") or ""
                if "side" in pair_class and "eq" in pair_class.split():
                    break
                pg.wait_for_timeout(250)
            assert "side" in pair_class and "eq" in pair_class.split(), pair_class

            # The reload shut the queue browser, which the steps
            # above had standing open: open it again for what
            # follows (its jump buttons are the way back to the
            # queue's head below).
            browser_fold = pg.locator("details.smoke-review-browser")
            if browser_fold.evaluate("d => d.open") is False:
                browser_fold.locator(":scope > summary").click()
            for _ in range(8):
                if pg.locator(".smoke-review-jump").first.is_visible():
                    break
                pg.wait_for_timeout(250)
            assert pg.locator(".smoke-review-jump").first.is_visible(), \
                "the queue browser did not reopen after the reload"

            # The flag/comment box, worked from the surface (issue
            # #650): words left without opening anything land on the
            # standing passed case as its own note — there is no flag
            # tick to add, because adding the note is the act (issue
            # #849). The note is the review (issue #693): the case is
            # reviewed as its note lands, with no separate Mark
            # reviewed tap, and the mode advances to the case left.
            # The same words are also the person's fail verdict: the
            # payload carries the case failed on her note while its
            # machine state stays pass.
            assert item.locator("input[data-field='note-new-flag']").count() == 0, \
                "a passed case's note form still asks for a separate flag tick"
            item.locator("textarea[data-field='note-new']").fill(
                "The highlight is blown out.")
            item.locator("button", has_text="Save the note").click()
            notes_b = []
            for _ in range(24):
                rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
                notes_b = rows["workflow:qwen-int8-edit"]["notes"]
                brow = rows["workflow:qwen-int8-edit"]
                if any(n["text"] == "The highlight is blown out." and not n["flagged"]
                       for n in notes_b) and brow["person_fail"] is not None and \
                        brow["review"] is not None:
                    break
                pg.wait_for_timeout(250)
            assert any(n["text"] == "The highlight is blown out." and not n["flagged"]
                       for n in notes_b), notes_b
            brow = rows["workflow:qwen-int8-edit"]
            assert brow["state"] == "pass" and brow["person_fail"] is not None and \
                brow["person_fail"]["text"] == "The highlight is blown out.", brow
            assert brow["review"] is not None, \
                "the note did not mark its case reviewed"
            left = "workflow:klein-base-4b"
            for _ in range(24):
                if item.get_attribute("data-case") == left and \
                        "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text():
                    break
                pg.wait_for_timeout(250)
            assert item.get_attribute("data-case") == left, \
                "the mode did not advance to the case left after the note"
            assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()
            assert "Case 1 of 1" in pg.locator(".smoke-review-progress").inner_text()

            # A flag alone is not a verdict (issue #693), and on a
            # passed case the note form no longer offers a flag tick
            # at all (issue #849): the case left was seeded queued on
            # its VL review, not on any person's words, and saving an
            # empty note is refused — it stays exactly where it was,
            # still standing, still unreviewed, its notes unchanged.
            assert item.locator("input[data-field='note-new-flag']").count() == 0, \
                "a passed case's note form still asks for a separate flag tick"
            notes_before = rows[left]["notes"]
            item.locator("button", has_text="Save the note").click()
            pg.wait_for_timeout(500)
            rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
            assert rows[left]["notes"] == notes_before, rows[left]["notes"]
            assert rows[left]["person_fail"] is None, rows[left]
            assert rows[left]["review"] is None, "an empty save marked the case reviewed"
            assert item.get_attribute("data-case") == left
            assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()

            # Skip the case left: it carries the skip, unjudged, and
            # sits at the back of the queue — alone in it, that is
            # where it already stands, its progress line saying so.
            item.locator("button", has_text="Skip for now").click()
            for _ in range(24):
                rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
                if rows[left]["skip"] is not None:
                    break
                pg.wait_for_timeout(250)
            row = rows[left]
            assert row["skip"] is not None and row["review"] is None, row
            assert item.get_attribute("data-case") == left
            for _ in range(8):
                if "skipped earlier" in pg.locator(".smoke-review-progress").inner_text():
                    break
                pg.wait_for_timeout(250)
            assert "skipped earlier" in pg.locator(".smoke-review-progress").inner_text()

            # Mark reviewed on the case left: the queue empties, so
            # the node is gone from the page entirely, and the
            # verdict counts all three cases reviewed.
            item.locator("button", has_text="Mark reviewed").click()
            for _ in range(24):
                if pg.locator(".smoke-review-node").count() == 0:
                    break
                pg.wait_for_timeout(250)
            assert pg.locator(".smoke-review-node").count() == 0, \
                "the review node stands with nothing to review"
            verdict = pg.locator(".smoke-verdict").inner_text()
            assert "3 reviewed" in verdict, verdict

            # The case the note reviewed stands in the Reviewed pool
            # beside the proven failure and the case just reviewed.
            assert set(band_cases("reviewed")) == {"workflow:guide-redraw", other, first}, \
                band_cases("reviewed")
            # The reviewed case's face likewise carries its current
            # state only (issue #661) — no Reviewed badge stacked on
            # it; that it has had a person's eyes is said in its
            # record, behind the fold.
            orow = pg.locator(
                f'details.smoke-band[data-group="queue:reviewed"] '
                f'.smoke-row[data-case="{other}"]')
            orow_text = ""
            for _ in range(8):
                band_open("reviewed")
                orow.evaluate("el => el.querySelectorAll('details.smoke-member')"
                              ".forEach(d => { d.open = true; })")
                orow_text = orow.inner_text()
                if "person's eyes" in orow_text.lower():
                    break
                pg.wait_for_timeout(250)
            assert "person's eyes" in orow_text.lower(), orow_text
            assert orow.locator(".smoke-head .badge").count() == 1, \
                orow.locator(".smoke-head").inner_text()
            pg.screenshot(path=str(shots / "57-smoke-review-queue.png"), full_page=True)
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke review queue: reviewed pool, skip-to-bottom, standing given/made sections, proven failures bypass", smoke_review_queue)

    def smoke_review_groups():
        # The review mode's grouped arrangement (issue #582), in real
        # mode against this step's own seeded ledger: three cases
        # need eyes — two edits a person flagged, one still the VL
        # review failed. Grouped by method they form two groups;
        # the same words land on every member of the edit group as
        # per-case notes naming the group, and the note reviews
        # each member as it lands (issue #693); grouped by model each
        # case stands under its own setup; a group skip stamps every
        # member; and when the last case is reviewed the mode says
        # so, and the landing carries no review section at all.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-groups-"))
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

        entry_a = seed("workflow:klein-base-4b", "pass", review={
            "at": "2026-12-07T05:05:00-06:00",
            "fingerprint": cases["workflow:klein-base-4b"].fingerprint,
            "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
            "outcome": "fail",
            "answers": {"performed": True, "looks_correct": False, "clear": True},
            "explanation": "The compass is square, not round."})
        entry_b = seed("workflow:qwen-int8-edit", "pass")
        # The second edit was asked a different thing from the first:
        # the ask assertions below read the difference (issue #691).
        entry_c = seed("workflow:klein-base-4b-edit", "pass",
                       prompt="a silver astrolabe")
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, "workflow:klein-base-4b",
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_a)
        smoke_notes.add(notes_doc, "workflow:qwen-int8-edit", "",
                        flagged=True, by="Vira", entry=entry_b)
        smoke_notes.add(notes_doc, "workflow:klein-base-4b-edit", "",
                        flagged=True, by="Vira", entry=entry_c)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()
            pg.locator(".smoke-review-item").wait_for()

            def group_with(text):
                return pg.locator("details.smoke-review-group", has_text=text).first

            def open_group(text):
                g = group_with(text)
                if g.evaluate("d => d.open") is False:
                    g.locator(":scope > summary").click()
                return g

            # In groups, by method: the two edits stand together,
            # the still stands alone — two groups over the queue.
            pg.locator(".smoke-review-head button", has_text="In groups").click()
            pg.locator("details.smoke-review-group").first.wait_for()
            for _ in range(24):
                if pg.locator("details.smoke-review-group").count() == 2:
                    break
                pg.wait_for_timeout(250)
            assert pg.locator("details.smoke-review-group").count() == 2

            # The browser presents the groups in the grouped
            # arrangement (issue #649): each group under its own
            # heading with its member count, members under it.
            browser = pg.locator("details.smoke-review-browser")
            if browser.evaluate("d => d.open") is False:
                browser.locator(":scope > summary").click()
            headings = pg.eval_on_selector_all(
                ".smoke-review-browser-group", "els => els.map(e => e.textContent)")
            assert len(headings) == 2, headings
            assert any("2 cases" in t for t in headings), headings
            assert any("1 case" in t for t in headings), headings
            assert pg.eval_on_selector_all(
                ".smoke-review-jump", "els => els.length") == 3

            # The edit group's pictures stand at a glance (issue
            # #650): one cell per member, its made picture in it.
            edit_card = group_with("2 cases")
            assert edit_card.locator(".smoke-review-shot").count() == 2, \
                "the edit group does not show both members in its grid"
            assert edit_card.locator(".smoke-review-shot img.smoke-img").count() == 2, \
                "the members' made pictures are not in the group's grid"

            # The banner's toggles govern the grouped arrangement
            # too (issue #698): with the reference pictures off, a
            # member's record keeps its made picture but loses the
            # heading that labels it, and the group's grid of made
            # pictures stands untouched. Back on, the heading
            # returns.
            edit = open_group("2 cases")
            member_fold = edit.locator(".smoke-row details.smoke-member").first
            if member_fold.evaluate("d => d.open") is False:
                member_fold.locator(":scope > summary").click()
            for _ in range(8):
                if member_fold.locator(".smoke-media-head",
                                       has_text="What it made").count() == 1:
                    break
                pg.wait_for_timeout(250)
            assert member_fold.locator(".smoke-media-head",
                                       has_text="What it made").count() == 1
            refs_chip = pg.locator(
                ".smoke-review-head .smoke-item-controls button",
                has_text="Reference images")
            refs_chip.click()
            for _ in range(8):
                if member_fold.locator(".smoke-media-head").count() == 0:
                    break
                pg.wait_for_timeout(250)
            assert member_fold.locator(".smoke-media-head").count() == 0, \
                "a media heading stands in a member's record with the references off"
            assert member_fold.locator(".smoke-media .smoke-img").count() >= 1, \
                "the member's made picture left with the references"
            assert edit_card.locator(".smoke-review-shot img.smoke-img").count() == 2, \
                "the group's grid lost a made picture with the references off"
            refs_chip.click()
            for _ in range(8):
                if member_fold.locator(".smoke-media-head",
                                       has_text="What it made").count() == 1:
                    break
                pg.wait_for_timeout(250)
            assert member_fold.locator(".smoke-media-head",
                                       has_text="What it made").count() == 1, \
                "the heading did not return with the references"

            # The ask stands in the grouped arrangement too (issue
            # #691), from the held payload: the two edits were asked
            # different things, so no ask stands at their group —
            # each member stands on its own ask, in its own row, in
            # plain sight. The still is a group of one, sharing its
            # ask with itself: the ask stands once, at the group,
            # and the member does not repeat it.
            edit = open_group("2 cases")
            member_asks = edit.locator(".smoke-row .smoke-ask-stand")
            assert member_asks.count() == 2, \
                "the edit group's members do not each stand on their own ask"
            ask_texts = member_asks.all_inner_texts()
            assert any("a brass compass" in t for t in ask_texts), ask_texts
            assert any("a silver astrolabe" in t for t in ask_texts), ask_texts
            assert edit.locator(":scope > .smoke-ask-stand").count() == 0, \
                "an ask stands at a group whose members were asked different things"
            solo = open_group("1 case")
            group_ask = solo.locator(":scope > .smoke-ask-stand")
            assert group_ask.count() == 1, "the shared ask does not stand at the group"
            group_ask_text = group_ask.inner_text()
            assert "What they were all asked" in group_ask_text, group_ask_text
            assert "a brass compass" in group_ask_text, group_ask_text
            assert solo.locator(".smoke-row .smoke-ask-stand").count() == 0, \
                "the member repeats an ask the group already stands"

            # By model, each case stands under its own setup.
            pg.locator(".smoke-review-head button", has_text="By model").click()
            for _ in range(24):
                if pg.locator("details.smoke-review-group").count() == 3:
                    break
                pg.wait_for_timeout(250)
            assert pg.locator("details.smoke-review-group").count() == 3
            pg.locator(".smoke-review-head button", has_text="By method").click()
            for _ in range(24):
                if pg.locator("details.smoke-review-group").count() == 2:
                    break
                pg.wait_for_timeout(250)
            assert pg.locator("details.smoke-review-group").count() == 2

            # The same words on the whole edit group: each member's
            # own record gains a note carrying the words and naming
            # the group — no group-only shadow state — and the note
            # is the review (issue #693): both members are reviewed
            # as the words land, with no separate Mark the group
            # reviewed tap, and the group leaves the queue.
            edit = open_group("2 cases")
            edit.locator("textarea[data-field^='group-note-']").fill(
                "Both corners are clipped the same way.")
            edit.locator("button", has_text="Leave it on all 2").click()
            # The words land member by member (each is its own note
            # write, then its own review), so the wait is for the
            # note AND the review on BOTH members — reading the
            # second member from the snapshot that first shows the
            # first member's note races the writes.
            edit_label = None
            for _ in range(24):
                rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
                hits = {cid: [n for n in rows[cid]["notes"]
                              if n["text"].startswith("Both corners are clipped the same way.")]
                        for cid in ("workflow:qwen-int8-edit", "workflow:klein-base-4b-edit")}
                if all(hits.values()) and all(
                        rows[cid]["review"] is not None for cid in hits):
                    edit_label = hits["workflow:qwen-int8-edit"][0]["text"]
                    break
                pg.wait_for_timeout(250)
            assert edit_label and "Left for the whole group:" in edit_label, edit_label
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
            solo.locator("button", has_text="Skip the group").click()
            for _ in range(24):
                rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
                if rows["workflow:klein-base-4b"]["skip"] is not None:
                    break
                pg.wait_for_timeout(250)
            a = rows["workflow:klein-base-4b"]
            assert a["skip"] is not None and a["review"] is None, a

            # One case left — the skipped still. Work it one at a
            # time: the node stands on it, and reviewing it empties
            # the queue.
            pg.locator(".smoke-review-head button", has_text="One at a time").click()
            item = pg.locator(".smoke-review-item")
            item.wait_for()
            assert item.get_attribute("data-case") == "workflow:klein-base-4b"
            assert "skipped earlier" in pg.locator(".smoke-review-progress").inner_text()
            item.locator("button", has_text="Mark reviewed").click()

            # The queue is empty, so the node is gone from the page
            # entirely: nothing needs review, so nothing of it shows.
            for _ in range(24):
                if pg.locator(".smoke-review-node").count() == 0:
                    break
                pg.wait_for_timeout(250)
            assert pg.locator(".smoke-review-node").count() == 0, \
                "the review node stands with nothing to review"
            pg.locator(".smoke-verdict").wait_for()
            verdict = pg.locator(".smoke-verdict").inner_text()
            assert "3 reviewed" in verdict, verdict
            pg.screenshot(path=str(shots / "58-smoke-review-groups.png"), full_page=True)
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke review groups: grouped by method/model, group words on every member, group skip and review, section hidden when clear", smoke_review_groups)

    def smoke_review_group_advance():
        # After a group act, the next group presents itself (issue
        # #687): its card stands open and in the viewport, ready to
        # work — for the flag/comment act (the acted group stays in
        # the queue), for mark-reviewed (it leaves), and for skip
        # (it sinks to the back). Seeded like the groups step, with
        # one more group: two flagged edits, a VL-failed still and a
        # flagged masked fix — three groups by method, worked in
        # order down the queue.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-advance-"))
        ledger_file = td / "smoke.json"
        src = td / "made.png"
        Image.new("RGB", (32, 32), (40, 120, 200)).save(src)

        def seed(case_id, note=None, vl_fail=False):
            case = cases[case_id]
            fields = smoke_artifacts.keep(case_id, [src], "pass", None,
                                          at="2026-12-07T05:00:00-06:00",
                                          ledger_file=ledger_file)
            fields["request"] = {"prompt": "a brass compass", "negative": None,
                                 "seed": 4242, "size": [512, 512],
                                 "workflow": case.workflows[0], "models": [],
                                 "settings": {}}
            entry = {"at": "2026-12-07T05:00:00-06:00", "by": None, "machine": "e2e",
                     "profile": "rtx3080-16gb", "verdict": "pass", "seconds": 9.0,
                     "vram_mib": 8000, "fingerprint": case.fingerprint,
                     "measurements": {"saturation": 0.8}, "problems": [],
                     "notProven": [], **fields}
            if vl_fail:
                entry["review"] = {
                    "at": "2026-12-07T05:05:00-06:00",
                    "fingerprint": case.fingerprint,
                    "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                    "outcome": "fail",
                    "answers": {"performed": True, "looks_correct": False, "clear": True},
                    "explanation": "The compass is square, not round."}
            smoke_ledger.record(case_id, entry, ledger_file)
            return entry

        entry_a = seed("workflow:qwen-int8-edit", note="The card's corner is clipped.")
        entry_b = seed("workflow:klein-base-4b-edit", note="The corner is clipped here too.")
        entry_c = seed("workflow:klein-base-4b", vl_fail=True)
        entry_d = seed("workflow:proportion-fix", note="The middle does not match the edges.")
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, "workflow:qwen-int8-edit",
                        "", flagged=True, by="Vira", entry=entry_a)
        smoke_notes.add(notes_doc, "workflow:klein-base-4b-edit",
                        "", flagged=True, by="Vira", entry=entry_b)
        smoke_notes.add(notes_doc, "workflow:klein-base-4b",
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_c)
        smoke_notes.add(notes_doc, "workflow:proportion-fix",
                        "", flagged=True, by="Vira", entry=entry_d)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-review-head")
            assert "Reviewing · 4 to go" in pg.locator(".smoke-review-head").inner_text()
            pg.locator(".smoke-review-head button", has_text="In groups").click()
            pg.locator("details.smoke-review-group").first.wait_for()
            for _ in range(24):
                if pg.locator("details.smoke-review-group").count() == 3:
                    break
                pg.wait_for_timeout(250)
            assert pg.locator("details.smoke-review-group").count() == 3

            def cards():
                return pg.eval_on_selector_all(
                    "details.smoke-review-group",
                    """els => els.map(d => { const r = d.getBoundingClientRect();
                       return { group: d.getAttribute('data-group'), open: d.open,
                                top: r.top, bottom: r.bottom }; })""")

            def card(key):
                return pg.locator(f'details.smoke-review-group[data-group="{key}"]')

            def members_of(key):
                return card(key).locator(".smoke-row[data-case]").evaluate_all(
                    "els => els.map(e => e.getAttribute('data-case'))")

            def presented(key):
                # The named group's card stands open with its head in
                # the viewport — the working surface, presented.
                for _ in range(24):
                    vh = pg.evaluate("window.innerHeight")
                    hit = [c for c in cards() if c["group"] == key]
                    if hit and hit[0]["open"] and hit[0]["top"] >= 0 \
                            and hit[0]["top"] < vh and hit[0]["bottom"] > 0:
                        return True
                    pg.wait_for_timeout(250)
                return False

            def rows():
                return {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}

            order = [c["group"] for c in cards()]
            g1, g2, g3 = order
            assert cards()[0]["open"], "the first group does not start open"

            # Pass 1 — flag the first group, with no words: the
            # flag lands on every member, the acted card shuts, and
            # the second group presents itself. Flag-only, because
            # words would make it a note — and a note is the review
            # (issue #693), which would take the group out of the
            # queue this step is walking; a flag is not a verdict,
            # so the group stands for pass 3 to come back to.
            first = card(g1)
            m1 = members_of(g1)
            assert m1, "the first group shows no members to act on"
            first.locator("button", has_text="Leave it on all").click()
            for _ in range(24):
                got = rows()
                if all(any(n["flagged"] and not n["text"]
                           for n in got[c]["notes"]) for c in m1):
                    break
                pg.wait_for_timeout(250)
            got = rows()
            assert all(any(n["flagged"] and not n["text"]
                           for n in got[c]["notes"]) for c in m1), \
                "the group's wordless flag never landed on every member"
            assert all(got[c]["person_fail"] is None for c in m1), \
                "the group's flag alone stood as a member's fail verdict"
            assert all(got[c]["review"] is None for c in m1), \
                "the group's flag alone marked a member reviewed"
            assert presented(g2), \
                f"after the group flag/comment, the next group does not present itself: {cards()}"
            assert [c for c in cards() if c["group"] == g1][0]["open"] is False, \
                "the acted group still stands open after its act"

            # Pass 2 — mark the presented group reviewed: it leaves
            # the queue, and the third group presents itself. The
            # card's going is polled, not read off the back of the
            # records wait: the store shows the review the moment
            # the write lands, a breath before the page's own
            # re-render takes the card away.
            second = card(g2)
            m2 = members_of(g2)
            assert m2, "the second group shows no members to act on"
            second.locator("button", has_text="Mark the group reviewed").click()
            for _ in range(24):
                got = rows()
                if all(got[c]["review"] is not None for c in m2):
                    break
                pg.wait_for_timeout(250)
            got = rows()
            assert all(got[c]["review"] is not None for c in m2), \
                "the group's reviews never landed on every member"
            for _ in range(24):
                if pg.locator(f'details.smoke-review-group[data-group="{g2}"]').count() == 0:
                    break
                pg.wait_for_timeout(250)
            assert pg.locator(f'details.smoke-review-group[data-group="{g2}"]').count() == 0, \
                "the reviewed group still stands in the node"
            assert presented(g3), \
                f"after the group review, the next group does not present itself: {cards()}"

            # Pass 3 — skip the presented group: it sinks to the
            # back of the queue, and the stand wraps to the head —
            # the first group presents itself again.
            third = card(g3)
            m3 = members_of(g3)
            assert m3, "the third group shows no members to act on"
            third.locator("button", has_text="Skip the group").click()
            for _ in range(24):
                got = rows()
                if all(got[c]["skip"] is not None for c in m3):
                    break
                pg.wait_for_timeout(250)
            got = rows()
            assert all(got[c]["skip"] is not None for c in m3), \
                "the group's skips never landed on every member"
            assert presented(g1), \
                f"after the group skip, the head group does not present itself: {cards()}"
            pg.screenshot(path=str(shots / "59-smoke-review-group-advance.png"), full_page=True)
            # Leave the arrangement as the steps after this one
            # find it on the main run: one at a time.
            pg.locator(".smoke-review-head button", has_text="One at a time").click()
            pg.locator(".smoke-review-item").wait_for()
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke review group advance: after a group flag, review or skip, the next group presents itself open and in view", smoke_review_group_advance)

    def smoke_review_known_issue():
        # Known issues (issue #622), in real mode against this step's
        # own seeded ledger: three cases need eyes. In the review
        # mode, an issue attaches to the standing case by number and
        # the case parks — it leaves the queue, the mode advances,
        # the verdict line names it as a known issue, and the
        # landing's Known issues pool holds it, honestly counted.
        # Un-parking from the pool returns it to the queue. Then,
        # grouped by method, the same issue attaches to a whole group
        # at once and the group parks: every member carries its own
        # known-issue record in the store.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-known-"))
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

        entry_a = seed("workflow:klein-base-4b", "pass", review={
            "at": "2026-12-07T05:05:00-06:00",
            "fingerprint": cases["workflow:klein-base-4b"].fingerprint,
            "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
            "outcome": "fail",
            "answers": {"performed": True, "looks_correct": False, "clear": True},
            "explanation": "The compass is square, not round."})
        entry_b = seed("workflow:qwen-int8-edit", "pass")
        entry_c = seed("workflow:klein-base-4b-edit", "pass")
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, "workflow:klein-base-4b",
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_a)
        smoke_notes.add(notes_doc, "workflow:qwen-int8-edit", "",
                        flagged=True, by="Vira", entry=entry_b)
        smoke_notes.add(notes_doc, "workflow:klein-base-4b-edit", "",
                        flagged=True, by="Vira", entry=entry_c)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            def rows_by_case():
                return {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}

            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()
            item = pg.locator(".smoke-review-item")
            item.wait_for()
            first = item.get_attribute("data-case")
            assert "Case 1 of 3" in pg.locator(".smoke-review-progress").inner_text()

            # Attach an issue to the standing case, by number, from
            # its record: the record gains the issue, and the park
            # stands offered.
            known = item.locator(".smoke-known")
            known.locator("input[data-field='known-number']").fill("607")
            known.locator("input[data-field='known-title']").fill(
                "Proportion measurer degenerates on real renders")
            known.locator("button", has_text="Attach issue").click()
            for _ in range(24):
                row = rows_by_case()[first]
                if row["known"] and [i["number"] for i in row["known"]["issues"]] == [607]:
                    break
                pg.wait_for_timeout(250)
            row = rows_by_case()[first]
            assert row["known"] and [i["number"] for i in row["known"]["issues"]] == [607], row
            assert row["known"]["issues"][0]["title"].startswith("Proportion measurer"), row
            assert row["known"]["issues"][0]["by"] == "E2E", row

            # Park it: the mode advances to the next case, and the
            # parked one is out of the queue — two to go.
            for _ in range(24):
                if item.locator(".smoke-known button", has_text="Park as a known issue").count():
                    break
                pg.wait_for_timeout(250)
            item.locator(".smoke-known button", has_text="Park as a known issue").click()
            for _ in range(24):
                if item.get_attribute("data-case") != first and \
                        "Case 1 of 2" in pg.locator(".smoke-review-progress").inner_text():
                    break
                pg.wait_for_timeout(250)
            assert item.get_attribute("data-case") != first, "parking did not advance the mode"
            assert "Case 1 of 2" in pg.locator(".smoke-review-progress").inner_text()
            row = rows_by_case()[first]
            assert row["known"]["parked"] is not None, row

            # The verdict line names the parked case as a known
            # issue, the node's head counts the two left, and the
            # Known issues pool holds the parked one.
            assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()
            verdict = pg.locator(".smoke-verdict").inner_text()
            assert "2 need your eyes" in verdict and "1 known issue" in verdict, verdict

            def band_cases(key):
                return pg.eval_on_selector_all(
                    f'details.smoke-band[data-group="queue:{key}"] .smoke-row',
                    "els => els.map(e => e.dataset.case)")

            assert band_cases("known") == [first], band_cases("known")

            # Un-park it from its record in the pool: it returns to
            # the queue, and the pool leaves the page.
            band = pg.locator('details.smoke-band[data-group="queue:known"]')
            if band.evaluate("d => d.open") is False:
                band.locator(":scope > summary").click()
            prow = pg.locator(f'details.smoke-band[data-group="queue:known"] '
                              f'.smoke-row[data-case="{first}"]')
            fold = prow.locator("details.smoke-member")
            if fold.evaluate("d => d.open") is False:
                fold.locator(":scope > summary").click()
            prow.locator(".smoke-known button", has_text="Un-park").click()
            for _ in range(24):
                if rows_by_case()[first]["known"]["parked"] is None:
                    break
                pg.wait_for_timeout(250)
            assert rows_by_case()[first]["known"]["parked"] is None
            for _ in range(24):
                if "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text() \
                        and pg.locator('details.smoke-band[data-group="queue:known"]').count() == 0:
                    break
                pg.wait_for_timeout(250)
            assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()
            assert pg.locator('details.smoke-band[data-group="queue:known"]').count() == 0, \
                "the Known issues pool stands with nothing parked"

            # Grouped by method: attach one issue to the whole edit
            # group, then park the group — every member carries its
            # own record, and the group leaves the queue whole.
            pg.locator(".smoke-review-item").wait_for()
            pg.locator(".smoke-review-head button", has_text="In groups").click()
            pg.locator("details.smoke-review-group").first.wait_for()
            for _ in range(24):
                if pg.locator("details.smoke-review-group").count() == 2:
                    break
                pg.wait_for_timeout(250)
            edit = pg.locator("details.smoke-review-group", has_text="2 cases").first
            if edit.evaluate("d => d.open") is False:
                edit.locator(":scope > summary").click()
            edit.locator("input[data-field^='group-issue-']").first.fill("608")
            edit.locator("button", has_text="Attach to all 2").click()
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
            edit.locator("button", has_text="Park the group").click()
            for _ in range(24):
                rows = rows_by_case()
                if all(rows[c]["known"]["parked"] is not None for c in members):
                    break
                pg.wait_for_timeout(250)
            for cid in members:
                assert rows_by_case()[cid]["known"]["parked"] is not None, rows_by_case()[cid]
            for _ in range(24):
                if pg.locator("details.smoke-review-group").count() == 1:
                    break
                pg.wait_for_timeout(250)
            assert pg.locator("details.smoke-review-group").count() == 1, \
                "the parked group is still in the queue"
            verdict = pg.locator(".smoke-verdict").inner_text()
            assert "1 need your eyes" in verdict and "2 known issues" in verdict, verdict
            assert set(band_cases("known")) == set(members), band_cases("known")
            pg.screenshot(path=str(shots / "59-smoke-known-issue.png"), full_page=True)
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke review known issue: attach + park leaves the queue but stays counted, un-park returns it, group park stamps members", smoke_review_known_issue)

    def smoke_review_dispositioned_stands_down():
        # Dispositioned cases stand down (issue #695), in real mode
        # against this step's own seeded ledger: three cases need
        # eyes — one on the VL review's flag alone, one on a person's
        # outstanding flag, one on both. Resolving the first case's
        # VL flag with a filed-issue disposition takes it out of the
        # queue into the Dispositioned pool: the verdict line names
        # it, its face and record carry the disposition, and it stays
        # in the browse view under its category. Resolving the third
        # case's VL flag changes nothing — the person's flag is still
        # outstanding, so the case stays in the queue. Then the first
        # case's fresh run lands, flagged again by a new review, and
        # the case is back in the queue on its own merits.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-dispositioned-"))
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
        entry_b = seed(B, "2026-12-07T05:00:00-06:00")
        entry_c = seed(C, "2026-12-07T05:00:00-06:00", "2026-12-07T05:05:00-06:00")
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, A,
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_a)
        smoke_notes.add(notes_doc, B, "",
                        flagged=True, by="Vira", entry=entry_b)
        smoke_notes.add(notes_doc, C,
                        "VL review flagged this result — the reviewing model answered No.",
                        flagged=True, by="VL review", entry=entry_c)
        smoke_notes.add(notes_doc, C, "",
                        flagged=True, by="Vira", entry=entry_c)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        def vl_note_id(case_id):
            doc = json.loads((td / "smoke-notes.json").read_text(encoding="utf-8"))
            return next(n["id"] for n in doc["cases"][case_id] if n.get("by") == "VL review")

        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()

            def band_cases(key):
                return pg.eval_on_selector_all(
                    f'details.smoke-band[data-group="queue:{key}"] .smoke-row',
                    "els => els.map(e => e.dataset.case)")

            # Resolve A's VL flag with a filed-issue disposition, the
            # burn-down's own act, through the same endpoint the
            # page's Mark done posts to.
            status, _ = r.api(f"/smoke/notes/{vl_note_id(A)}/resolve",
                              {"case": A, "resolution":
                               "Filed as issue #682 — the fault is understood, its fix "
                               "is in flight, and this case re-runs when it lands."})
            assert status == 200, status
            pg.reload()
            pg.wait_for_selector(".smoke-verdict")

            # A is out of the queue; the verdict line names the
            # stand-down, and the Dispositioned pool holds A alone.
            assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()
            verdict = pg.locator(".smoke-verdict").inner_text()
            assert "2 need your eyes" in verdict and "1 dispositioned" in verdict, verdict
            assert band_cases("dispositioned") == [A], band_cases("dispositioned")

            # A's face in the pool says it stands down, and its record
            # quotes the disposition account.
            band = pg.locator('details.smoke-band[data-group="queue:dispositioned"]')
            if band.evaluate("d => d.open") is False:
                band.locator(":scope > summary").click()
            a_row = pg.locator(f'details.smoke-band[data-group="queue:dispositioned"] '
                               f'.smoke-row[data-case="{A}"]')
            assert "waits for its re-run" in a_row.inner_text(), a_row.inner_text()
            fold = a_row.locator("details.smoke-member")
            if fold.evaluate("d => d.open") is False:
                fold.locator(":scope > summary").click()
            record_text = a_row.inner_text()
            assert "Dispositioned" in record_text and "issue #682" in record_text, record_text

            # A stays in the browse view under its category: open the
            # counts, tap Needs a look, and A's row stands there.
            pg.locator("button.smoke-bar").click()
            pg.locator("button.chip", has_text="Needs a look").click()
            pg.wait_for_selector(".smoke-browse-head")
            assert pg.locator(f'.smoke-row[data-case="{A}"]').count() == 1
            pg.locator("button.smoke-queue-btn", has_text="Review queue").click()
            pg.wait_for_selector(".smoke-review-head")

            # Resolving C's VL flag changes nothing: Vira's own flag
            # on C is still outstanding, so C stays in the queue and
            # out of the Dispositioned pool.
            status, _ = r.api(f"/smoke/notes/{vl_note_id(C)}/resolve",
                              {"case": C, "resolution":
                               "Filed as issue #682 — same fault as the case above."})
            assert status == 200, status
            pg.reload()
            pg.wait_for_selector(".smoke-verdict")
            assert "Reviewing · 2 to go" in pg.locator(".smoke-review-head").inner_text()
            assert band_cases("dispositioned") == [A], band_cases("dispositioned")
            browser = pg.locator("details.smoke-review-browser")
            if browser.evaluate("d => d.open") is False:
                browser.locator(":scope > summary").click()
            assert pg.locator(".smoke-review-jump").count() == 2, \
                pg.locator(".smoke-review-jump").all_inner_texts()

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
            pg.wait_for_selector(".smoke-verdict")
            assert "Reviewing · 3 to go" in pg.locator(".smoke-review-head").inner_text()
            assert pg.locator('details.smoke-band[data-group="queue:dispositioned"]').count() == 0, \
                "the Dispositioned pool stands with nothing dispositioned"
            pg.screenshot(path=str(shots / "63-smoke-dispositioned.png"), full_page=True)
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke review dispositioned: a resolved VL flag stands the case down to the Dispositioned pool, an outstanding person flag keeps its case queued, a fresh flagged run returns", smoke_review_dispositioned_stands_down)

    def smoke_review_stale_waits():
        # A stale case waits for its run, not a review (issue #646),
        # in real mode against this step's own seeded ledger: two
        # cases whose last runs were recorded under a shape of the
        # case that no longer stands — one passed, one the checks
        # failed — each carrying a person's outstanding flag. Neither
        # stands in the review queue, the entry card or the eyes
        # count; both stand in the Out of date band, counted there
        # and in the still-to-run figure. Then the passed one's fresh
        # run lands and still needs eyes (the VL review fails it, and
        # the flag left on the case is still outstanding): it enters
        # the queue, alone — the still-stale failure stays out.
        from PIL import Image

        from depthdriver.smoke import artifacts as smoke_artifacts
        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import ledger as smoke_ledger
        from depthdriver.smoke import notes as smoke_notes

        cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-stale-"))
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
        entry_d = seed("workflow:qwen-int8-edit", "pass", old)
        entry_e = seed("workflow:guide-redraw", "fail", old)
        notes_doc = smoke_notes.load(td / "smoke-notes.json")
        smoke_notes.add(notes_doc, "workflow:qwen-int8-edit",
                        "The card's corner is clipped.",
                        flagged=True, by="Vira", entry=entry_d)
        smoke_notes.add(notes_doc, "workflow:guide-redraw", "This one came out blank.",
                        flagged=True, by="Vira", entry=entry_e)
        smoke_notes.save(notes_doc, td / "smoke-notes.json")

        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            rows = {row["case"]: row for row in r.api("/smoke")[1]["workflows"]}
            d, e = rows["workflow:qwen-int8-edit"], rows["workflow:guide-redraw"]
            assert d["state"] == "stale" and d["flagged"] == 1, d
            assert e["state"] == "stale" and e["flagged"] == 1, e
            assert e["proof_failed"] is False, \
                "a stale failure read as proven on current evidence"

            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            verdict = pg.locator(".smoke-verdict").inner_text()
            assert "need your eyes" not in verdict, verdict
            assert pg.locator(".smoke-review-node").count() == 0, \
                "the review node stands for cases that are only stale"

            def band_cases(key):
                return pg.eval_on_selector_all(
                    f'details.smoke-band[data-group="queue:{key}"] .smoke-row',
                    "els => els.map(e => e.dataset.case)")

            assert set(band_cases("stale")) == {"workflow:qwen-int8-edit",
                                                "workflow:guide-redraw"}, \
                band_cases("stale")
            assert band_cases("reviewed") == [] and band_cases("known") == [], \
                "a stale case stands in a queue pool"

            # The header counts them as what they are: Out of date —
            # not Needs a look.
            if pg.locator(".smoke-fields").is_hidden():
                pg.locator("button.smoke-bar").click()
            chips = pg.inner_text(".smoke-filters")
            assert "Out of date · 2" in chips, chips
            assert "Needs a look · 0" in chips, chips

            # The fresh run lands for the edit case and still needs
            # eyes: the VL review fails it, and the flag left on the
            # case is still outstanding. It enters the queue — alone;
            # the still-stale failure stays out.
            case_d = cases["workflow:qwen-int8-edit"]
            seed("workflow:qwen-int8-edit", "pass", case_d.fingerprint, review={
                "at": "2026-12-07T06:05:00-06:00",
                "fingerprint": case_d.fingerprint,
                "workflow": "qwen3-vl-int8", "model": "qwen3vl-int8.gguf",
                "outcome": "fail",
                "answers": {"performed": True, "looks_correct": False, "clear": True},
                "explanation": "The compass is square, not round."})
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-review-item")
            assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()
            verdict = pg.locator(".smoke-verdict").inner_text()
            assert "1 need your eyes" in verdict, verdict
            item = pg.locator(".smoke-review-item")
            item.wait_for()
            assert item.get_attribute("data-case") == "workflow:qwen-int8-edit"
            assert "Case 1 of 1" in pg.locator(".smoke-review-progress").inner_text()
            assert "Reviewing · 1 to go" in pg.locator(".smoke-review-head").inner_text()
            pg.screenshot(path=str(shots / "60-smoke-stale-queue.png"), full_page=True)
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke review queue: a stale case waits for its run, not a review; the fresh run that still flags queues it", smoke_review_stale_waits)

    def smoke_browse_passed_and_find():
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
        import datetime

        from depthdriver.smoke import cases as smoke_cases
        from depthdriver.smoke import notes as smoke_notes

        all_cases = {c.id: c for c in smoke_cases.derive_cases()}
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-browse-"))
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

        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            data = r.api("/smoke")[1]
            rows = {row["case"]: row for row in data["workflows"]}
            all_rows = (data["workflows"] + data["actions"]
                        + (data.get("territory") or []) + (data.get("ops") or []))

            def bucket(rw):
                # The one bucketing, mirrored (smoke_categories.js):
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
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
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
            browser.locator(":scope > summary").click()
            jump = pg.locator(".smoke-review-jump", has_text=rows[d.id]["label"])
            jump.click()
            item = pg.locator(".smoke-review-item")
            for _ in range(24):
                if item.get_attribute("data-case") == d.id:
                    break
                pg.wait_for_timeout(250)
            assert item.get_attribute("data-case") == d.id
            head = item.locator(".smoke-head")
            head_badges = head.locator(".badge")
            assert head_badges.count() == 1, head_badges.all_inner_texts()
            assert "needs a look" in head_badges.first.inner_text().lower()
            assert "vl review: needs a look" in head.inner_text().lower(), \
                head.inner_text()

            # The verdict's passing clause is the door (issue #655):
            # tapping it stands the browse view on the passed cases,
            # their method folds open, both faces on show.
            pg.locator(".smoke-verdict-link").click()
            pg.wait_for_selector(".smoke-browse-head")
            head_text = pg.locator(".smoke-browse-head").inner_text()
            assert "Passed" in head_text, head_text
            folds = pg.locator("details.verify-group")
            assert folds.count() >= 1, "the passed browse stands no method folds"
            for i in range(folds.count()):
                assert folds.nth(i).evaluate("d => d.open"), \
                    "a single-category browse fold stands shut"
            a_row = pg.locator(f'.smoke-row[data-case="{a.id}"]')
            assert a_row.locator(".smoke-head .badge").count() == 1
            assert "passed" in a_row.locator(".smoke-head .badge").first.inner_text().lower()
            pg.screenshot(path=str(shots / "62-smoke-browse-passed.png"), full_page=True)

            # The find (the audit's J3): typing the other pass's
            # model narrows the catalogue to it alone, the count on
            # the control says so, and Clear restores the set.
            n = len(passed_rows)
            find = pg.locator('[data-field="smoke-find"]')
            find.fill("qwen")
            for _ in range(24):
                if pg.locator(".smoke-find-count").inner_text() == f"1 of {n}":
                    break
                pg.wait_for_timeout(250)
            assert pg.locator(".smoke-find-count").inner_text() == f"1 of {n}", \
                pg.locator(".smoke-find-count").inner_text()
            assert pg.locator(f'.smoke-row[data-case="{b.id}"]').count() == 1
            assert pg.locator(f'.smoke-row[data-case="{a.id}"]').count() == 0
            pg.locator(".smoke-browse-head button", has_text="Clear").click()
            for _ in range(24):
                if pg.locator(".smoke-find-count").inner_text() == f"{n} of {n}":
                    break
                pg.wait_for_timeout(250)
            assert pg.locator(f'.smoke-row[data-case="{a.id}"]').count() == 1
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke browse: passed viewable from the verdict, one badge per face, the find narrows the catalogue", smoke_browse_passed_and_find)

    def smoke_status_states():
        # The one-glance status (issue #581), in real mode, derived
        # from the watch's own record beside this step's ledger: owed
        # work with no watch reads Blocked, with its remedy standing at
        # the top of the body; a live watch on a case reads Running and
        # names the case; the same watch between cases reads Waiting;
        # and a ledger with nothing owed reads Complete. The header's
        # server ticker is exercised here too: it is a popout expander,
        # and this machine has no generation server, so its detail
        # reads Not connected.
        import datetime

        from depthdriver.smoke import cases as smoke_cases

        all_cases = smoke_cases.derive_cases()
        td = Path(tempfile.mkdtemp(prefix="dd-e2e-status-"))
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
        prev_smoke_file = os.environ.get("DD_SMOKE_FILE")
        os.environ["DD_SMOKE_FILE"] = str(ledger_file)
        try:
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector('.smoke-status[data-status="blocked"]')
            assert "blocked" in pg.locator(".smoke-status-word").inner_text().lower()
            notice = pg.locator(".smoke-blocked").inner_text()
            assert "dd smoke --watch" in notice, notice
            # One name names one number (issue #662): the status
            # sentence spends the watcher's owed count in its own
            # words — "owed a run" — and never in the verdict
            # line's "still to run", which names the partition's
            # smaller subset on the same screen.
            status_line = pg.locator(".smoke-status-line").inner_text()
            assert "owed a run" in status_line, status_line
            assert "still to run" not in status_line, status_line
            assert "still to run" in pg.locator(".smoke-verdict").inner_text()
            pg.screenshot(path=str(shots / "58-smoke-status-blocked.png"), full_page=True)

            write_lock({"kind": "running", "case": one.id, "label": one.label, "since": now})
            pg.reload()
            pg.wait_for_selector('.smoke-status[data-status="running"]')
            line = pg.locator(".smoke-status-line").inner_text()
            assert one.label in line, line
            assert pg.locator(".smoke-blocked").count() == 0, "a running page carries the blocked notice"

            write_lock({"kind": "waiting", "since": now})
            pg.reload()
            pg.wait_for_selector('.smoke-status[data-status="waiting"]')
            waiting_line = pg.locator(".smoke-status-line").inner_text()
            assert "waiting for a quiet moment" in waiting_line, waiting_line
            assert "owed a run" in waiting_line, waiting_line
            assert "still to run" not in waiting_line, waiting_line

            write_ledger({c.id: entry(c) for c in all_cases if not c.skip})
            pg.reload()
            pg.wait_for_selector('.smoke-status[data-status="complete"]')
            assert "complete" in pg.locator(".smoke-status-word").inner_text().lower()
            pg.screenshot(path=str(shots / "58b-smoke-status-complete.png"), full_page=True)

            # The ticker's popout: closed until tapped, carrying the
            # detail behind its words, closed by a second tap.
            ticker = pg.locator("#comfy-ticker")
            ticker.wait_for(state="visible")
            assert pg.locator("#comfy-popout").is_hidden(), "the ticker popout starts open"
            ticker.click()
            pop = pg.locator("#comfy-popout")
            assert pop.is_visible(), "tapping the ticker did not open its popout"
            assert "Not connected" in pop.inner_text(), pop.inner_text()
            assert ticker.get_attribute("aria-expanded") == "true"
            pg.screenshot(path=str(shots / "58c-ticker-popout.png"))
            ticker.click()
            assert pg.locator("#comfy-popout").is_hidden(), "a second tap did not close the popout"
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
        finally:
            if prev_smoke_file is None:
                os.environ.pop("DD_SMOKE_FILE", None)
            else:
                os.environ["DD_SMOKE_FILE"] = prev_smoke_file
            shutil.rmtree(td, ignore_errors=True)
    r.step("smoke status: blocked, running, waiting, complete — and the ticker popout", smoke_status_states)

    def real_smoke_inputs():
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
        data = r.api("/smoke")[1]
        rows = {row["id"]: row for row in data["workflows"]}
        edit = rows["qwen-int8-edit"]
        assert edit["entry"]["inputs"][0]["role"] == "The test card", edit["entry"].get("inputs")
        assert edit["entry"]["inputs"][0]["exists"], "the kept test card is not on disk"
        assert "inputs" not in rows["guide-redraw"]["entry"], "the old entry grew an inputs record"
        pg.goto(base + "/#/smoke")
        pg.wait_for_selector(".smoke-verdict")
        smoke_browse_all(pg)
        pg.wait_for_selector("details.verify-group")
        pg.evaluate("document.querySelectorAll('details.verify-group, details.smoke-group').forEach(d => { d.open = true; })")
        group = pg.locator("details.smoke-group", has=pg.locator('[data-case="workflow:qwen-int8-edit"]'))
        assert group.count() == 1, "the two edit cases are not in one comparison group"
        assert group.locator('[data-case="workflow:klein-base-4b-edit"]').count() == 1, \
            "the second edit case is not in the same group"
        # The page updates itself on a beat, so the group can be
        # replaced — or caught with its fold not yet restored — between
        # opening it and reading it; locate it again and retry, the way
        # the refine group below rides out the same beat.
        ask_text = ""
        for attempt in range(3):
            group = pg.locator("details.smoke-group", has=pg.locator('[data-case="workflow:qwen-int8-edit"]'))
            group.evaluate("d => { d.open = true; }")
            ask_text = group.locator(".smoke-ask").inner_text()
            if "What they were all given" in ask_text:
                break
            pg.wait_for_timeout(300)
        assert "What they were all given" in ask_text, \
            "the group shows no shared input area"
        assert group.locator(".smoke-ask .smoke-input img").count() == 1, \
            "the group's shared test card is not shown exactly once"
        assert group.locator(".smoke-row .smoke-input").count() == 0, \
            "a grouped row repeats the shared input"
        # The card loads lazily, like every kept output on the page:
        # bring it on screen and let it arrive before judging it. The
        # page updates itself on a beat, so the group can be replaced
        # mid-gesture — locate the picture again and retry, the way the
        # smoke save step rides out the same beat.
        loaded = False
        for attempt in range(3):
            card = group.locator(".smoke-ask .smoke-input img")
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
                                     has=pg.locator('[data-case="workflow:qwen-int8-edit"]'))
            if loaded:
                break
        assert loaded, "the test card picture did not load"
        # The two refine cases share one ask too (the same silhouette
        # and mesh), so their inputs also show once, at their group.
        # The page updates itself on a beat, so the group can be
        # replaced — or caught with its fold not yet restored — between
        # opening it and reading it; locate it again and retry, like
        # the card load above.
        refine_text = ""
        rgroup = None
        for attempt in range(3):
            rgroup = pg.locator("details.smoke-group", has=pg.locator('[data-case="workflow:hi3d-int8"]'))
            assert rgroup.count() == 1, "the refine cases are not in one comparison group"
            rgroup.evaluate("d => { d.open = true; }")
            refine_text = rgroup.locator(".smoke-ask").inner_text()
            if "What they were all given" in refine_text:
                break
            pg.wait_for_timeout(300)
        assert "What they were all given" in refine_text, \
            "the refine group shows no shared input area"
        assert rgroup.locator(".smoke-ask .smoke-input").count() == 2, \
            "the refine group does not show both shared inputs"
        assert "The mesh it worked on" in refine_text, \
            "the refine group does not name the shared mesh input"
        assert rgroup.locator(".smoke-row .smoke-input").count() == 0, \
            "a grouped refine row repeats the shared inputs"
        guide = pg.locator('[data-case="workflow:guide-redraw"]')
        # The missing-inputs wording is part of the run's record, which
        # sits behind the case's own fold now: open it to read it.
        guide.evaluate("el => el.querySelectorAll('details.smoke-member').forEach(d => { d.open = true; })")
        assert "The reference media wasn't recorded for this run" in guide.inner_text(), \
            "the pre-recording run does not word its missing inputs"
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(shots / "56-real-smoke-inputs.png"))
        # Leave the page on Home, where the next step expects to start:
        # it navigates to the Smoke page itself, and a hash-only "goto"
        # from the Smoke page would not even reload it — the comparison
        # step would read this step's payload until the next live beat.
        pg.goto(base + "/")
        pg.wait_for_selector("a.start-row")
    r.step("real mode: the Smoke page shows what each run was given, beside what it made", real_smoke_inputs)

    def real_smoke_compare():
        # A real ledger with two still runs in it, seeded through the
        # ledger's own DD_SMOKE_FILE override, with fingerprints taken
        # from the case definitions so the runs read as fresh passes.
        # The two models were asked the same thing, so their kept outputs
        # must sit side by side in one comparison group, under the shared
        # ask shown once.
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
                # The first run kept a second output too: the browse
                # view's glance shows a member's first kept output
                # only (issue #584) — the whole set stands in its
                # record, asserted below.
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
        os.environ["DD_SMOKE_FILE"] = str(home / "smoke.json")
        try:
            data = r.api("/smoke")[1]
            rows = {row["id"]: row for row in data["workflows"]}
            for c in stills:
                assert rows[c.workflows[0]]["state"] == "pass", "the seeded run does not read as a pass"
                assert rows[c.workflows[0]]["ask"] == rows[stills[0].workflows[0]]["ask"], \
                    "the two still cases do not carry the same ask"
            # Start from Home, like the steps before this one leave the
            # page: a goto to the Smoke address from the Smoke page itself
            # (where a failed earlier step may have left it) is a no-op
            # that keeps the old ledger's render on screen, and this step
            # would read that render instead of its own seeded one.
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            smoke_browse_all(pg)
            grp = pg.locator('details.smoke-group[data-group="kind:still/compare:1"]')
            pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]')
            assert grp.evaluate("d => d.open"), "the still comparison group does not start open"
            # The glance (issue #584): each cell shows its member's
            # FIRST kept output only — the first still kept two, and
            # its cell counts the second in small print instead of
            # stacking it in the grid; the whole set stands in the
            # member's record, asserted below. (The glance picture is
            # the cell's own child; the record's copies sit inside its
            # fold, so the selector stays out of the fold.)
            imgs = grp.locator(".compare-grid .compare-cell > a > img.smoke-img")
            assert imgs.count() == 2, f"the two kept outputs are not side by side ({imgs.count()} images)"
            pg.wait_for_function(
                "[...document.querySelectorAll('.compare-grid .compare-cell > a > img')]"
                ".every(i => i.complete && i.naturalWidth > 0)")
            first_cell = grp.locator(f'[data-case="workflow:{stills[0].workflows[0]}"]')
            assert first_cell.count() == 1, "the first still's cell is not in the group"
            assert "1 more in its record" in first_cell.inner_text(), \
                "the multi-output member does not count its remaining output"
            first_cell.evaluate(
                "el => el.querySelectorAll('details.smoke-member').forEach(d => { d.open = true; })")
            assert first_cell.locator("details.smoke-member img.smoke-img").count() == 2, \
                "the member's record does not carry the whole of what its run made"
            assert grp.locator(".smoke-ask").inner_text().count("red glass potion bottle") == 1, \
                "the shared ask is not shown exactly once above the grid"
            assert grp.locator(".smoke-row").count() >= 2, "the members themselves are not in the group"
            # The page updates itself on a beat, so the located group can
            # be replaced mid-gesture; locate it again and retry, like the
            # other steps that touch the live page.
            for attempt in range(3):
                try:
                    grp.scroll_into_view_if_needed()
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    pg.wait_for_timeout(300)
                    grp = pg.locator('details.smoke-group[data-group="kind:still/compare:1"]')
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(shots / "43-real-smoke-compare.png"))
            wide = browser.new_context(viewport={"width": 1280, "height": 800})
            wpg = wide.new_page()
            wpg.on("pageerror", lambda e: r.errs.append("pageerror (wide): " + str(e)))
            wpg.goto(base + "/#/smoke")
            wpg.wait_for_selector(".smoke-verdict")
            smoke_browse_all(wpg)
            wpg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]')
            wpg.wait_for_function(
                "[...document.querySelectorAll('.compare-grid img')].every(i => i.complete && i.naturalWidth > 0)")
            wgrp = wpg.locator('details.smoke-group[data-group="kind:still/compare:1"]')
            for attempt in range(3):
                try:
                    wgrp.scroll_into_view_if_needed()
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    wpg.wait_for_timeout(300)
                    wgrp = wpg.locator('details.smoke-group[data-group="kind:still/compare:1"]')
            wpg.wait_for_timeout(300)
            wpg.screenshot(path=str(shots / "44-real-smoke-compare-wide.png"))
            wide.close()
        finally:
            os.environ.pop("DD_SMOKE_FILE", None)
    r.step("real mode: two models asked the same thing compare side by side on the Smoke page", real_smoke_compare)

    def real_smoke_foreign_inputs():
        # A words-only still group where one member's ledger entry was
        # recorded under a different shape of its case — a redefined
        # case, run anywhere — and kept a picture that shape was fed.
        # The group must not present that picture as what they were all
        # given: the shared area words the mismatch instead, and no
        # input picture renders anywhere in the group, the stale
        # member's own row included. The fresh members' entries are
        # marked current; the foreign one is not.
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
        os.environ["DD_SMOKE_FILE"] = str(home / "smoke.json")
        try:
            data = r.api("/smoke")[1]
            rows = {row["id"]: row for row in data["workflows"]}
            stale_wid = stills[2].workflows[0]
            assert rows[stale_wid]["state"] == "stale", "the foreign entry does not read stale"
            assert rows[stale_wid]["entry_current"] is False, "the foreign entry is marked current"
            assert rows[stills[0].workflows[0]]["entry_current"] is True, \
                "a fresh entry is not marked current"
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            smoke_browse_all(pg)
            pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]')
            grp = pg.locator('details.smoke-group[data-group="kind:still/compare:1"]')
            grp.evaluate("d => { d.open = true; }")
            ask_text = grp.locator(".smoke-ask").inner_text()
            assert "Fed words only — no input picture." in ask_text, \
                "the group does not word its feeding"
            assert "What they were all given" not in ask_text, \
                "the group presents a different shape's kept picture as what they were all given"
            assert "different shape of its test" in ask_text, \
                "the group does not word why the recorded inputs are not shown"
            assert grp.locator(".smoke-input").count() == 0, \
                "an input picture renders somewhere in the group"
            pg.screenshot(path=str(shots / "45-real-smoke-foreign-inputs.png"))
        finally:
            os.environ.pop("DD_SMOKE_FILE", None)
    r.step("real mode: a run recorded under a different shape of a case never lends its inputs to the group", real_smoke_foreign_inputs)

    def real_smoke_mixed_inputs():
        # The incident of 2026-12-07 (issue #298): a words-only still
        # group where one member's CURRENT entry carries an input the
        # ask never declared — a reference its setup auto-attached at
        # run time — while the other members' current entries record
        # that they were fed nothing. The group must not present that
        # one member's input as what they were all given: the shared
        # area words the disagreement instead, the fed member's own row
        # shows what that one was given, and the unfed rows show no
        # input at all.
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
        os.environ["DD_SMOKE_FILE"] = str(home / "smoke.json")
        try:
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
            pg.goto(base + "/")
            pg.wait_for_selector("a.start-row")
            pg.goto(base + "/#/smoke")
            pg.wait_for_selector(".smoke-verdict")
            smoke_browse_all(pg)
            pg.wait_for_selector('details.smoke-group[data-group="kind:still/compare:1"]')
            grp = pg.locator('details.smoke-group[data-group="kind:still/compare:1"]')
            grp.evaluate("d => { d.open = true; }")
            ask_text = grp.locator(".smoke-ask").inner_text()
            assert "Fed words only — no input picture." in ask_text, \
                "the group does not word its feeding"
            assert "What they were all given" not in ask_text, \
                "the group presents one member's input as what they were all given"
            assert "not all fed the same media" in ask_text, \
                "the group does not word that its runs were fed differently"
            assert grp.locator(".smoke-ask .smoke-input").count() == 0, \
                "an input picture renders in the group's shared area"
            fed_row = grp.locator(f'[data-case="workflow:{fed_wid}"]')
            # A member's record sits behind its own fold: expand the fed
            # member, as a person reading its record does, before reading
            # what its row shows.
            fed_row.evaluate("el => el.querySelectorAll('details.smoke-member').forEach(d => { d.open = true; })")
            assert "What this one was given" in fed_row.inner_text(), \
                "the fed member's own row does not show what it was given"
            assert fed_row.locator(".smoke-input").count() == 1, \
                "the fed member's row does not show exactly its one input"
            for c in stills[:2]:
                row = grp.locator(f'[data-case="workflow:{c.workflows[0]}"]')
                assert "What this one was given" not in row.inner_text(), \
                    "an unfed member's row claims an input"
                assert row.locator(".smoke-input").count() == 0, \
                    "an input picture renders on an unfed member's row"
            pg.screenshot(path=str(shots / "46-real-smoke-mixed-inputs.png"))
        finally:
            os.environ.pop("DD_SMOKE_FILE", None)
    r.step("real mode: one member's auto-attached input is that member's, never the group's", real_smoke_mixed_inputs)

    def real_smoke_note():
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
        # The steps before this one point the ledger env at their own
        # temp ledgers and pop it when they finish, leaving the backend
        # reading the default (empty) ledger: point it back at this
        # scenario's seeded ledger, whose entries these last two steps
        # stand on.
        os.environ["DD_SMOKE_FILE"] = str(seed_dir / "smoke.json")
        case = "workflow:guide-redraw"
        data = r.api("/smoke")[1]
        before = data["flagged"]
        brow = next(row for row in data["workflows"] if row["case"] == case)
        assert brow["state"] == "pass" and brow["person_fail"] is None, brow
        # The step before left the browser on the Smoke page reading its
        # own ledger, so go home first: a goto to the same address is a
        # no-op and would leave this step reading that ledger's render
        # (the trap the VL review step words for its own exit).
        pg.goto(base + "/")
        pg.wait_for_selector("a.start-row")
        pg.goto(base + "/#/smoke")
        pg.wait_for_selector(".smoke-verdict")
        smoke_browse_all(pg)
        pg.wait_for_selector("details.verify-group")
        pg.evaluate("""() => {
          document.querySelectorAll("details.verify-group:not([data-group='models']), details.smoke-group, details.smoke-member")
            .forEach(d => { d.open = true; });
        }""")
        row = pg.locator(f'.smoke-row[data-case="{case}"]')
        block = row.locator(".smoke-notes")
        box = block.locator('[data-field="note-new"]')
        assert box.count() == 1, "a row with a result does not offer the note form"
        assert block.locator("input[data-field='note-new-flag']").count() == 0, \
            "a passed case's note form still asks for a separate flag tick"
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
        save.click()
        # Wait for the note itself on the redrawn row, and read the
        # verdict through the API — the toast says the result stands
        # failed on the note and fades, so it is not the arbiter.
        pg.wait_for_selector("text=The checks passed this, but the pose is wrong.")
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
        assert "Person fail" in row.inner_text(), row.inner_text()
        # Marking the note done is the deliberate close-out: the
        # verdict lifts and the case is simply passed again. The
        # exchange runs as one script in a single turn, the way the
        # resolve step does it, so the live beat's redraws cannot cut
        # into it; the API poll is the arbiter.
        script = """(words) => {
          const row = [...document.querySelectorAll(".smoke-row")]
            .find((r) => r.textContent.includes("The checks passed this, but the pose is wrong."));
          if (!row) return "no row";
          row.querySelectorAll("details").forEach(d => { d.open = true; });
          let d = row.closest("details");
          while (d) { d.open = true; d = d.parentElement.closest("details"); }
          row.scrollIntoView();
          const li = [...row.querySelectorAll("ul.notes > li")]
            .find((n) => n.textContent.includes("The checks passed this, but the pose is wrong."));
          if (!li) return "no note line";
          const open = [...li.querySelectorAll("button")]
            .find((b) => b.textContent === "Mark done");
          if (!open) return "no Mark done button";
          open.click();
          const box = li.querySelector("textarea");
          if (!box) return "the form did not open";
          box.value = words;
          const confirm = [...li.querySelectorAll("button")]
            .find((b) => b.textContent === "Mark it done");
          if (!confirm) return "no confirm button";
          confirm.click();
          return "clicked";
        }"""
        landed = pg.evaluate(script, "Re-posed and re-run: it stands right now.")
        for _ in range(20):
            data = r.api("/smoke")[1]
            brow = next(row for row in data["workflows"] if row["case"] == case)
            if brow["person_fail"] is None:
                break
            pg.wait_for_timeout(500)
        assert brow["person_fail"] is None, \
            f"the marked-done note still stands as the verdict (resolve try: {landed})"
        assert brow["state"] == "pass", brow
        assert data["flagged"] == before, "closing the note out changed the flag count"
        pg.wait_for_selector("text=Addressed: Re-posed and re-run")
        # A draft in the fresh note box, typed while another note lands
        # through the API: the live beat rebuilds the row around it and
        # the words, the focus and the caret stay exactly as typed.
        box = row.locator('[data-field="note-new"]')
        box.click()
        box.fill("A draft that must not be lost")
        box.evaluate("el => el.setSelectionRange(el.value.length, el.value.length)")
        caret = box.evaluate("el => el.selectionStart")
        st, out = r.api("/smoke/notes", {"case": case, "text": "A second note, posted while a draft was being typed.", "flagged": False})
        assert st == 200, out
        pg.wait_for_selector("text=A second note, posted while a draft was being typed.", timeout=20000)
        assert box.input_value() == "A draft that must not be lost", "an update overwrote a half-typed note"
        assert box.evaluate("el => document.activeElement === el"), "the update stole focus from the note box"
        assert box.evaluate("el => el.selectionStart") == caret, "the update moved the caret in the note box"
        pg.keyboard.type(" — still typing")
        assert box.input_value() == "A draft that must not be lost — still typing", \
            "typing through the refresh lost or reordered words"
        pg.screenshot(path=str(shots / "57-real-smoke-note.png"), full_page=True)
    r.step("real mode: a note on a passed result is her fail verdict until marked done; a draft survives the live beat", real_smoke_note)

    def real_smoke_save_stays_put():
        # Saving a smoke note used to redraw the whole page (focus fell
        # to the page body) while the toast's room-making padded the view
        # by the scroll depth — the page leapt away and snapped back.
        # Scroll deep, save, and watch scroll, focus and the view's
        # padding for the toast's whole life. The leap is what is
        # measured: the sampled scroll may not wander (a leap away and a
        # snap back is a wide spread) nor end displaced by more than the
        # toast's own room (the padding allowance below). The raw scroll
        # number itself is not asserted to the pixel: the toast's
        # room-making (a few pixels of padding, itself asserted here)
        # plus the browser's scroll anchoring can settle it a few pixels
        # from where it started while the view the person is looking at
        # never moves — a constant few-pixel offset is that arithmetic,
        # not a leap.
        # This step lives in real mode since the F1 fix: the note box
        # it saves from exists only on a row with a result, so it drives
        # one of the seeded rows — the qwen edit case, inside its
        # comparison group — reached by opening every fold on the page
        # through the folds' own state: which fold a row happens to sit
        # in is the grouping machinery's business, not this step's.
        # (Home first, as in the note step: the browser is already on
        # the Smoke page, and a same-address goto would not reload it.)
        pg.goto(base + "/")
        pg.wait_for_selector("a.start-row")
        pg.goto(base + "/#/smoke")
        pg.wait_for_selector(".smoke-verdict")
        smoke_browse_all(pg)
        pg.wait_for_selector("details.verify-group")
        # The page updates itself on a beat, so an element can be
        # replaced mid-gesture; locate and fill again if one lands in
        # the way. The live beat preserves folds a person has opened,
        # so folds opened here stay open for the save.
        save = None
        for attempt in range(3):
            pg.evaluate("""() => {
              document.querySelectorAll("details.verify-group:not([data-group='models']), details.smoke-group, details.smoke-member")
                .forEach(d => { d.open = true; });
            }""")
            block = pg.locator('.smoke-row[data-case="workflow:qwen-int8-edit"]').locator(".smoke-notes")
            box = block.locator("textarea")
            save = block.get_by_role("button", name="Save the note")
            try:
                box.scroll_into_view_if_needed()
                box.fill("A note saved without the page jumping")
                save.scroll_into_view_if_needed()
                break
            except Exception:
                if attempt == 2:
                    raise
                pg.wait_for_timeout(300)
        last_y = None
        for _ in range(40):
            y = pg.evaluate("window.scrollY")
            if y == last_y:
                break
            last_y = y
            pg.wait_for_timeout(100)
        y0 = last_y
        assert y0 and y0 > 200, f"the page is not scrolled deep enough to prove anything ({y0})"
        save.click()
        ys, worst_pad, focus_lost = [], 0, False
        for _ in range(35):
            s = pg.evaluate("({y: window.scrollY,"
                            " pad: parseInt(document.getElementById('view').style.paddingTop || '0'),"
                            " ae: document.activeElement ? document.activeElement.tagName : 'none'})")
            ys.append(s["y"])
            worst_pad = max(worst_pad, s["pad"])
            if s["ae"] in ("BODY", "none"):
                focus_lost = True
            pg.wait_for_timeout(100)
        spread = max(ys) - min(ys)
        assert spread <= 4, f"the scroll wandered while saving — a leap and a snap back: {sorted(set(ys))} around {y0}"
        assert all(abs(y - y0) <= 90 for y in ys), \
            f"the scroll ended displaced while saving: {sorted(set(ys))} around {y0}"
        assert worst_pad <= 90, f"the toast made {worst_pad}px of room — the page leapt"
        assert not focus_lost, "focus fell off the controls while saving"
        assert "A note saved without the page jumping" in pg.inner_text("#view"), "the saved note never showed"
        ae = pg.evaluate("document.activeElement && document.activeElement.tagName")
        assert ae == "TEXTAREA", f"focus ended on {ae}, not back in the row's note box"
        pg.screenshot(path=str(shots / "58-real-smoke-save.png"), full_page=True)
    r.step("real mode: smoke save — scroll and focus stay put, the toast makes no leap", real_smoke_save_stays_put)
    ctx.close()
    server.shutdown()
    server.server_close()
    os.environ.pop("DD_SMOKE_FILE", None)
    shutil.rmtree(seed_dir, ignore_errors=True)
    return r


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

    runs = []
    try:
        with sync_playwright() as p:
            launch = {"args": ["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]}
            if args.chrome:
                launch["executable_path"] = args.chrome
            browser = p.chromium.launch(**launch)
            runs.append(scenario(p, browser, base, shots, src.name, game, seed_protected))
            runs.append(pin_scenario(p, browser, game, shots, src.name + " pin"))
            runs.append(real_mode_scenario(p, browser, game, shots, src.name + " real"))
            runs.append(name_scenario(p, browser, game, shots, src.name + " name"))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)
    errs = [e for r in runs for e in r.errs]
    fails = [f for r in runs for f in r.fails]
    passed = sum(r.passed for r in runs)
    print(f"\n{src.name}: {passed} passed, {len(fails)} failed, {len(errs)} page problems. Screenshots: {shots}")
    for e in errs:
        print("  ERROR", e)
    for name, why in fails:
        print("  FAIL ", name, why)
    return 1 if errs or fails else 0


if __name__ == "__main__":
    sys.exit(main())
