"""The story-scene starter type (issue #227, docs/design/story-scenes.md).

A scene is a subject: details with its play facts, a cast step whose fixed
cast are `features` links (the player character is a role marker, never a
subject), a panel table, one ordered beat table for the script — dialogue
*keys* only, the words live with the dialogue — and variant panel sets as
data. These tests pin that record shape on the shipped template, on both
storage backends, and through the export contract (which carries sections
and links generically, so the proof is tests, not new export code).
"""
from __future__ import annotations

import unittest

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link, export_data, graph, load_relations, relation_for
from tests.helpers import REPO, cleanup, fresh_game

TEMPLATE = REPO / "depthdriver" / "templates" / "game"

DETAILS = {"summary": "Caught at the bins and talked into delving.",
           "plays_once": True, "skippable": True, "trigger": "after_creation"}
CAST = {"player_character": True}
PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot"},
    {"id": "caught", "description": "The receptionist, arms folded, looking down.",
     "cast": ["guild-receptionist"], "player": "over-shoulder", "framing": "close two-shot"},
]
BEATS = [
    {"panel": "bins", "speaker": "", "player": False,
     "lines": ["scene.bins.1"], "variant": ""},
    {"panel": "caught", "speaker": "guild-receptionist", "player": False,
     "lines": ["scene.caught.1", "scene.caught.2"], "variant": ""},
    {"panel": "", "speaker": "", "player": True,
     "lines": ["scene.reply.1"], "variant": ""},
    {"panel": "caught", "speaker": "guild-receptionist", "player": False,
     "lines": ["scene.caught.3"], "variant": "with-bread"},
]
VARIANTS = [{"name": "with-bread", "when": "has_bread", "panels": ["bins", "caught"]}]
SECTIONS = {"details": DETAILS, "cast": CAST, "panels": {"panels": PANELS},
            "script": {"beats": BEATS}, "variants": {"variants": VARIANTS}}


def template_game(backend: str):
    """A fresh copy of the shipped template game on the given storage backend."""
    root = fresh_game(TEMPLATE)
    cfg = root / "depthdriver.toml"
    text = cfg.read_text(encoding="utf-8").replace("{name}", "Scenes")
    if backend != "sqlite":
        text = text.replace('backend = "sqlite"', f'backend = "{backend}"')
    cfg.write_text(text, encoding="utf-8")
    return root


def filled_store(root) -> Store:
    """A store holding one filled story scene and its two cast members."""
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("npc", "Guild Receptionist", "guild-receptionist")
    store.create("character", "Warden", "warden")
    store.create("item", "Loaf", "loaf")
    store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
    doc = store.load("caught-at-the-bins")
    for step, data in SECTIONS.items():
        doc["sections"][step]["data"] = data
    store.save(doc)
    add_link(store, "story-scene", "caught-at-the-bins", "features", "npc/guild-receptionist")
    add_link(store, "story-scene", "caught-at-the-bins", "features", "character/warden")
    return store


class TemplateShape(unittest.TestCase):
    def setUp(self):
        self.root = template_game("sqlite")
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def test_template_loads_clean(self):
        self.assertEqual(self.game.problems, [])
        self.assertIn("story-scene", self.game.types)

    def test_steps_and_columns(self):
        spec = self.game.types["story-scene"]
        self.assertEqual([s["id"] for s in spec["steps"]],
                         ["details", "cast", "panels", "script", "variants"])
        for step in spec["steps"]:
            if step["id"] == "panels":
                continue  # the panels step makes the pictures (scene-panel-art, #228)
            self.assertEqual(step["actions"], [], f"step {step['id']} must not generate")
        panels_step = next(s for s in spec["steps"] if s["id"] == "panels")
        self.assertEqual(panels_step["actions"], ["generate", "variant", "tune", "review"])
        self.assertEqual(panels_step["needs"], ["panels"])

        def field(step_id, key):
            step = next(s for s in spec["steps"] if s["id"] == step_id)
            return next(f for f in step["fields"] if f.get("key") == key)

        details = {f["key"]: f for f in spec["steps"][0]["fields"]}
        self.assertEqual(details["summary"]["kind"], "long")
        self.assertEqual(details["plays_once"]["kind"], "bool")
        self.assertEqual(details["skippable"]["kind"], "bool")
        self.assertEqual(details["trigger"]["kind"], "text")

        cast = field("cast", "player_character")
        self.assertEqual(cast["kind"], "bool")

        panels = field("panels", "panels")
        self.assertEqual(panels["kind"], "table")
        self.assertTrue(panels["required"])
        self.assertEqual([c["key"] for c in panels["columns"]],
                         ["id", "description", "cast", "player", "framing"])
        framing = next(c for c in panels["columns"] if c["key"] == "player")
        self.assertEqual(framing["kind"], "choice")
        self.assertEqual(framing["options"],
                         ["absent", "from-behind", "silhouette", "hands",
                          "over-shoulder", "hooded", "slot"])
        self.assertEqual(framing["default"], "absent")
        self.assertEqual(framing["labels"]["slot"], "Character slot (layered panel)")

        beats = field("script", "beats")
        self.assertEqual(beats["kind"], "table")
        self.assertTrue(beats["required"])
        self.assertEqual([c["key"] for c in beats["columns"]],
                         ["panel", "speaker", "player", "lines", "variant"])
        speaker = next(c for c in beats["columns"] if c["key"] == "speaker")
        self.assertEqual(speaker["kind"], "subject")
        self.assertEqual(speaker["of"], ["character", "npc"])
        self.assertEqual(next(c for c in beats["columns"] if c["key"] == "lines")["kind"], "list")

        variants = field("variants", "variants")
        self.assertEqual([c["key"] for c in variants["columns"]], ["name", "when", "panels"])

    def test_features_relation_is_declared(self):
        rel = relation_for(load_relations(self.game), "features")
        self.assertIsNotNone(rel)
        self.assertEqual(rel["from"], ["story-scene"])
        self.assertEqual(rel["to"], ["character", "npc"])
        self.assertEqual(rel["inverse"], "appears_in")

    def test_panels_recipe_declares_the_cinematic_size(self):
        recipe = self.game.recipe("story-scene", "panels")
        self.assertIsNotNone(recipe, "the panels step needs a recipe before its actions are wired")
        self.assertEqual(recipe["size"], "1280x720")
        self.assertEqual(recipe["role"], "place")

    def test_recipe_size_parsing(self):
        from depthdriver.drivers.run import RunError, recipe_size

        self.assertEqual(recipe_size({"size": "1280x720"}), (1280, 720))
        self.assertEqual(recipe_size({"size": [640, 480]}), (640, 480))
        self.assertIsNone(recipe_size({}))
        self.assertIsNone(recipe_size(None))
        with self.assertRaises(RunError):
            recipe_size({"size": "wide"})

    def test_scene_style_lock_replaces_the_game_lock(self):
        # The design's distinct treatment: the scene type's lock is replace-mode,
        # so a panel prompt starts from the scene look alone — the game lock's
        # words never reach it — while an ordinary type extends the game lock.
        scene = self.game.style_for("story-scene")
        self.assertEqual(scene["mode"], "replace")
        self.assertIn("cinematic story panel", scene["prompt"])
        self.assertNotIn("Game art", scene["prompt"])
        npc = self.game.style_for("npc")
        self.assertEqual(npc["mode"], "extend")
        self.assertIn("Game art", npc["prompt"])


class RoundTrip(unittest.TestCase):
    def check_backend(self, backend):
        root = template_game(backend)
        try:
            store = filled_store(root)
            again = Store(store.game, Layout.real(store.game))
            doc = again.load("caught-at-the-bins")
            for step, data in SECTIONS.items():
                self.assertEqual(doc["sections"][step]["data"], data,
                                 f"{backend}: section {step} did not round-trip")
            self.assertEqual([(l["rel"], l["id"]) for l in doc["links"]],
                             [("features", "guild-receptionist"), ("features", "warden")])
        finally:
            cleanup(root)

    def test_sqlite_backend(self):
        self.check_backend("sqlite")

    def test_files_backend(self):
        self.check_backend("files")


class Links(unittest.TestCase):
    def setUp(self):
        self.root = template_game("sqlite")
        self.store = filled_store(self.root)

    def tearDown(self):
        cleanup(self.root)

    def test_features_refuses_a_subject_that_cannot_appear(self):
        with self.assertRaisesRegex(ValueError, "does not point at item"):
            add_link(self.store, "story-scene", "caught-at-the-bins", "features", "item/loaf")

    def test_graph_reads_the_inverse_from_the_cast_side(self):
        g = graph(self.store, "npc", "guild-receptionist")
        in_links = [(n["rel"], n["id"]) for n in g["neighbours"] if n["direction"] == "in"]
        self.assertEqual(in_links, [("appears_in", "caught-at-the-bins")])


class Export(unittest.TestCase):
    def setUp(self):
        self.root = template_game("sqlite")
        self.store = filled_store(self.root)

    def tearDown(self):
        cleanup(self.root)

    def test_subject_export_carries_the_sections_verbatim(self):
        # store.export validates the document against the export schema
        # itself and raises when it does not fit the contract.
        out = self.store.export("caught-at-the-bins")
        self.assertEqual(out["type"], "story-scene")
        for step, data in SECTIONS.items():
            self.assertEqual(out["sections"][step]["data"], data, f"section {step}")

    def test_data_export_carries_the_cast_links(self):
        doc = export_data(self.store)
        scene = next(s for s in doc["subjects"] if s["id"] == "caught-at-the-bins")
        self.assertEqual([(l["rel"], l["id"]) for l in scene["links"]],
                         [("features", "guild-receptionist"), ("features", "warden")])


if __name__ == "__main__":
    unittest.main()
