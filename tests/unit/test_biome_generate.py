"""Generate on an environment's art step names the step's materials
(issue #683).

The biome art step's fields carry no words of their own — no look, and
nothing compose speaks (its tiles are a pick, its palette a list, its
wang a table) — so its generate ask was the style lock, the type line
and the recipe's "one seamless material": framing with nothing named
to draw. On the live rig Klein answered that ask with a flat grey-green
field at the correct 1024x1024, run after run, while every generate
case whose ask named its content passed on the same setup. A generate
run now names the materials the step's tiles data declares, the way
the tile action names its one material — and the fill recipes ask for
a texture with a surface, the half that makes the model draw one: on
the rig, the name alone only changed the flat field's colour, and the
surface words alone still dropped a run to grayscale; the composed
ask passed three seeds in a row. (The surface words first shipped as
a fixed prescription — fine grain, cracks and speckles — which named
one pale gritty surface whatever material was asked for, until two
materials made from it came back indistinguishable and a Wang blend
of them read flat; they now name the material's own fine surface
detail, issue #752.) The naming half is what these tests pin.

Generation here runs through the real backend with a fake ComfyUI, so
what is asserted is the prompt text the run actually queues.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from depthdriver.config.load import load_game
from depthdriver.studio.backend import Backend
from depthdriver.studio.server import make_api
from tests.helpers import REPO, cleanup, fresh_game
from tests.unit.test_studio import FakeComfy
from tests.walk import Walk

TEMPLATE = REPO / "depthdriver" / "templates" / "game"


def template_game() -> Path:
    root = fresh_game(TEMPLATE)
    cfg = root / "depthdriver.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Biome generate"),
                   encoding="utf-8")
    return root


def queued_prompt(graph) -> str:
    for key in ("prompt", "text"):
        for n in graph.values():
            if isinstance(n, dict) and key in (n.get("inputs") or {}):
                return n["inputs"][key]
    raise AssertionError("no prompt input in the queued graph")


class MaterialWords(unittest.TestCase):
    """The helper's reading of the two tiles shapes, and of no tiles."""

    def setUp(self):
        self.root = template_game()
        self.backend = Backend(load_game(self.root))

    def tearDown(self):
        cleanup(self.root)

    def words(self, fields):
        return self.backend._material_words(fields)

    def test_a_pick_of_one_piece_names_it(self):
        self.assertEqual(self.words({"tiles": ["floor"]}), "The material is floor.")

    def test_a_pick_of_several_names_them_all_once(self):
        self.assertEqual(self.words({"tiles": ["floor", "wall", "floor"]}),
                         "The materials are floor, wall.")

    def test_table_rows_speak_their_names(self):
        rows = [{"piece": "floor", "name": "cracked basalt", "seamless": True},
                {"piece": "path", "name": "pale gravel", "seamless": True}]
        self.assertEqual(self.words({"tiles": rows}),
                         "The materials are cracked basalt, pale gravel.")

    def test_a_nameless_table_row_falls_back_to_its_piece(self):
        self.assertEqual(self.words({"tiles": [{"piece": "roof", "name": ""}]}),
                         "The material is roof.")

    def test_no_tiles_data_and_empty_tiles_say_nothing(self):
        self.assertEqual(self.words({}), "")
        self.assertEqual(self.words({"tiles": []}), "")
        self.assertEqual(self.words({"look": "A wooden barrel"}), "")


class BiomeArtGenerate(unittest.TestCase):
    """End to end: a biome walked to its art step, generate queued."""

    def setUp(self):
        self.root = template_game()
        self.game = load_game(self.root)
        self.api = make_api(self.game, False)
        self.fake = FakeComfy()
        self.api.b.comfy_client = self.fake
        self.w = Walk(self.api, "biome-generate")

    def tearDown(self):
        cleanup(self.root)

    def open_art(self, sid: str) -> None:
        """Fill and finish every step before art, then fill art itself —
        the smoke walk's way: a step that needs a picture gets one made
        and approved first."""
        rows = self.w.subject(sid)["steps"]
        ids = [r["id"] for r in rows]
        for row in rows[:ids.index("art")]:
            self.w.fill(sid, row)
            if "pictures" in (row.get("needs") or []):
                job = self.w.run(sid, "generate", row["id"], {"count": 1})
                self.assertEqual(job["status"], "done", job)
                for s in self.w.pics(sid, row["id"]):
                    if s["state"] == "pending":
                        self.w.judge(sid, s["path"], "approved")
            self.w.finish(sid, row["id"])
        self.w.fill(sid, rows[ids.index("art")])

    def set_art_data(self, sid: str, data: dict) -> None:
        doc = self.api.b.store.load(sid)
        doc["sections"]["art"]["data"].update(data)
        self.api.b.store.save(doc, propagate=False)

    def test_generate_on_biome_art_names_the_picked_material(self):
        self.w.call("POST", "/subjects", {"type": "biome", "name": "Test Biome"})
        sid = "test-biome"
        self.open_art(sid)
        # The smoke case's declaration: the step's tiles pick is the
        # floor tile — the material the run makes.
        self.set_art_data(sid, {"tiles": ["floor"]})
        job = self.w.run(sid, "generate", "art", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        prompt = queued_prompt(self.fake.queued[-1])
        self.assertIn("One seamless texture that fills the whole frame", prompt)
        self.assertIn("The material is floor.", prompt)

    def test_generate_on_an_item_step_names_no_material(self):
        # A step with no tiles data keeps its ask as it was: the item's
        # own look carries the content, and no material words appear.
        self.w.call("POST", "/subjects", {"type": "item", "name": "Gold"})
        self.w.finish("gold", "start")
        self.w.fill("gold", self.w.row("gold", "details"))
        self.w.finish("gold", "details")
        self.w.fill("gold", self.w.row("gold", "art"))
        job = self.w.run("gold", "generate", "art", {"count": 1})
        self.assertEqual(job["status"], "done", job)
        prompt = queued_prompt(self.fake.queued[-1])
        self.assertNotIn("The material is", prompt)


if __name__ == "__main__":
    unittest.main()
