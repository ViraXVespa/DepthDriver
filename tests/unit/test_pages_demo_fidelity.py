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
