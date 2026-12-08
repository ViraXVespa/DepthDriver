"""Every wired action, run end to end in practice mode (issue #368).

The wired guard in test_studio.py constructs every action's handler but
never runs one, and the walks only run the actions the shipped types'
steps happen to offer — the finish ops (palette-snap, majority-vote,
...), correct, and the previews are offered by no shipped type, so their
practice paths could rot unnoticed until a laptop session found it. This
test closes that: a gauntlet type of its own (written into a throwaway
copy of the fake game) offers every catalog action on some step, and each
one is run through the real studio API as a job, against the practice
backend. A job that ends "done" or "failed" was exercised — "failed" is
a verdict the action reached (a review that fails its picture), never a
crash; "error", a refusal, or never being offered at all is what this
test exists to catch.

When a new action lands in the catalog, this test fails by name until
the action joins the gauntlet below and runs here — that is the point:
the next action's practice path is proven the day it lands, not the day
somebody tries it live.
"""
from __future__ import annotations

import base64
import io
import time
import unittest

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import catalog
from depthdriver.studio.server import make_api
from tests.helpers import cleanup, fresh_game
from tests.walk import Walk

# One step per appetite: makers that take nothing run first on a step,
# then everything that consumes a picture or a mesh. The steps' needs
# stay empty so finishing a step never blocks the next one.
GAUNTLET = """schema: dd.type/1
id: gauntlet
label: Gauntlet
note: Test type that offers every action (the practice enumeration test)
steps:
- id: prep
  fields:
  - {use: summary}
  actions: [reference, generate, icon, overlay, tile, wang, sound, sheet, ingest]
- id: art
  fields: []
  actions: [generate, variant, tune, review, correct, edit, guide-redraw, frame, proportion, pixel, palette-snap, majority-vote, lone-cleanup, outline, shade-steps, normal-map, material-maps, unfake, preview, preview-run]
- id: body
  fields: []
  actions: [generate, smooth, body, mesh, rig, keyframes, animate, flatanim, i2v, cutout]
"""

MAKERS_FIRST = ("generate", "tile", "icon", "sound", "wang", "sheet", "overlay")


def _args(walk: Walk, cmd: str, still: str | None, glb: str | None) -> dict:
    """Form-shaped args for one action, from the catalog's own field list.

    A field with a default is sent its default (the studio form pre-fills
    it — wang's kind and frame's templated out path both ride on this);
    a picture or mesh field is given the step's current artifact when the
    step has one, else the stand-in name the practice backend accepts.
    """
    out: dict = {}
    for fd in walk.commands[cmd].get("fields", []):
        kind = fd["kind"]
        if fd.get("default") is not None:
            out[fd["name"]] = fd["default"]
            continue
        if kind == "still":
            if fd.get("required") or still:
                out[fd["name"]] = still or "x.png"
        elif kind == "glb":
            if fd.get("required") or glb:
                out[fd["name"]] = glb or "x.glb"
        elif not fd.get("required"):
            continue
        elif kind == "clip":
            out[fd["name"]] = "walk"
        elif kind == "role":
            out[fd["name"]] = (walk.info.get("roles") or ["isolated"])[0]
        elif kind == "sheet":
            out[fd["name"]] = still or "x.png"
        elif kind == "choice":
            out[fd["name"]] = (fd.get("options") or ["x"])[0]
        elif kind == "int":
            out[fd["name"]] = 1
        elif kind == "bool":
            out[fd["name"]] = True
        else:
            out[fd["name"]] = "x"
    return out


class PracticeActions(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        # palette-snap snaps to the style lock's palette; the fake game's
        # lock names none, so the gauntlet game sets one.
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            'negative = "text"', 'negative = "text"\npalette = "#202020, #808080, #f0f0f0"'),
            encoding="utf-8")
        (self.root / "depthdriver/types/gauntlet.yaml").write_text(GAUNTLET, encoding="utf-8")
        self.api = make_api(load_game(self.root), True)
        self.walk = Walk(self.api, "gauntlet")
        code, out = self.walk.call("POST", "/subjects",
                                   {"type": "gauntlet", "name": "Gaunt", "id": "gaunt"})
        self.assertEqual(code, 200, out)
        # The reference action reads the subject's reference picture; give
        # it one the way the studio does, as an upload.
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), (200, 100, 50)).save(buf, "PNG")
        code, out = self.walk.call("POST", "/subjects/gaunt/reference",
                                   {"kind": "upload", "filename": "ref.png",
                                    "data": base64.b64encode(buf.getvalue()).decode()})
        self.assertEqual(code, 200, out)
        self.walk.finish("gaunt", "start")
        self.assertEqual(self.walk.bad, [])

    def tearDown(self):
        cleanup(self.root)

    def _run(self, cmd: str, step: str, still: str | None, glb: str | None) -> dict:
        code, job = self.walk.call("POST", "/jobs",
                                   {"cmd": cmd, "subject": "gaunt", "step": step,
                                    "args": _args(self.walk, cmd, still, glb), "ack_soft": True})
        self.assertEqual(code, 200, f"{cmd} on {step} refused: {job.get('error')}")
        end = time.time() + 60
        while time.time() < end:
            job = self.walk.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                return job
            time.sleep(0.02)
        self.fail(f"{cmd} on {step} never finished (last state {job.get('status')})")

    def _approve(self, step: str) -> None:
        for s in self.walk.pics("gaunt", step):
            if s["state"] == "pending":
                self.walk.judge("gaunt", s["path"], "approved")

    def test_every_wired_action_runs_in_practice_mode(self):
        w = self.walk
        ran: dict[str, list[str]] = {}
        for row in w.subject("gaunt")["steps"]:
            step = row["id"]
            if step in ("start", "export"):
                continue
            fresh = w.row("gaunt", step)
            if fresh["fields"]:
                w.fill("gaunt", fresh)
            acts = list(row["actions"])
            ordered = [a for a in MAKERS_FIRST if a in acts] + [a for a in acts if a not in MAKERS_FIRST]
            for cmd in ordered:
                pics = w.pics("gaunt", step)
                job = self._run(cmd, step, pics[0]["path"] if pics else None, None)
                ran.setdefault(cmd, []).append(job["status"])
                self.assertIn(job["status"], ("done", "failed"),
                              f"{cmd} on {step} ended {job['status']}: {job.get('error')}")
                self._approve(step)
            w.finish("gaunt", step)
        job = self._run("export", "export", None, None)
        ran.setdefault("export", []).append(job["status"])
        self.assertIn(job["status"], ("done", "failed"), f"export ended {job['status']}: {job.get('error')}")
        self.assertEqual(w.bad, [])
        wired = {a for a, s in catalog.actions().items() if s.get("wired")}
        self.assertEqual(wired - set(ran), set(),
                         "actions never run — offer each on a gauntlet step above and make it run")

    def test_the_gauntlet_offers_every_wired_action(self):
        offered: set[str] = set()
        for row in self.walk.subject("gaunt")["steps"]:
            offered |= set(row["actions"])
        wired = {a for a, s in catalog.actions().items() if s.get("wired")}
        self.assertEqual(wired - offered, set(),
                         "the gauntlet type in this test must offer every wired action")


if __name__ == "__main__":
    unittest.main()
