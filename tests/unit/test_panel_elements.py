"""Declared elements (issue #3214): content bound to a placed
figure — a rope at its waist, a blindfold at its eyes, a strap
across its torso — declared as rows of a scene's elements table,
performed by the composite at the figure's lay and accounted in
its record.

These tests pin the resolution (the vocabulary read in
style/panels.py: the kinds, each kind's landmarks, the extent and
words carried), the scene check's judgements (data/__init__.py),
and the performance: the bands stand on the figure where the
landmarks read, clipped to the figure (the ground beside the
figure untouched), a landmark the figure's geometry cannot
locate stands named unperformed in the account while the
composite still stands, and a row the resolution cannot read —
or one binding a subject the panel places no figure of — is a
named gap the run refuses on, in issue #3204's form. The render
is deterministic: the same declarations over the same figure
render byte for byte.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store
from depthdriver.data import _scene_element_problems
from depthdriver.drivers import composite as composite_flow
from depthdriver.style import panels as panel_comp
from depthdriver.style.panels import PanelError
from tests.helpers import RootCase, template_game

MAGENTA = (255, 0, 255)
RED = (200, 40, 40)
GREEN = (90, 120, 60)


def _figure_plate(path: Path) -> Path:
    """A plate: a standing figure drawn on a flat magenta ground —
    a head, a torso, two arms standing apart from it, two legs —
    in a 60x120 plate, so the figure's content box reads head at
    the top, waist and wrists over the torso and arms, thighs over
    the legs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (60, 120), MAGENTA)
    draw = ImageDraw.Draw(im)
    draw.ellipse([21, 3, 39, 21], fill=RED)          # the head
    draw.rectangle([20, 22, 40, 78], fill=RED)       # the torso
    draw.rectangle([13, 26, 18, 76], fill=RED)       # the left arm
    draw.rectangle([42, 26, 47, 76], fill=RED)       # the right arm
    draw.rectangle([21, 78, 28, 117], fill=RED)      # the left leg
    draw.rectangle([32, 78, 39, 117], fill=RED)      # the right leg
    im.save(path)
    return path


class ElementsCase(RootCase):
    """A template game: one scene in one environment, one placed
    subject whose plate is the drawn figure."""

    def setUp(self):
        self.root = template_game("Panel elements")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.content = self.game.content
        for name, sid in (("Guild Receptionist", "guild-receptionist"),
                          ("Village Green", "village-green")):
            self.store.create("npc", name, sid)
        green = self.store.load("village-green")
        rel = "subjects/npc/village-green/plate.png"
        path = self.content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (200, 100), GREEN).save(path)
        picreg.add_picture(green, {"file": self._root_rel(rel),
                                   "state": "approved", "step": "portrait"})
        self.store.save(green)
        rel = "subjects/npc/guild-receptionist/pool/plate.png"
        _figure_plate(self.content / rel)
        doc = self.store.load("guild-receptionist")
        doc["refs"]["pool"] = [{"path": rel, "tags": ["standing"]}]
        self.store.save(doc)
        self.fields = {
            "panels": [{"id": "caught",
                        "description": "The receptionist, bound.",
                        "cast": ["guild-receptionist"],
                        "environment": "village-green",
                        "player": "absent", "framing": "wide"}],
            "environments": [{"id": "village-green", "art": "village-green",
                              "depth_scale": 0.5, "horizon": 0.4}],
            "placements": [
                {"panel": "caught", "subject": "guild-receptionist",
                 "x": 0.5, "depth": "midground", "height": 0.9}],
            "forms": [{"panel": "caught", "subject": "guild-receptionist",
                       "form": "standing"}],
        }
        self.store.create("story-scene", "Caught Bound", "caught-bound")
        doc = self.store.load("caught-bound")
        doc["sections"]["panels"]["data"] = self.fields
        self.store.save(doc)
        self.dest = self.root / "wip" / "composite.png"

    def _root_rel(self, content_rel: str) -> str:
        return (self.content / content_rel).relative_to(self.root).as_posix()

    def composite(self, fields=None, dest=None):
        return composite_flow.composite_panel(
            self.store, self.root,
            self.fields if fields is None else fields,
            "caught", self.dest if dest is None else dest)

    def with_elements(self, rows):
        fields = dict(self.fields)
        fields["elements"] = rows
        return fields


class TheResolution(ElementsCase):
    def test_the_rows_resolve_in_the_declared_shape(self):
        fields = self.with_elements([
            {"panel": "caught", "key": "waist-rope",
             "subject": "guild-receptionist", "kind": "rope",
             "anchor": "waist", "extent": 0.05,
             "words": "a hemp rope"}])
        rows = panel_comp.panel_elements(fields, "caught")
        self.assertEqual(rows, [{"key": "waist-rope",
                                 "subject": "guild-receptionist",
                                 "kind": "rope", "anchor": "waist",
                                 "extent": 0.05, "words": "a hemp rope"}])

    def test_unread_rows_are_named_with_their_causes(self):
        fields = self.with_elements([
            {"panel": "caught", "key": "a", "subject": "guild-receptionist",
             "kind": "chain", "anchor": "waist"},
            {"panel": "caught", "key": "b", "subject": "guild-receptionist",
             "kind": "blindfold", "anchor": "waist"},
            {"panel": "caught", "key": "c", "kind": "rope",
             "anchor": "waist"},
            {"panel": "caught", "key": "d", "subject": "guild-receptionist",
             "kind": "rope", "anchor": "waist", "extent": "thick"}])
        unread = panel_comp.unread_elements(fields, "caught")
        self.assertEqual([u["key"] for u in unread], ["a", "b", "c", "d"])
        self.assertIn("chain", unread[0]["problem"])
        self.assertIn("blindfold", unread[1]["problem"])
        self.assertIn("no subject", unread[2]["problem"])
        self.assertIn("extent", unread[3]["problem"])
        self.assertEqual(panel_comp.panel_elements(fields, "caught"), [])


class TheSceneCheck(ElementsCase):
    def problems(self, rows):
        doc = {"sections": {"panels": {"data": {
            "panels": [{"id": "caught"}], "elements": rows}}}}
        return [text for _sec, text in _scene_element_problems(
            doc, {"caught"})]

    def test_the_fixture_rows_stand_clean(self):
        self.assertEqual(self.problems([
            {"panel": "caught", "key": "waist-rope",
             "subject": "guild-receptionist", "kind": "rope",
             "anchor": "waist"}]), [])

    def test_the_judgements_are_named(self):
        problems = self.problems([
            {"panel": "elsewhere", "key": "a", "subject": "x",
             "kind": "rope", "anchor": "waist"},
            {"panel": "caught", "key": "b", "subject": "x",
             "kind": "rope", "anchor": "waist"},
            {"panel": "caught", "key": "b", "subject": "x",
             "kind": "rope", "anchor": "waist"},
            {"panel": "caught", "key": "c", "subject": "x",
             "kind": "strap", "anchor": "waist"},
            {"panel": "caught", "key": "d", "subject": "x",
             "kind": "rope", "anchor": "waist", "extent": -1}])
        joined = "\n".join(problems)
        self.assertIn("does not declare", joined)
        self.assertIn("stands twice", joined)
        self.assertIn("no landmark of its kind", joined)
        self.assertIn("extent", joined)


class ThePerformance(ElementsCase):
    ROWS = [
        {"panel": "caught", "key": "blindfold",
         "subject": "guild-receptionist", "kind": "blindfold",
         "anchor": "eyes"},
        {"panel": "caught", "key": "waist-rope",
         "subject": "guild-receptionist", "kind": "rope",
         "anchor": "waist"},
        {"panel": "caught", "key": "thigh-ropes",
         "subject": "guild-receptionist", "kind": "rope",
         "anchor": "thighs"},
        {"panel": "caught", "key": "wrist-ropes",
         "subject": "guild-receptionist", "kind": "rope",
         "anchor": "wrists"},
        {"panel": "caught", "key": "strap",
         "subject": "guild-receptionist", "kind": "strap",
         "anchor": "torso-diagonal", "words": "a plain brown strap"},
    ]

    def test_every_element_is_performed_and_accounted(self):
        made = self.composite(self.with_elements(self.ROWS))
        account = {e["key"]: e for e in made["elements"]}
        self.assertEqual(set(account), {"blindfold", "waist-rope",
                                        "thigh-ropes", "wrist-ropes",
                                        "strap"})
        for entry in account.values():
            self.assertEqual(entry["performed"], "laid")
            self.assertEqual(entry["subject"], "guild-receptionist")

    def test_the_bands_stand_on_the_figure_and_nowhere_else(self):
        plain_dest = self.root / "wip" / "plain.png"
        self.composite(dest=plain_dest)
        made = self.composite(self.with_elements(self.ROWS))
        plain = Image.open(plain_dest).convert("RGB")
        bound = Image.open(self.dest).convert("RGB")
        laid = made["laid"][0]
        cx = laid["left"] + laid["size"][0] // 2
        # The waist band: the figure's centre at the waist's
        # height (0.43 of the laid figure, from its top) carries
        # the rope, not the figure's red.
        waist = (cx, laid["top"] + int(0.43 * laid["size"][1]))
        self.assertNotEqual(bound.getpixel(waist), plain.getpixel(waist))
        # The blindfold: at the eyes' height, the figure's centre
        # is dark cloth, not the figure's red.
        eyes = (cx, laid["top"] + int(0.155 * laid["size"][1]))
        r, g, b = bound.getpixel(eyes)
        self.assertLess(r + g + b, 200)
        # The ground beside the figure stands untouched: the
        # elements are clipped to the figure.
        self.assertEqual(bound.getpixel((10, 10)), plain.getpixel((10, 10)))
        self.assertEqual(bound.getpixel((190, 50)),
                         plain.getpixel((190, 50)))

    def test_the_render_is_deterministic(self):
        fields = self.with_elements(self.ROWS)
        first = self.root / "wip" / "first.png"
        second = self.root / "wip" / "second.png"
        self.composite(fields, first)
        self.composite(fields, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_a_landmark_the_figure_cannot_locate_is_named(self):
        # The drawn figure's arms hang at its sides: the
        # wrists-out landmark does not stand on it.
        made = self.composite(self.with_elements([
            {"panel": "caught", "key": "out-ropes",
             "subject": "guild-receptionist", "kind": "rope",
             "anchor": "wrists-out"}]))
        (entry,) = made["elements"]
        self.assertIsNone(entry["performed"])
        self.assertIn("wrists-out", entry["note"])
        self.assertTrue(self.dest.is_file())

    def test_an_element_binding_no_placed_figure_refuses(self):
        fields = self.with_elements([
            {"panel": "caught", "key": "ghost-rope",
             "subject": "token-bearer", "kind": "rope",
             "anchor": "waist"}])
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        self.assertIn("ghost-rope", str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_an_unread_row_refuses_naming_it(self):
        fields = self.with_elements([
            {"panel": "caught", "key": "chain",
             "subject": "guild-receptionist", "kind": "chain",
             "anchor": "waist"}])
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        self.assertIn("chain", str(caught.exception))
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
