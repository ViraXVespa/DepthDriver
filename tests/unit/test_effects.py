"""The effects layer class (issue #2897): a panel's effects,
declared as data — a kind, a source, a place and depth in the
stack, a blend, a timing — and laid by the tooling as layers.

The declarations stood nowhere before this class: treatments
modify declared content's rendering and carry no source,
geometry, blend or depth, and the benchmark's effects-class
content rode as panel prose. What stands proven here: the reader
carries a panel's rows as data in the declaration's own shape;
the scene check judges the rows against the vocabularies; the
leg lays a panel's over-frame effects over its approved picture
from each source (a procedural render, standing art, a declared
plate), names the lower depths and the unperformed kinds in its
account, refuses in plain words where a declaration's material
does not stand, and renders the same declarations over the same
picture byte for byte the same.
"""
from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store
from depthdriver.data import _scene_effect_problems, refs
from depthdriver.style import effects as effects_mod
from depthdriver.style import effects_render
from depthdriver.style import panels as panel_comp
from tests.helpers import RootCase, template_game

PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot"},
    {"id": "caught", "description": "The receptionist, arms folded.",
     "cast": [], "player": "over-shoulder", "framing": "close two-shot"},
]
EFFECTS = [
    {"panel": "bins", "key": "static", "kind": "static",
     "source": "procedural", "strength": 0.5, "shape": "loop",
     "from": "faint", "to": "dense", "at": "throughout"},
    {"panel": "bins", "key": "flash", "kind": "flash",
     "source": "procedural", "strength": 0.25},
    {"panel": "bins", "key": "backglow", "kind": "glow",
     "source": "procedural", "depth": "over-plate",
     "words": "a blue glow behind the bins"},
    {"panel": "bins", "key": "bolt", "kind": "lightning",
     "source": "procedural"},
    {"panel": "bins", "key": "drift", "kind": "snow",
     "source": "procedural"},
]


def _png(path: Path, size=(640, 360), colour=(30, 34, 48)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


def _plate(path: Path) -> Path:
    """A flat-ground plate: a white bolt-block on magenta."""
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (200, 200), (255, 0, 255))
    for x in range(80, 120):
        for y in range(40, 160):
            im.putpixel((x, y), (250, 250, 250))
    im.save(path)
    return path


class EffectsCase(RootCase):
    def setUp(self):
        self.root = template_game("Panel effects")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("story-scene", "Caught at the Bins",
                          "caught-at-the-bins")
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": PANELS, "effects": EFFECTS}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")

    def approve_picture(self, panel: str) -> str:
        rel = f"wip/panels/{panel}.png"
        _png(self.root / rel)
        doc = self.store.load("caught-at-the-bins")
        picreg.add_picture(doc, {"file": rel, "state": "approved",
                                 "step": "panels", "panel": panel})
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        return rel

    def set_effects(self, rows):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"]["effects"] = rows
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")

    def lay(self, panel: str = "bins", **kw) -> dict:
        return effects_mod.effects_panel(self.game, self.store, self.doc,
                                         "panels", panel, **kw)


class TheReading(EffectsCase):
    def test_a_panels_effects_stand_as_data_in_the_declared_shape(self):
        fields = {"panels": PANELS, "effects": EFFECTS}
        rows = {r["key"]: r for r in panel_comp.panel_effects(fields, "bins")}
        self.assertEqual(rows["static"]["kind"], "static")
        self.assertEqual(rows["static"]["strength"], 0.5)
        self.assertEqual(rows["static"]["shape"], "loop")
        self.assertEqual(rows["static"]["from"], "faint")
        self.assertEqual(rows["backglow"]["depth"], "over-plate")
        self.assertEqual(panel_comp.panel_effects(fields, "caught"), [])

    def test_a_row_with_no_key_or_kind_declares_nothing(self):
        fields = {"effects": [{"panel": "bins", "kind": "static"},
                              {"panel": "bins", "key": "x"},
                              {"panel": "bins", "key": "y",
                               "kind": "static"}]}
        rows = panel_comp.panel_effects(fields, "bins")
        self.assertEqual([r["key"] for r in rows], ["y"])


class TheCheck(EffectsCase):
    def problems(self, rows):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"]["effects"] = rows
        return [text for _sec, text in _scene_effect_problems(
            doc, {"bins", "caught"})]

    def test_the_fixture_rows_stand_clean(self):
        self.assertEqual(self.problems(EFFECTS), [])

    def test_an_undeclared_panel_and_a_doubled_key_are_named(self):
        rows = [{"panel": "doorway", "key": "a", "kind": "static"},
                {"panel": "bins", "key": "b", "kind": "static"},
                {"panel": "bins", "key": "b", "kind": "flash"}]
        text = " ".join(self.problems(rows))
        self.assertIn("does not declare", text)
        self.assertIn("stands twice", text)

    def test_the_vocabularies_and_the_sources_are_judged(self):
        rows = [{"panel": "bins", "key": "a", "kind": "strobe"},
                {"panel": "bins", "key": "b", "kind": "glow",
                 "depth": "under-frame"},
                {"panel": "bins", "key": "c", "kind": "glow",
                 "source": "art"},
                {"panel": "bins", "key": "d", "kind": "glow",
                 "source": "plate", "art": "storm"},
                {"panel": "bins", "key": "e", "kind": "static",
                 "strength": 1.5},
                {"panel": "bins", "key": "f", "kind": "static",
                 "shape": "ramp", "from": "faint"}]
        text = " ".join(self.problems(rows))
        self.assertIn("kind 'strobe'", text)
        self.assertIn("depth 'under-frame'", text)
        self.assertIn("names no art subject", text)
        self.assertIn("names no form", text)
        self.assertIn("strength 1.5", text)
        self.assertIn("states one end of its change", text)


class TheLaying(EffectsCase):
    def test_the_over_frame_effects_are_laid_and_the_rest_named(self):
        self.approve_picture("bins")
        account = self.lay()
        rows = {e["key"]: e for e in account["effects"]}
        self.assertEqual(rows["static"]["performed"], "laid")
        self.assertEqual(rows["flash"]["performed"], "laid")
        self.assertEqual(rows["static"]["shape"], "loop")
        self.assertIsNone(rows["backglow"]["performed"])
        self.assertIn("over-plate", rows["backglow"]["note"])
        self.assertEqual(rows["bolt"]["performed"], "laid")
        self.assertIsNone(rows["drift"]["performed"])
        self.assertIn("no procedural render", rows["drift"]["note"])
        out = Image.open(self.root / account["output"])
        self.assertEqual(out.size, (640, 360))
        changed = sum(1 for x in range(0, 640, 7) for y in range(0, 360, 7)
                      if out.getpixel((x, y)) != (30, 34, 48))
        self.assertGreater(changed, 100)

    def test_the_same_declarations_render_byte_for_byte(self):
        self.approve_picture("bins")
        first = self.lay(out="wip/one.effects.png")
        second = self.lay(out="wip/two.effects.png")
        digest = lambda rel: hashlib.sha256(
            (self.root / rel).read_bytes()).hexdigest()
        self.assertEqual(digest(first["output"]), digest(second["output"]))

    def test_standing_art_is_laid_from_its_subject(self):
        self.store.create("npc", "Storm Front", "storm-front")
        rel = "subjects/npc/storm-front/front.png"
        _png(self.root / rel, colour=(240, 240, 240))
        doc = self.store.load("storm-front")
        picreg.add_picture(doc, {"file": rel, "state": "approved",
                                 "step": "portrait"})
        self.store.save(doc)
        self.set_effects([{"panel": "bins", "key": "wash", "kind": "custom",
                           "source": "art", "art": "storm-front",
                           "strength": 1}])
        self.approve_picture("bins")
        account = self.lay()
        self.assertEqual(account["effects"][0]["performed"], "laid")
        out = Image.open(self.root / account["output"])
        self.assertEqual(out.getpixel((320, 180)), (240, 240, 240))

    def test_a_declared_plate_is_keyed_trimmed_and_laid(self):
        self.store.create("npc", "Storm Plate", "storm-plate")
        src = _plate(self.root / "outside" / "bolt.png")
        refs.add_ref(self.store, "npc", "storm-plate", src,
                     tags=["bolt-plate"])
        self.set_effects([{"panel": "bins", "key": "bolt", "kind": "custom",
                           "source": "plate", "art": "storm-plate",
                           "form": "bolt-plate"}])
        self.approve_picture("bins")
        account = self.lay()
        self.assertEqual(account["effects"][0]["performed"], "laid")
        out = Image.open(self.root / account["output"])
        self.assertEqual(out.getpixel((320, 180)), (250, 250, 250))
        self.assertEqual(out.getpixel((4, 4)), (30, 34, 48))


class ThePerKindLaying(EffectsCase):
    """The per-kind performers laid through the leg (issue
    #3213): a drawn custom form and a transform custom form
    stand performed in the account, over the panel's own
    picture."""

    def test_a_drawn_and_a_transform_custom_are_laid(self):
        self.set_effects([
            {"panel": "bins", "key": "wipe-blocks", "kind": "custom",
             "source": "procedural", "strength": 0.6,
             "words": "magenta-pink rectangular wipe blocks"},
            {"panel": "bins", "key": "warp", "kind": "custom",
             "source": "procedural", "strength": 0.7,
             "words": "a cyan-teal liquid-refraction warp"},
            {"panel": "bins", "key": "unnamed-form", "kind": "custom",
             "source": "procedural"}])
        self.approve_picture("bins")
        account = self.lay()
        rows = {e["key"]: e for e in account["effects"]}
        self.assertEqual(rows["wipe-blocks"]["performed"], "laid")
        self.assertEqual(rows["warp"]["performed"], "laid")
        self.assertIsNone(rows["unnamed-form"]["performed"])
        self.assertIn("no procedural render",
                      rows["unnamed-form"]["note"])
        self.set_effects([
            {"panel": "bins", "key": "wipe-blocks", "kind": "custom",
             "source": "procedural", "strength": 0.6,
             "words": "magenta-pink rectangular wipe blocks"}])
        account = self.lay(out="wip/wipe.effects.png")
        out = Image.open(self.root / account["output"])
        magenta = sum(1 for x in range(0, 640, 5)
                      for y in range(0, 360, 5)
                      if out.getpixel((x, y))[0] > 120
                      and out.getpixel((x, y))[2] > 80
                      and out.getpixel((x, y))[1] < 90)
        self.assertGreater(magenta, 20)


class TheRefusals(EffectsCase):
    def test_a_panel_that_does_not_stand_refuses(self):
        with self.assertRaises(effects_mod.EffectsError) as caught:
            self.lay("doorway")
        self.assertIn("no panel called doorway", str(caught.exception))

    def test_a_panel_with_no_approved_picture_refuses(self):
        with self.assertRaises(effects_mod.EffectsError) as caught:
            self.lay("bins")
        self.assertIn("no approved picture", str(caught.exception))

    def test_a_panel_declaring_no_effects_refuses(self):
        self.approve_picture("caught")
        with self.assertRaises(effects_mod.EffectsError) as caught:
            self.lay("caught")
        self.assertIn("declares no effects", str(caught.exception))

    def test_a_gap_in_the_named_material_refuses_once_naming_it(self):
        self.set_effects([{"panel": "bins", "key": "wash", "kind": "custom",
                           "source": "art", "art": "no-such-subject"}])
        self.approve_picture("bins")
        with self.assertRaises(effects_mod.EffectsError) as caught:
            self.lay()
        self.assertIn("no subject with that id", str(caught.exception))

    def test_effects_only_at_lower_depths_refuse_with_the_reason(self):
        self.set_effects([{"panel": "bins", "key": "backglow",
                           "kind": "glow", "source": "procedural",
                           "depth": "over-subjects"}])
        self.approve_picture("bins")
        with self.assertRaises(effects_mod.EffectsError) as caught:
            self.lay()
        self.assertIn("no effect this leg lays over the frame",
                      str(caught.exception))


class TheRenderHand(unittest.TestCase):
    """The rendering hand's tables and blends, read directly."""

    def test_the_anchor_reading(self):
        self.assertEqual(effects_render.anchor("top-left"),
                         ("top", "left", False))
        self.assertEqual(effects_render.anchor("low in the frame"),
                         ("low", "centre", False))
        self.assertEqual(effects_render.anchor(""),
                         ("centre", "centre", False))

    def test_the_glow_colour_reading(self):
        self.assertEqual(effects_render.glow_colour("a blue glow"),
                         (120, 170, 255))
        self.assertEqual(effects_render.glow_colour("a warm glow"),
                         effects_render.GLOW_DEFAULT)

    def test_the_procedural_kinds_the_hand_performs(self):
        for kind in ("flash", "whiteout", "static", "glow",
                     "lightning", "rain"):
            layer = effects_render.procedural_layer(
                {"key": "k", "kind": kind}, (64, 36), "p1")
            self.assertIsNotNone(layer, kind)
            self.assertEqual(layer.size, (64, 36))
        for kind in ("snow", "fog"):
            self.assertIsNone(effects_render.procedural_layer(
                {"key": "k", "kind": kind}, (64, 36), "p1"), kind)

    def test_static_is_seeded_from_the_declaration(self):
        one = effects_render.procedural_layer(
            {"key": "k", "kind": "static"}, (64, 36), "p1")
        two = effects_render.procedural_layer(
            {"key": "k", "kind": "static"}, (64, 36), "p1")
        other = effects_render.procedural_layer(
            {"key": "k", "kind": "static"}, (64, 36), "p2")
        self.assertEqual(one.tobytes(), two.tobytes())
        self.assertNotEqual(one.tobytes(), other.tobytes())

    def test_the_named_custom_forms_the_tools_perform(self):
        base = Image.new("RGB", (64, 36), (90, 80, 70))
        for x in range(0, 64, 8):
            for y in range(0, 36, 6):
                if (x // 8 + y // 6) % 2:
                    base.paste((200, 160, 60), (x, y, x + 8, y + 6))
        for key in ("scratches", "light-block", "wipe-blocks",
                    "face-overlay", "end-fade"):
            layer = effects_render.procedural_layer(
                {"key": key, "kind": "custom"}, (64, 36), "p1")
            self.assertIsNotNone(layer, key)
            self.assertEqual(layer.size, (64, 36))
        for key in ("datamosh", "thermal", "posterise-cycle",
                    "smear", "slice-glitch", "warp"):
            self.assertIsNone(effects_render.procedural_layer(
                {"key": key, "kind": "custom"}, (64, 36), "p1"), key)
            layer = effects_render.procedural_layer(
                {"key": key, "kind": "custom"}, (64, 36), "p1", base)
            self.assertIsNotNone(layer, key)
            self.assertNotEqual(layer.convert("RGB").tobytes(),
                                base.tobytes(), key)
        self.assertIsNone(effects_render.procedural_layer(
            {"key": "no-such-form", "kind": "custom"}, (64, 36),
            "p1", base))

    def test_the_per_kind_renders_are_deterministic(self):
        base = Image.new("RGB", (64, 36), (90, 80, 70))
        base.paste((200, 160, 60), (8, 6, 40, 24))
        for effect in ({"key": "bolt", "kind": "lightning"},
                       {"key": "rain", "kind": "rain"},
                       {"key": "warp", "kind": "custom"},
                       {"key": "slice-glitch", "kind": "custom"}):
            one = effects_render.procedural_layer(
                effect, (64, 36), "p1", base)
            two = effects_render.procedural_layer(
                effect, (64, 36), "p1", base)
            self.assertEqual(one.tobytes(), two.tobytes(), effect)

    def test_a_blend_stands_at_its_strength(self):
        base = Image.new("RGB", (8, 8), (100, 100, 100))
        white = Image.new("RGBA", (8, 8), (255, 255, 255, 255))
        full = effects_render.lay(base, white, "normal", 1.0)
        half = effects_render.lay(base, white, "normal", 0.5)
        self.assertEqual(full.getpixel((0, 0)), (255, 255, 255))
        self.assertEqual(half.getpixel((0, 0)), (177, 177, 177))
        dark = effects_render.lay(base, white, "multiply", 1.0)
        self.assertEqual(dark.getpixel((0, 0)), (100, 100, 100))


if __name__ == "__main__":
    unittest.main()
