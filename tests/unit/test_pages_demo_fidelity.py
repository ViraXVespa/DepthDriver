"""The Pages demo shim's fidelity oracle (issue #931).

tools/pages_demo/demo-api.js hand-mirrors the studio backend: a route
dispatch table plus the flow, chain and suggest logic behind it. The
build's determinism is pinned by test_pages_demo.py, but determinism is
not fidelity — a backend change could rename a route, tighten a gate or
change a verdict and the public demo would keep answering the old way,
silently. This module is the oracle that fails instead:

- Route parity: the shim's dispatch table is read against the real
  surface — the Api route table in depthdriver/studio/api.py plus the
  serving shell's own routes in fastapi_server.py. Every route the
  shim answers must exist in that surface, and every route in the
  surface must be answered by the shim or recorded in DEMO_OMITS
  below, with the reason the demo does without it. A new backend route
  therefore fails this test until it is mirrored or consciously
  omitted; an omission for a route the backend dropped fails too.

- Behaviour: the same scripted calls are driven against the real
  practice-mode backend (Api.handle, the builder's way) and against
  the shim running in node over the built snapshot, and the answers
  are compared — statuses, gate payloads, step-state columns, chain
  edits, tag suggestions, scenario matches, marks and the Build list.
  The backend side is seeded with the same seeds the demo build
  applies (see DemoFidelity.setUpClass), so both sides start from the
  snapshot's world. Job *results* are not compared: both sides
  fabricate practice pictures, the demo from its pool and the backend
  from its fakes, so a started job's output is declared fiction on
  both sides; job *refusals* (unknown command, gated step) are
  compared, because those are the mirror's logic.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SHIM = REPO / "tools" / "pages_demo" / "demo-api.js"
SHELL = REPO / "depthdriver" / "studio" / "fastapi_server.py"
GAME = REPO / "tests" / "fixtures" / "minigame"

_spec = importlib.util.spec_from_file_location("build_pages_demo", REPO / "tools" / "build_pages_demo.py")
builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(builder)

from depthdriver.config.load import load_game  # noqa: E402
from depthdriver.core.jobs import Registry  # noqa: E402
from depthdriver.studio.api import Api  # noqa: E402
from depthdriver.studio.sim import SimBackend  # noqa: E402
from depthdriver.studio.substrate import Substrate  # noqa: E402

# Routes the demo consciously does not mirror, each with why. Keyed by
# (method, canonical shape) as read from the backend surface. An entry
# whose route leaves the backend fails the parity test — the list is a
# record of decisions, not a graveyard.
DEMO_OMITS = {
    ("GET", "/data"): "the demo answers data questions from the subject pages it snapshots",
    ("GET", "/data/{}/{}"): "the demo answers data questions from the subject pages it snapshots",
    ("GET", "/data/{}/{}/graph"): "the demo answers data questions from the subject pages it snapshots",
    ("POST", "/data/{}/{}/remove"): "the demo is a snapshot of subject pages; removing a subject is a write against a real store, not mirrored",
    ("POST", "/me"): "the demo has no builder identity to record",
    ("GET", "/subjects/{}/run-plan"): "the demo starts jobs from its own fabricated stage table, not the backend's run plan",
    ("GET", "/refs/families"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/refs/families"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/refs/families/remove"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/upload"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/kept"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/place"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/remove"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/seed"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/lift"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/rules"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/rules/preview"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("GET", "/subjects/{}/refs/fill"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/fill"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/fill/cancel"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/fill/approve"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/refs/fill/reject"): "the refs workspace works on files on a real disk; the demo mirrors only the start step's single reference",
    ("POST", "/subjects/{}/ingest-source"): "ingest reads source files from a real disk; not mirrored in the static demo",
    ("POST", "/subjects/{}/ingest-preview"): "ingest reads source files from a real disk; not mirrored in the static demo",
    ("POST", "/smoke/notes"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/notes/{}/edit"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/notes/{}/resolve"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/notes/{}/delete"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/review"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/skip"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/known/attach"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/known/detach"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/known/park"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("POST", "/smoke/known/unpark"): "the demo's Smoke page is a snapshot read; reviewer writes are not mirrored",
    ("GET", "/pin"): "the demo is public static hosting; there is no PIN gate to answer",
    ("GET", "/smoke-file"): "the shell serves these from disk; the demo serves its files as static paths instead",
    ("GET", "/bench-file"): "the shell serves these from disk; the demo serves its files as static paths instead",
    ("GET", "/smoke-preview"): "the shell serves these from disk; the demo serves its files as static paths instead",
    ("WS", "/live"): "live push is a websocket; the snapshot's info says live_push is false, so the demo page polls",
}


def canon(pattern: str) -> str:
    """A route pattern as its shape: literal segments kept, every
    capture group replaced by {} — the form both tables are compared in,
    since the two sides spell their groups differently (named regex
    groups in Python, positional ones in the shim)."""
    out = []
    i = 0
    while i < len(pattern):
        if pattern[i] == "\\" and i + 1 < len(pattern) and pattern[i + 1] == "/":
            out.append("/")
            i += 2
        elif pattern[i] == "(":
            depth = 0
            j = i
            while j < len(pattern):
                if pattern[j] == "(":
                    depth += 1
                elif pattern[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            out.append("{}")
            i = j + 1
        else:
            out.append(pattern[i])
            i += 1
    return "".join(out)


def make_api(game_root: Path) -> tuple[Api, SimBackend]:
    """The practice-mode backend over a fixture copy, built the way the
    demo builder builds it (pinned substrate, the demo build's seam)."""
    game = load_game(game_root)
    backend = SimBackend(game)
    registry = Registry(backend.layout.wip / "_studio" / "jobs.json")
    api = Api(backend, registry,
              substrate=Substrate(stamp=lambda: None, interpreter=None, version=None))
    return api, backend


def backend_surface() -> set[tuple[str, str]]:
    """The real route surface: the Api table plus the serving shell's
    own routes (file serving, login, pin), read from the live objects
    and the shell's source — never a hand-copied list."""
    tmp = Path(tempfile.mkdtemp(prefix="fidelity-routes-"))
    try:
        game_root = tmp / "game"
        shutil.copytree(GAME, game_root)
        api, _backend = make_api(game_root)
        surface = {(method, canon(pattern)) for method, pattern, _fn in api.routes}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    shell = SHELL.read_text(encoding="utf-8")
    for m in re.finditer(r'add_api_route\("(/api/studio[^"]*)",\s*\w+,\s*methods=\[([^\]]*)\]\)', shell):
        path = m.group(1)[len("/api/studio"):]
        if "{rest:path}" in path:
            continue  # the catch-all delegate is the Api table itself
        for method in re.findall(r'"([A-Z]+)"', m.group(2)):
            surface.add((method, path))
    for m in re.finditer(r'add_api_websocket_route\("(/api/studio[^"]*)"', shell):
        surface.add(("WS", m.group(1)[len("/api/studio"):]))
    return surface


def shim_surface() -> set[tuple[str, str]]:
    """The shim's dispatch table, read from its route() source."""
    src = SHIM.read_text(encoding="utf-8")
    surface = set()
    for m in re.finditer(r'method === "(GET|POST)" && path === "([^"]+)"', src):
        surface.add((m.group(1), m.group(2)))
    for m in re.finditer(r'method === "(GET|POST)" && \(m = path\.match\((/.+?/)\)\)', src):
        pattern = m.group(2)[1:-1].removeprefix("^").removesuffix("$")
        surface.add((m.group(1), canon(pattern)))
    return surface


# ---- the behavioural differential ------------------------------------------
# The node driver: loads the shim with the browser globals it touches
# stubbed (window, location, and a fetch that serves the snapshot), then
# plays a JSON script of API calls through the shim's own fetch wrapper
# and prints the answers as JSON. One driver run is one demo session:
# the shim's state persists across the script's calls, like a page visit.
DRIVER_JS = r"""
import fs from "node:fs";
const [dataFile, shimFile, scriptFile] = process.argv.slice(2);
const snapshot = fs.readFileSync(dataFile, "utf8");
globalThis.location = { href: "http://demo.test/index.html" };
globalThis.window = globalThis;
globalThis.fetch = async (url) => {
  if (String(url).includes("demo-data.json")) {
    return new Response(snapshot, { status: 200, headers: { "Content-Type": "application/json" } });
  }
  return new Response("{}", { status: 404 });
};
eval(fs.readFileSync(shimFile, "utf8"));
const calls = JSON.parse(fs.readFileSync(scriptFile, "utf8"));
const out = [];
for (const c of calls) {
  const opts = { method: c.method };
  if (c.body !== undefined) opts.body = JSON.stringify(c.body);
  const res = await window.fetch("http://demo.test/api/studio" + c.path, opts);
  let data = null;
  try { data = await res.json(); } catch (e) { data = { "<non-json>": String(e) }; }
  out.push({ status: res.status, data });
}
console.log(JSON.stringify(out));
"""

STEP_COLS = ("id", "label", "kind", "group", "stage", "source", "status", "available",
             "blocked_by", "blocked_by_label", "can_finish", "finish_blocker",
             "finish_missing", "finish_message", "media_word", "pictures", "pending",
             "approved", "bypassed", "stale", "stale_because", "not_ready",
             "done_at", "job", "autotune", "link")


def steps_of(show: dict) -> list[dict]:
    return [{k: row.get(k) for k in STEP_COLS} for row in show.get("steps", [])]


def whole(data):
    return data


def subject_doc(data):
    return data.get("subject")


def steps_payload(data):
    return steps_of(data)


def show_payload(data):
    return {"steps": steps_of(data), "chain_info": data.get("chain_info")}


def chain_payload(data):
    return {"steps": steps_of(data), "chain_info": data.get("chain_info"),
            "chain": (data.get("subject") or {}).get("chain")}


def subject_rows(data):
    rows = [{k: row.get(k) for k in ("id", "type", "name", "hard", "soft", "pending", "exported_at")}
            for row in data.get("subjects", [])]
    return sorted(rows, key=lambda r: r["id"])


def feedback_rows(data):
    rows = [{k: row.get(k) for k in ("kind", "words", "trait", "checker_said", "state", "where")}
            for row in data.get("reports", [])]
    return sorted(rows, key=lambda r: r["words"])


def build_payload(data):
    sections = {sec["id"]: sorted((row.get("scope"), row.get("key"), row.get("state"))
                                   for row in sec.get("rows", []))
                for sec in data.get("sections", [])}
    return {"counts": data.get("counts"), "sections": sections}


def verify_payload(data):
    return {"checked": data.get("checked"), "total": data.get("total"),
            "pending": sorted((row.get("scope"), row.get("key")) for row in data.get("pending", [])),
            "groups": data.get("groups")}


def mark_result(data):
    row = data.get("row") or {}
    return {"scope": data.get("scope"), "key": data.get("key"),
            "row": {"state": row.get("state"),
                    "notes": [n.get("text") for n in row.get("notes") or []]}}


def reference_result(data):
    ref = data.get("reference") or {}
    return {"reference": {k: ref.get(k) for k in ("kind", "url", "path")}}


# One script, played against both sides in order. Each entry: a label,
# the call, and the projection both answers are compared under (the full
# scrubbed body where the sides should agree outright; a named
# projection where a fabrication legitimately differs — feedback report
# ids are random on the backend and rewritten by the build, so the
# feedback comparison projects them out). "{still}" in a body is each
# side's own path for sim-hero's first picture: the snapshot rewrites
# file paths for static hosting, so the two sides name it differently.
SCRIPT = [
    ("subject list", "GET", "/subjects", None, subject_rows),
    ("feedback list", "GET", "/feedback", None, feedback_rows),
    ("verify before", "GET", "/verify", None, verify_payload),
    ("create hero", "POST", "/subjects", {"type": "hero", "name": "Probe Hero", "id": "probe-hero"}, subject_doc),
    ("fresh hero steps", "GET", "/subjects/probe-hero", None, show_payload),
    ("finish a gated step", "POST", "/subjects/probe-hero/steps/body", {"action": "finish"}, whole),
    ("save a section on a gated step", "POST", "/subjects/probe-hero/sections/details",
     {"data": {"summary": "A small knight."}}, whole),
    ("reference with a bad link", "POST", "/subjects/probe-hero/reference",
     {"kind": "url", "value": "not-a-link"}, whole),
    ("reference with a link", "POST", "/subjects/probe-hero/reference",
     {"kind": "url", "value": "https://example.com/ref.png"}, reference_result),
    ("finish start", "POST", "/subjects/probe-hero/steps/start", {"action": "finish"}, steps_payload),
    ("save the details section", "POST", "/subjects/probe-hero/sections/details",
     {"data": {"summary": "A small knight."}},
     lambda d: {"flagged": d.get("flagged"), "subject": (d.get("subject") or {}).get("id")}),
    ("finish details", "POST", "/subjects/probe-hero/steps/details", {"action": "finish"}, steps_payload),
    ("finish body without a mesh", "POST", "/subjects/probe-hero/steps/body", {"action": "finish"}, whole),
    ("bypass animation", "POST", "/subjects/probe-hero/chain",
     {"edits": [{"op": "bypass", "step": "animation"}]}, chain_payload),
    ("bypass a step that is not there", "POST", "/subjects/probe-hero/chain",
     {"edits": [{"op": "bypass", "step": "nosuch"}]}, whole),
    ("finish a bypassed step", "POST", "/subjects/probe-hero/steps/animation", {"action": "finish"}, whole),
    ("overrides on a step with no prompt settings", "POST", "/subjects/probe-hero/overrides",
     {"step": "details", "prompt": "A mossy knight"}, whole),
    ("overrides on body", "POST", "/subjects/probe-hero/overrides",
     {"step": "body", "prompt": "A mossy knight", "settings": {"seed": 7}},
     lambda d: d.get("overrides")),
    ("tag suggestions from the name", "GET", "/data/hero/probe-hero/tag-suggestions", None, whole),
    ("give the hero a tag", "POST", "/data/hero/probe-hero", {"path": "tags", "value": ["knight"]},
     lambda d: {"flagged": d.get("flagged"), "facets": (d.get("subject") or {}).get("facets")}),
    ("tag suggestions with a tag held", "GET", "/data/hero/probe-hero/tag-suggestions", None, whole),
    ("scenario find", "GET", "/scenarios/find?q=hero with a coin", None, whole),
    ("scenario preview", "POST", "/scenarios/hero-and-coin/preview", {"name": "Brave"}, whole),
    ("mark an action broken", "POST", "/status",
     {"scope": "actions", "key": "hero/body/generate", "state": "broken", "note": "probe note"}, mark_result),
    ("build list after the mark", "GET", "/build", None, build_payload),
    ("job with an unknown command", "POST", "/jobs", {"cmd": "nosuch"}, whole),
    ("job on a finished step", "POST", "/jobs",
     {"cmd": "generate", "subject": "probe-hero", "step": "details"}, whole),
    ("job on a bypassed step", "POST", "/jobs",
     {"cmd": "generate", "subject": "probe-hero", "step": "animation"}, whole),
    ("job with a command the step does not run", "POST", "/jobs",
     {"cmd": "wang", "subject": "probe-hero", "step": "body"}, whole),
    ("judge a picture on a gated step", "POST", "/subjects/sim-hero/stills",
     {"path": "{still}", "state": "approved"}, whole),
    ("mark the hero", "POST", "/subjects/probe-hero/mark", {"reason": "changed my mind"},
     lambda d: (d.get("subject") or {}).get("dirty")),
    ("clear the mark", "POST", "/subjects/probe-hero/clear", {"kind": "hard", "reason": "changed my mind"},
     lambda d: (d.get("subject") or {}).get("dirty")),
    ("a subject that is not there", "GET", "/subjects/nosuch", None, whole),
    ("create with no name", "POST", "/subjects", {"type": "hero", "name": ""}, whole),
]


def seed_like_the_build(backend: SimBackend, api: Api) -> None:
    """The demo build's seeds (tools/build_pages_demo.py build()), applied
    to the test's own backend so its world is the snapshot's world: a
    lore subject, a generated picture and its review on the hero, two
    filed reports, one working mark, and tags on the three fixture
    subjects. If the build's seeds change, this list must change with
    them — that is the point of writing them out here."""
    from depthdriver.core.jobs import Job
    from depthdriver.data import set_field as data_set
    from depthdriver.studio import fakes

    backend.store.create("lore", "Demo Lore", "sim-lore")
    job = Job("generate", "sim-hero", {}, gpu=False, simulated=True)
    job.id = "dead00000001"  # fixed, like the build's
    job.step = "body"
    still = fakes.still_png(backend.wip() / "gen" / "sim-hero-sim-front.png",
                            label="Sim Hero", view="front", seed=11)
    backend.register("sim-hero", [still], job, extras=[{"seed": 11, "settings": {}}])
    review = fakes.review(backend._checks("isolated"), seed=11)
    backend._write_review(backend.rel(still), "isolated", review)
    backend.file_feedback({"kind": "gap", "words": "Demo report: the hero's front picture is missing a sword.",
                           "location": {"subject_id": "sim-hero", "step_id": "body"}})
    backend.file_feedback({"kind": "checker-miss", "trait": "Exactly one subject", "checker_said": "passed",
                           "words": "Demo report: the checker passed this, but there are two figures in the picture.",
                           "location": {"subject_id": "sim-hero", "step_id": "body", "image": backend.rel(still)}})
    _status, info = api.handle("GET", "/api/studio/info", {})
    first_setup = next(iter(info["registry"]["setups"]))
    backend.set_mark({"scope": "workflows", "key": first_setup, "state": "working",
                      "note": "Demo mark: this setup works in practice mode."})
    data_set(backend.store, "hero", "sim-hero", "tags", ["hero", "tiny"])
    data_set(backend.store, "slime", "sim-slime", "tags", ["slime", "tiny"])
    data_set(backend.store, "coin", "sim-coin", "tags", ["coin", "shiny"])


@unittest.skipUnless(shutil.which("node"), "node not available to drive the demo shim")
class DemoFidelityTest(unittest.TestCase):
    """The scripted differential: the same calls, the same order, both
    sides scrubbed of volatile values (the build's own scrub), compared
    call by call. A divergence names the call that drifted."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="pages-demo-fidelity-"))
        cls.out = cls.tmp / "demo"
        builder.build(cls.out, GAME)
        game_root = cls.tmp / "game"
        shutil.copytree(GAME, game_root)
        cls.api, cls.backend = make_api(game_root)
        seed_like_the_build(cls.backend, cls.api)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_backend(self, calls: list[dict]) -> list[dict]:
        out = []
        for c in calls:
            status, data = self.api.handle(c["method"], "/api/studio" + c["path"], c.get("body") or {})
            out.append({"status": status, "data": data})
        return out

    def run_shim(self, calls: list[dict]) -> list[dict]:
        driver = self.tmp / "driver.mjs"
        driver.write_text(DRIVER_JS, encoding="utf-8")
        script = self.tmp / "calls.json"
        script.write_text(json.dumps(calls), encoding="utf-8")
        proc = subprocess.run(
            ["node", str(driver), str(self.out / "demo-data.json"), str(SHIM), str(script)],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_the_shim_answers_like_the_backend(self) -> None:
        # Each side's own path for sim-hero's first picture (the snapshot
        # rewrites paths for static hosting).
        _s, hero = self.api.handle("GET", "/api/studio/subjects/sim-hero", {})
        real_still = hero["stills"][0]["path"]
        shim_hero = self.run_shim([{"method": "GET", "path": "/subjects/sim-hero"}])[0]["data"]
        shim_still = shim_hero["stills"][0]["path"]

        def calls_for(still_path: str) -> list[dict]:
            calls = []
            for _label, method, path, body, _proj in SCRIPT:
                call = {"method": method, "path": path}
                if body is not None:
                    call["body"] = json.loads(json.dumps(body).replace("{still}", still_path))
                calls.append(call)
            return calls

        real = self.run_backend(calls_for(real_still))
        shim = self.run_shim(calls_for(shim_still))
        for (label, _m, _p, _b, project), r, s in zip(SCRIPT, real, shim):
            with self.subTest(call=label):
                self.assertEqual(r["status"], s["status"],
                                 f"{label}: backend {r['status']} != shim {s['status']}")
                self.assertEqual(builder.scrub(project(r["data"]), ""),
                                 builder.scrub(project(s["data"]), ""),
                                 f"{label}: the shim's answer differs from the backend's")


class RouteParityTest(unittest.TestCase):
    def test_the_shim_answers_only_real_routes(self) -> None:
        phantom = shim_surface() - backend_surface()
        self.assertEqual(phantom, set(),
                         f"the shim answers routes the backend does not have: {sorted(phantom)}")

    def test_every_backend_route_is_mirrored_or_recorded_as_omitted(self) -> None:
        unrecorded = backend_surface() - shim_surface() - set(DEMO_OMITS)
        self.assertEqual(unrecorded, set(),
                         "backend routes the demo neither mirrors nor records in DEMO_OMITS: "
                         f"{sorted(unrecorded)} — mirror them in demo-api.js or record the omission")

    def test_omissions_are_current(self) -> None:
        surface = backend_surface()
        stale = set(DEMO_OMITS) - surface
        self.assertEqual(stale, set(),
                         f"DEMO_OMITS names routes the backend no longer has: {sorted(stale)}")
        mirrored = set(DEMO_OMITS) & shim_surface()
        self.assertEqual(mirrored, set(),
                         f"DEMO_OMITS names routes the shim now mirrors; drop the entries: {sorted(mirrored)}")


if __name__ == "__main__":
    unittest.main()
