"""Linked building views (issue #269): a building subject declares its views
(exterior, interiors) and its doors on one step; each view's picture is made
on that step, a view made from another view runs with that view's approved
picture as its reference, the step cannot finish until every declared view
has an approved picture, and the export lifts the set — roles, pictures and
door routing — so the game travels between the views from the export alone.

The machinery is generic (the `views` need mirrors the `clips` need); the
building type is its first user, and the guild hall — front door to the main
interior, secret back door to a second one — is the acceptance shape.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.core import catalog, flow
from depthdriver.core.store import Layout, Store
from depthdriver.studio.server import make_api
from tests.helpers import REPO, RootCase, cleanup, template_game
from tests.unit.test_studio import FakeComfy
from tests.walk import Walk

PLAN_TS = REPO / "depthdriver" / "studio" / "app" / "src" / "surfaces" / "form-plan.ts"

VIEWS = [
    {"id": "outside", "role": "exterior",
     "shows": "The guild hall from the street: steep slate roof, oak door, a hanging sign.",
     "based_on": ""},
    {"id": "hall", "role": "interior",
     "shows": "Inside the guild hall: the same oak beams, a long notice board, benches.",
     "based_on": "outside"},
    {"id": "error-room", "role": "interior",
     "shows": "A small wrong room: bare walls, one chair, a door that should not be here.",
     "based_on": "outside"},
]
ENTRIES = [
    {"name": "front door", "at": "the street face", "view": "hall"},
    {"name": "back door", "at": "the roof, north side", "view": "error-room"},
]


def filled_store(root, backend_doc: bool = True) -> Store:
    """A store holding one guild hall with its view set declared and two of
    its three views approved (the error room still unmade)."""
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("building", "Guild Hall", "guild-hall")
    doc = store.load("guild-hall")
    doc["sections"]["views"]["data"] = {"views": VIEWS, "entries": ENTRIES}
    from depthdriver.core import pictures as picreg
    for view_id, fname in (("outside", "guild-hall-outside.png"), ("hall", "guild-hall-hall.png")):
        rel = f"depthdriver/wip/gen/{fname}"
        picreg.add_picture(doc, {"file": rel, "cmd": "generate", "job": "j1", "step": "views",
                                 "view_for": view_id, "args": {}, "simulated": False,
                                 "state": "approved",
                                 "kept": f"depthdriver/subjects/building/guild-hall/{fname}"})
        # The keep the record names is a copy the studio writes; the
        # fixture writes it too, so every named file stands.
        kept_path = root / "depthdriver" / "subjects" / "building" / "guild-hall" / fname
        kept_path.parent.mkdir(parents=True, exist_ok=True)
        kept_path.write_bytes(b"kept:" + fname.encode())
    doc["studio"] = {"steps": {}, "history": []}
    store.save(doc)
    return store


class TemplateShape(RootCase):
    def setUp(self):
        self.root = template_game("Views")
        self.game = load_game(self.root)

    def test_template_loads_clean(self):
        self.assertEqual(self.game.problems, [])
        self.assertIn("building", self.game.types)

    def test_building_declares_the_views_step(self):
        spec = self.game.types["building"]
        self.assertEqual([s["id"] for s in spec["steps"]],
                         ["details", "art", "dimensions", "interior", "views"])
        step = spec["steps"][-1]
        self.assertEqual(step["needs"], ["views"])
        self.assertIn("generate", step["actions"])
        fields = {f["key"]: f for f in step["fields"]}
        views = fields["views"]
        self.assertEqual(views["kind"], "table")
        self.assertTrue(views["required"])
        self.assertEqual([c["key"] for c in views["columns"]], ["id", "role", "shows", "based_on"])
        role = next(c for c in views["columns"] if c["key"] == "role")
        self.assertEqual(role["options"], ["exterior", "interior"])
        entries = fields["entries"]
        self.assertEqual([c["key"] for c in entries["columns"]], ["name", "at", "view"])

    def test_views_recipe_takes_reference_pictures(self):
        recipe = self.game.recipe("building", "views")
        self.assertIsNotNone(recipe)
        w = catalog.workflow(recipe["model"])
        self.assertIn("DD:image", w["inputs"])


class ViewSetFlow(RootCase):
    """The completeness story: declared views without an approved picture
    made for them block the step's finish, named one by one."""

    def setUp(self):
        self.root = template_game("Views")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.doc = self.store.create("building", "Guild Hall", "guild-hall")
        self.doc["sections"]["views"]["data"] = {"views": VIEWS, "entries": ENTRIES}

    def row(self, stills):
        return {r["id"]: r for r in flow.states(self.game, self.doc, stills)}["views"]

    def test_all_views_missing_at_first(self):
        row = self.row([])
        self.assertEqual(row["finish_blocker"], "no_views")
        self.assertEqual(row["finish_missing"], ["outside", "hall", "error-room"])

    def test_approvals_shrink_the_missing_list(self):
        stills = [{"step": "views", "state": "approved", "kind": "still", "view_for": "outside"}]
        self.assertEqual(self.row(stills)["finish_missing"], ["hall", "error-room"])
        stills += [{"step": "views", "state": "approved", "kind": "still", "view_for": "hall"},
                   {"step": "views", "state": "approved", "kind": "still", "view_for": "error-room"}]
        row = self.row(stills)
        self.assertIsNone(row["finish_blocker"])

    def test_pending_and_untagged_pictures_do_not_count(self):
        stills = [{"step": "views", "state": "approved", "kind": "still"},
                  {"step": "art", "state": "approved", "kind": "still", "view_for": "hall"}]
        self.assertEqual(self.row(stills)["finish_missing"], ["outside", "hall", "error-room"])

    def test_no_declaration_no_blocker(self):
        self.doc["sections"]["views"]["data"] = {}
        row = self.row([])
        self.assertNotEqual(row["finish_blocker"], "no_views")


class ViewSetExport(unittest.TestCase):
    """The export lift: the set rides the subject document with roles, the
    approved pictures' file names, and the doors' routing."""

    def check_backend(self, backend):
        root = template_game("Views", backend)
        try:
            store = filled_store(root)
            out = store.export("guild-hall")
            self.assertEqual(out["views"], {
                "views": [
                    {"id": "outside", "role": "exterior", "picture": "guild-hall-outside.png"},
                    {"id": "hall", "role": "interior", "picture": "guild-hall-hall.png"},
                    {"id": "error-room", "role": "interior"},
                ],
                "entries": ENTRIES,
            })
            # Routing from the export alone: each door names its view, and
            # each view names its picture.
            by_id = {v["id"]: v for v in out["views"]["views"]}
            routes = {e["name"]: by_id[e["view"]].get("picture") for e in out["views"]["entries"]}
            self.assertEqual(routes, {"front door": "guild-hall-hall.png", "back door": None})
        finally:
            cleanup(root)

    def test_export_on_sqlite(self):
        self.check_backend("sqlite")

    def test_export_on_files(self):
        self.check_backend("files")

    def test_no_declaration_no_views_key(self):
        root = template_game("Views")
        try:
            game = load_game(root)
            store = Store(game, Layout.real(game))
            store.create("building", "Shed", "shed")
            out = store.export("shed")
            self.assertNotIn("views", out)
        finally:
            cleanup(root)


class ViewGeneration(RootCase):
    """Generation through the real backend with a fake ComfyUI: a view's own
    words reach the prompt, a based-on view lends its approved picture, and
    the refusals speak plainly."""

    def setUp(self):
        self.root = template_game("Views")
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.fake = FakeComfy()
        self.api.b.comfy_client = self.fake
        self.w = Walk(self.api, "views")
        self.w.call("POST", "/subjects", {"type": "building", "name": "Guild Hall"})
        self.w.finish("guild-hall", "start")
        for step in ("details", "art", "dimensions"):
            row = self.w.row("guild-hall", step)
            self.w.fill("guild-hall", row)
            if "pictures" in row["needs"]:
                self.w.run("guild-hall", "generate", step, {"count": 1})
                for s in self.w.pics("guild-hall", step):
                    if s["state"] == "pending":
                        self.w.judge("guild-hall", s["path"], "approved")
            self.w.finish("guild-hall", step)
        # The interior step's own generate is unwired on the shipped template
        # (no recipe for it — a pre-existing gap these tests are not about);
        # mark it done the way the finish action records it, so the views
        # step the tests exercise is reachable.
        doc = self.api.b.store.load("guild-hall")
        self.api.b._ui(doc)["steps"]["interior"] = {"done_at": "2026-12-07T00:00:00+00:00"}
        self.api.b.store.save(doc, propagate=False)
        code, out = self.w.call("POST", "/subjects/guild-hall/sections/views",
                                {"data": {"views": VIEWS, "entries": ENTRIES}})
        self.assertEqual(code, 200, out)

    def run_job(self, args):
        code, job = self.w.call("POST", "/jobs", {"cmd": "generate", "subject": "guild-hall",
                                                  "step": "views", "args": args, "ack_soft": True})
        self.assertEqual(code, 200, job)
        end = time.time() + 30
        while time.time() < end:
            job = self.w.call("GET", f"/jobs/{job['id']}")[1]
            if job.get("status") not in ("queued", "running"):
                break
            time.sleep(0.02)
        return job

    def queued_prompt(self, graph):
        for key in ("prompt", "text"):
            for n in graph.values():
                if isinstance(n, dict) and key in (n.get("inputs") or {}):
                    return n["inputs"][key]
        raise AssertionError("no prompt input in the queued graph")

    def test_undeclared_view_is_refused(self):
        job = self.run_job({"count": 1, "view": "attic"})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("no view called attic", job["error"])
        self.assertIn("outside, hall, error-room", job["error"])

    def test_interior_view_is_not_introduced_as_a_front_view(self):
        """Issue #1766: the building type extension claimed "front view"
        for every picture of a building, so an interior view was
        introduced to the model as a front view — the outside's framing
        pasted over the hall's own words. The type layer now names only
        the subject; a view's framing is its recipe's and its own
        shows text."""
        job = self.run_job({"count": 1, "view": "outside"})
        self.assertEqual(job["status"], "done", job)
        outside_prompt = self.queued_prompt(self.fake.queued[-1])
        self.assertIn("One building, plain background.", outside_prompt)
        outside = [s for s in self.w.pics("guild-hall", "views")
                   if s.get("view_for") == "outside"]
        self.w.judge("guild-hall", outside[0]["path"], "approved")
        job = self.run_job({"count": 1, "view": "hall"})
        self.assertEqual(job["status"], "done", job)
        hall_prompt = self.queued_prompt(self.fake.queued[-1])
        self.assertNotIn("front view", hall_prompt)
        self.assertIn("notice board", hall_prompt)

    def test_based_on_view_waits_for_its_reference(self):
        job = self.run_job({"count": 1, "view": "hall"})
        self.assertEqual(job["status"], "error", job)
        self.assertIn("Approve a picture for the outside view first", job["error"])

    def test_views_generate_tagged_and_conditioned(self):
        job = self.run_job({"count": 1, "view": "outside"})
        self.assertEqual(job["status"], "done", job)
        self.assertIn("steep slate roof", self.queued_prompt(self.fake.queued[-1]))
        outside = [s for s in self.w.pics("guild-hall", "views") if s.get("view_for") == "outside"]
        self.assertEqual(len(outside), 1)
        self.w.judge("guild-hall", outside[0]["path"], "approved")
        approved = next(s for s in self.w.subject("guild-hall")["stills"]
                        if s.get("view_for") == "outside" and s["state"] == "approved")
        kept_name = Path(approved["kept"]).name

        job = self.run_job({"count": 1, "view": "hall"})
        self.assertEqual(job["status"], "done", job)
        # The approved exterior went up as the reference picture, and the
        # interior's own words reached the prompt.
        self.assertIn(kept_name, self.fake.uploaded)
        self.assertIn("notice board", self.queued_prompt(self.fake.queued[-1]))
        hall = [s for s in self.w.pics("guild-hall", "views") if s.get("view_for") == "hall"]
        self.assertEqual(len(hall), 1)

        # The step will not finish while the back-door interior is unmade;
        # the refusal names it. Then it finishes.
        self.w.judge("guild-hall", hall[0]["path"], "approved")
        code, out = self.w.call("POST", "/subjects/guild-hall/steps/views", {"action": "finish"})
        self.assertEqual(code, 409, out)
        self.assertIn("error-room", out.get("error", "") + str(out.get("missing") or ""))
        job = self.run_job({"count": 1, "view": "error-room"})
        self.assertEqual(job["status"], "done", job)
        for s in self.w.pics("guild-hall", "views"):
            if s["state"] == "pending":
                self.w.judge("guild-hall", s["path"], "approved")
        self.w.finish("guild-hall", "views")
        self.assertEqual(self.w.bad, [])


@unittest.skipUnless(shutil.which("node"), "node not available to drive the form plan")
class ViewFormPlan(unittest.TestCase):
    """The generate form's View picker: offered where the step declares
    views (defaulting to the first unfinished one), absent anywhere else."""

    def plan(self, fields, ctx=None):
        script = (
            f"import {{ planForm }} from {json.dumps(str(PLAN_TS))};\n"
            f"const fields = {json.dumps(fields)};\n"
            f"const ctx = {json.dumps(ctx or {})};\n"
            "ctx.word = (s) => String(s).replace(/[-_]+/g, ' ').replace(/^\\w/, (c) => c.toUpperCase());\n"
            "console.log(JSON.stringify(planForm(fields, ctx)));\n"
        )
        out = subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "-e", script],
                             capture_output=True, text=True, cwd=REPO)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    FIELDS = [{"name": "count", "kind": "int", "label": "How many", "default": 2},
              {"name": "view", "kind": "view", "label": "View to make", "ask": "Which view is this for"}]

    def test_picker_offered_with_first_missing_default(self):
        ctx = {"views": VIEWS, "firstMissingView": "hall"}
        by = {p["name"]: p for p in self.plan(self.FIELDS, ctx)}
        view = by["view"]
        self.assertEqual(view["control"], "choice")
        self.assertEqual(view["value"], "hall")
        self.assertEqual([o["value"] for o in view["options"]], ["outside", "hall", "error-room"])
        self.assertEqual(view["options"][0]["label"], "Outside (Exterior)")

    def test_picker_absent_without_declared_views(self):
        by = {p["name"]: p for p in self.plan(self.FIELDS, {"views": []})}
        self.assertEqual(by["view"]["control"], "none")
        self.assertEqual(by["count"]["control"], "number")


if __name__ == "__main__":
    unittest.main()
