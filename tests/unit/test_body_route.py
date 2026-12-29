"""The npc body step's two routes (issue #1218): the mesh route as it
always was, and the sprite route — approved body pictures plus a
measures read taken from them, every measure valued with its
provenance or named UNMEASURED with the reason.

The game is the shipped template game, so the npc type under test is
the one subjects are actually created with.
"""
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver import bodyroute
from depthdriver import flow
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store
from depthdriver.data.bodyroute import build_sprite_read, sprite_read_view
from depthdriver.drivers import proportion
from tests.helpers import RootCase, template_game

PLATE = (199, 30, 191)
SKIN = (235, 200, 180)


def figure(path: Path, *, side: bool = False) -> Path:
    """A measurable figure on a magenta plate, in the proportion
    tests' own shape: head, torso, and legs — split for a front,
    merged for a side."""
    im = Image.new("RGB", (200, 300), PLATE)
    px = im.load()

    def box(x0, x1, y0, y1):
        for x in range(x0, x1):
            for y in range(y0, y1):
                px[x, y] = SKIN

    box(88, 112, 20, 60)          # head
    box(75, 125, 60, 150)         # torso
    if side:
        box(88, 112, 150, 290)    # one leg mass: a profile
    else:
        box(80, 95, 150, 290)     # two legs: a front
        box(105, 120, 150, 290)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def sliver(path: Path) -> Path:
    """A figure too thin to measure: rows enough, no chest or head
    width the reader can divide by."""
    im = Image.new("RGB", (200, 300), PLATE)
    px = im.load()
    for x in range(99, 102):
        for y in range(50, 250):
            px[x, y] = SKIN
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


class BodyRouteCase(RootCase):
    def setUp(self):
        self.root = template_game("bodyroute")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.doc = self.store.create("npc", "Route Tester")
        self.sid = self.doc["id"]

    def set_body(self, data: dict) -> dict:
        doc = self.store.load(self.sid)
        doc["sections"]["body"]["data"] = data
        return self.store.save(doc)

    def approve(self, doc: dict, name: str, *, view: str | None = None,
                kind_path: str | None = None) -> str:
        """Register one still on the body step and approve it, its kept
        file under the subject's own folder; returns the kept path."""
        kept = kind_path or f"depthdriver/subjects/npc/{self.sid}/{name}"
        ui = doc.setdefault("studio", {})
        ui.setdefault("stills", []).append({"path": f"wip/gen/{name}", "step": "body"})
        appr = {"state": "approved", "step": "body", "kept": kept}
        if view:
            appr["view"] = view
        ui.setdefault("approvals", {})[f"wip/gen/{name}"] = appr
        return kept

    def body_row(self, doc: dict, stills: list[dict]) -> dict:
        rows = flow.states(self.game, doc, stills, pictures=picreg)
        return next(r for r in rows if r["id"] == "body")


class MeshRouteTests(BodyRouteCase):
    """The mesh route is the contract as it stood: an approved mesh
    finishes the step, and nothing about the sprite option moves it."""

    def test_no_route_named_is_the_mesh_route_and_gaps_without_a_mesh(self):
        doc = self.set_body({"measures": ["head"], "shape": "Plain."})
        row = self.body_row(doc, [])
        self.assertEqual(row["route"], "mesh")
        self.assertEqual(row["finish_blocker"], "no_mesh")
        self.assertFalse(row["can_finish"])

    def test_an_approved_mesh_finishes_the_step(self):
        doc = self.set_body({"measures": ["head"], "shape": "Plain.", "route": "mesh"})
        stills = [{"path": "wip/gen/body.glb", "kind": "mesh", "state": "approved", "step": "body"}]
        row = self.body_row(doc, stills)
        self.assertIsNone(row["finish_blocker"])

    def test_a_sprite_read_does_not_satisfy_the_mesh_route(self):
        doc = self.set_body({"measures": ["head"], "shape": "Plain.", "route": "mesh"})
        kept = self.approve(doc, "front.png", view="front")
        figure(self.root / kept)
        self.store.save(doc)
        with self.assertRaisesRegex(ValueError, "mesh route"):
            build_sprite_read(self.store, "npc", self.sid)


class SpriteRouteGateTests(BodyRouteCase):
    """The sprite route's finish contract, in flow's own states."""

    DATA = {"measures": ["head", "aspect"], "shape": "Plain.", "route": "sprite"}

    def test_sprite_route_without_pictures_asks_for_a_picture(self):
        doc = self.set_body(dict(self.DATA))
        row = self.body_row(doc, [])
        self.assertEqual(row["route"], "sprite")
        self.assertEqual(row["finish_blocker"], "no_approved")

    def test_sprite_route_with_pictures_asks_for_the_read(self):
        doc = self.set_body(dict(self.DATA))
        kept = self.approve(doc, "front.png", view="front")
        figure(self.root / kept)
        self.store.save(doc)
        stills = [{"path": kept, "kind": "still", "state": "approved", "step": "body", "view": "front"}]
        row = self.body_row(doc, stills)
        self.assertEqual(row["finish_blocker"], "no_measures_read")

    def test_a_current_read_finishes_the_step(self):
        doc = self.set_body(dict(self.DATA))
        kept = self.approve(doc, "front.png", view="front")
        figure(self.root / kept)
        self.store.save(doc)
        build_sprite_read(self.store, "npc", self.sid, by="tests")
        doc = self.store.load(self.sid)
        stills = [{"path": kept, "kind": "still", "state": "approved", "step": "body", "view": "front"}]
        row = self.body_row(doc, stills)
        self.assertIsNone(row["finish_blocker"])

    def test_a_moved_measure_list_stales_the_read(self):
        doc = self.set_body(dict(self.DATA))
        kept = self.approve(doc, "front.png", view="front")
        figure(self.root / kept)
        self.store.save(doc)
        build_sprite_read(self.store, "npc", self.sid, by="tests")
        doc = self.store.load(self.sid)
        doc["sections"]["body"]["data"]["measures"] = ["head"]
        stills = [{"path": kept, "kind": "still", "state": "approved", "step": "body", "view": "front"}]
        row = self.body_row(doc, stills)
        self.assertEqual(row["finish_blocker"], "stale_measures_read")

    def test_a_type_without_the_option_ignores_a_sprite_route(self):
        # The character body step declares no route field: a record that
        # names sprite there anyway is on the mesh route, as always.
        doc = self.store.create("character", "No Option")
        doc["sections"]["body"]["data"] = {
            "measures": ["head"], "shape": "Plain.", "route": "sprite", "bands": {}}
        self.store.save(doc)
        rows = flow.states(self.game, doc, [], pictures=picreg)
        row = next(r for r in rows if r["id"] == "body")
        self.assertIsNone(row["route"])
        self.assertEqual(row["finish_blocker"], "no_mesh")


class SpriteReadTests(BodyRouteCase):
    """The read itself: values with provenance, unmeasured with
    reasons, and the refusals that keep it honest."""

    def test_values_carry_their_provenance(self):
        doc = self.set_body({"measures": ["head", "aspect"], "shape": "Plain.", "route": "sprite"})
        kept = self.approve(doc, "front.png", view="front")
        figure(self.root / kept)
        self.store.save(doc)
        out = build_sprite_read(self.store, "npc", self.sid, by="tests")
        read = out["sections"]["body"]["read"]
        self.assertEqual(read["kind"], "sprite-measures")
        self.assertEqual(read["taken_by"], "tests")
        by_id = {e["id"]: e for e in read["measures"]}
        head = by_id["head"]
        # The figure's head box sits straight on its torso with no neck,
        # so the reader takes the head at the chest's width — the same
        # read the proportion tests' gate for this shape expects.
        self.assertEqual(head["px"], {"head_px": 50, "chest_px": 50})
        self.assertEqual(head["value"], head["px"]["head_px"] / head["px"]["chest_px"])
        self.assertEqual(head["view"], "front")
        self.assertEqual(head["from"]["picture"], kept)
        self.assertEqual(head["from"]["view_from"], "the picture's view tag")
        self.assertIn("value", by_id["aspect"])
        view = sprite_read_view(self.store, "npc", self.sid)
        self.assertTrue(view["read_current"])
        self.assertEqual(view["route"], "sprite")

    def test_a_measure_with_no_picture_of_its_view_is_unmeasured(self):
        doc = self.set_body({"measures": ["ears"], "shape": "Plain.", "route": "sprite"})
        kept = self.approve(doc, "side.png", view="side")
        figure(self.root / kept, side=True)
        self.store.save(doc)
        out = build_sprite_read(self.store, "npc", self.sid)
        (entry,) = out["sections"]["body"]["read"]["measures"]
        self.assertIn("unmeasured", entry)
        self.assertIn("front", entry["unmeasured"])

    def test_an_unmeasurable_silhouette_is_unmeasured_with_its_reason(self):
        doc = self.set_body({"measures": ["head"], "shape": "Plain.", "route": "sprite"})
        kept = self.approve(doc, "front.png", view="front")
        sliver(self.root / kept)
        self.store.save(doc)
        out = build_sprite_read(self.store, "npc", self.sid)
        (entry,) = out["sections"]["body"]["read"]["measures"]
        self.assertIn("unmeasured", entry)
        self.assertIn("too small to measure", entry["unmeasured"])

    def test_an_untagged_picture_is_read_by_its_own_classification(self):
        doc = self.set_body({"measures": ["head"], "shape": "Plain.", "route": "sprite"})
        kept = self.approve(doc, "body.png")
        figure(self.root / kept)
        self.store.save(doc)
        out = build_sprite_read(self.store, "npc", self.sid)
        (entry,) = out["sections"]["body"]["read"]["measures"]
        self.assertEqual(entry["view"], "front")
        self.assertEqual(entry["from"]["view_from"],
                         "the silhouette reader's classification")

    def test_the_refusals(self):
        # No route option on the type at all.
        self.store.create("character", "Mesh Only")
        with self.assertRaisesRegex(ValueError, "declares no body route"):
            build_sprite_read(self.store, "character", "mesh-only")
        # Sprite route named but no measures listed.
        doc = self.set_body({"shape": "Plain.", "route": "sprite"})
        self.store.save(doc)
        with self.assertRaisesRegex(ValueError, "no measures"):
            build_sprite_read(self.store, "npc", self.sid)
        # Measures listed but no approved picture to read.
        doc = self.set_body({"measures": ["head"], "shape": "Plain.", "route": "sprite"})
        self.store.save(doc)
        with self.assertRaisesRegex(ValueError, "no approved picture"):
            build_sprite_read(self.store, "npc", self.sid)
        # A name that is not a measure.
        doc = self.set_body({"measures": ["wingspan"], "shape": "Plain.", "route": "sprite"})
        kept = self.approve(doc, "front.png", view="front")
        figure(self.root / kept)
        self.store.save(doc)
        with self.assertRaisesRegex(ValueError, "unknown measure"):
            build_sprite_read(self.store, "npc", self.sid)


class McpSurfaceTests(RootCase):
    """The option's MCP surface: the art-needs map speaks for the
    sprite route, and body_read / body_route take and show the read."""

    def setUp(self):
        self.root = template_game("bodyroute-mcp")
        self.game = load_game(self.root)
        from depthdriver.studio.backend import Backend
        self.backend = Backend(self.game)
        self.store = self.backend.store
        self.doc = self.store.create("npc", "Mcp Tester")
        self.sid = self.doc["id"]
        doc = self.store.load(self.sid)
        doc["sections"]["body"]["data"] = {
            "measures": ["head", "aspect"], "shape": "Plain.", "route": "sprite"}
        kept = f"depthdriver/subjects/npc/{self.sid}/front.png"
        figure(self.root / kept)
        ui = doc.setdefault("studio", {})
        ui["stills"] = [{"path": "wip/gen/front.png", "step": "body"}]
        ui["approvals"] = {"wip/gen/front.png": {
            "state": "approved", "step": "body", "kept": kept, "view": "front"}}
        self.store.save(doc)

    def call(self, name, args=None, write=False):
        import io
        import json as json_mod
        from depthdriver.mcp.server import serve
        from tests.helpers import mcp_route
        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(self.backend, write=write, by="tests",
              inp=io.StringIO(json_mod.dumps(req) + "\n"), out=out)
        row = json_mod.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json_mod.loads(content[0]["text"])

    def body_step(self, needs: dict) -> dict:
        return next(s for s in needs["steps"] if s["id"] == "body")

    def test_art_needs_names_the_read_and_body_read_closes_it(self):
        needs = self.call("art_needs", {"type": "npc", "id": self.sid})
        step = self.body_step(needs)
        self.assertEqual(step["state"], "blocked")
        self.assertEqual(step["finish_blocker"], "no_measures_read")
        self.assertEqual(step["needs"], ["pictures"])
        self.assertIsNone(step["needs_kind"])
        self.assertIn("sprite route", step["blocker"])
        self.assertIn("body_read", step["blocker"])

        view = self.call("body_read", {"type": "npc", "id": self.sid}, write=True)
        self.assertEqual(view["route"], "sprite")
        self.assertTrue(view["read_current"])
        by_id = {e["id"]: e for e in view["read"]["measures"]}
        self.assertIn("value", by_id["head"])
        self.assertEqual(by_id["head"]["from"]["view"], "front")

        shown = self.call("body_route", {"type": "npc", "id": self.sid})
        self.assertTrue(shown["read_current"])

        needs = self.call("art_needs", {"type": "npc", "id": self.sid})
        step = self.body_step(needs)
        self.assertEqual(step["state"], "filled")
        self.assertIsNone(step["finish_blocker"])

    def test_body_read_refused_without_write(self):
        got = self.call("body_read", {"type": "npc", "id": self.sid})
        self.assertTrue(got.get("isError") or got.get("error"))


class ProportionPrimitiveTests(unittest.TestCase):
    def test_measure_vocabulary(self):
        self.assertEqual(proportion.measure_views("ears"), ("front",))
        self.assertEqual(proportion.measure_views("aspect"), ("front", "side", "back"))
        self.assertIsNone(proportion.measure_views("wingspan"))
        self.assertEqual(proportion.measure_field("head"), "head_ratio")
        self.assertIsNone(proportion.measure_field("ears"))
        self.assertIn("head", proportion.measure_names())


if __name__ == "__main__":
    unittest.main()
