"""The composite step (issue #2894): a panel's picture built from its
declared layers and the art that already stands.

The flow (drivers/composite.py) is the layer declarations' second
reader: where the composition speaks them as a generation packet,
the flow performs them — the environment's approved picture as the
base plate, each placement's art keyed, scaled by the landed
perspective derivation and laid at its anchor. These tests pin the
arithmetic (the derived factor applied exactly, the authored scale
standing as its override, the anchor in pixels), the art selections
(the form's pool entry; the general plate a formless placement is
laid from, issue #3079; the approved picture), the account (the
lays, and the treatments performed at their layers, issue #3082),
and the refusals: a declaration whose art does not stand is a
named gap, never an invented picture, and nothing partial is
written. A lay no keying cut — the key found no plate on the
art's border — is named in the account with the ground it
stands on (issue #3076). An effect whose performance is a
full-field terminal state separates from the still (issue
#3191): the still stands as the panel's picture, the
performance as its own artefact beside it.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.jobs import Job
from depthdriver.core.store import Layout, Store
from depthdriver.drivers import composite as composite_flow
from depthdriver.studio.backend import Backend
from depthdriver.style.panels import PanelError
from tests.helpers import RootCase, template_game

MAGENTA = (255, 0, 255)
RED = (200, 40, 40)
BLUE = (40, 60, 200)
GREEN = (90, 120, 60)
YELLOW = (240, 200, 40)


def _plate(path: Path, size: tuple[int, int], ground, figure,
           box: tuple[int, int, int, int]) -> Path:
    """A plate: a flat ground with one solid figure standing on it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", size, ground)
    im.paste(figure, box)
    im.save(path)
    return path


def _picture(path: Path, size: tuple[int, int], colour) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


class CompositeCase(RootCase):
    """A template game: one scene standing in one environment, its
    cast of two — one placed by a named form, one by no form."""

    def setUp(self):
        self.root = template_game("Panel composite")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        # Subject files live under the content root (the pool's own
        # base); registry files are named from the game root, the
        # base the lends resolve against.
        self.content = self.game.content
        for type_id, name, sid in (("npc", "Guild Receptionist", "guild-receptionist"),
                                   ("npc", "Token Bearer", "token-bearer"),
                                   ("npc", "Village Green", "village-green")):
            self.store.create(type_id, name, sid)
        # The environment's art: the place's approved picture, a
        # 200x100 plate that becomes the composite's frame.
        green = self.store.load("village-green")
        rel = "subjects/npc/village-green/plate.png"
        _picture(self.content / rel, (200, 100), GREEN)
        picreg.add_picture(green, {"file": self._root_rel(rel),
                                   "state": "approved", "step": "portrait"})
        self.store.save(green)
        # The receptionist's plate, in her pool under the form tag:
        # a 20x60 red figure on magenta, in a 40x80 plate.
        rel = "subjects/npc/guild-receptionist/pool/plate.png"
        _plate(self.content / rel, (40, 80), MAGENTA, RED, (10, 10, 30, 70))
        doc = self.store.load("guild-receptionist")
        doc["refs"]["pool"] = [{"path": rel, "tags": ["standing"]}]
        self.store.save(doc)
        # The bearer's art stands as an approved picture instead: a
        # 10x20 blue figure on magenta, in a 30x30 plate.
        rel = "subjects/npc/token-bearer/still.png"
        _plate(self.content / rel, (30, 30), MAGENTA, BLUE, (10, 5, 20, 25))
        doc = self.store.load("token-bearer")
        picreg.add_picture(doc, {"file": self._root_rel(rel),
                                 "state": "approved", "step": "portrait"})
        self.store.save(doc)
        self.fields = {
            "panels": [{"id": "caught", "description": "The receptionist, arms folded.",
                        "cast": ["guild-receptionist", "token-bearer"],
                        "environment": "village-green",
                        "player": "over-shoulder", "framing": "wide"}],
            "environments": [{"id": "village-green", "art": "village-green",
                              "depth_scale": 0.5, "horizon": 0.4}],
            "placements": [
                {"panel": "caught", "subject": "guild-receptionist",
                 "x": 0.5, "depth": "midground", "height": 0.5},
                {"panel": "caught", "subject": "token-bearer",
                 "x": 0.25, "y": 0.9, "height": 0.3, "scale": 2},
            ],
            "forms": [{"panel": "caught", "subject": "guild-receptionist",
                       "form": "standing"}],
        }
        self.store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = self.fields
        self.store.save(doc)
        self.dest = self.root / "wip" / "composite.png"

    def _root_rel(self, content_rel: str) -> str:
        """A content-relative subject path named from the game root,
        the form a registry file carries."""
        return (self.content / content_rel).relative_to(self.root).as_posix()

    def composite(self, fields=None):
        return composite_flow.composite_panel(
            self.store, self.root, self.fields if fields is None else fields,
            "caught", self.dest)


class TheComposite(CompositeCase):
    def test_the_frame_is_the_environment_plate(self):
        made = self.composite()
        self.assertEqual(made["size"], [200, 100])
        self.assertTrue(self.dest.is_file())

    def test_the_derived_factor_scales_the_form_placement(self):
        # Midground under depth_scale 0.5: the factor is sqrt(0.5),
        # so a height of half the frame renders at 0.5 * 100 * 0.7071.
        made = self.composite()
        laid = made["laid"][0]
        self.assertEqual(laid["subject"], "guild-receptionist")
        self.assertEqual(laid["via"], "form")
        self.assertEqual(laid["form"], "standing")
        self.assertAlmostEqual(laid["size"][1], 35.36, delta=1.5)
        # The figure's feet stand on the anchor: x centred on the
        # frame's middle, y on the frame's bottom edge (unstated).
        self.assertAlmostEqual(laid["left"] + laid["size"][0] / 2, 100, delta=3)
        self.assertAlmostEqual(laid["top"] + laid["size"][1], 100, delta=2)
        with Image.open(self.dest) as im:
            px = im.convert("RGB").getpixel(
                (laid["left"] + laid["size"][0] // 2,
                 laid["top"] + laid["size"][1] // 2))
        self.assertGreater(px[0], 150)
        self.assertLess(px[1], 100)

    def test_the_authored_scale_overrides_the_derivation(self):
        # The bearer's placement states scale 2 over a height of 0.3:
        # the rendered height is 0.3 * 100 * 2 = 60, not the derived
        # ground-plane reading of its y.
        made = self.composite()
        laid = made["laid"][1]
        self.assertEqual(laid["subject"], "token-bearer")
        self.assertEqual(laid["via"], "approved picture")
        self.assertAlmostEqual(laid["size"][1], 60, delta=1.5)
        self.assertAlmostEqual(laid["top"] + laid["size"][1], 90, delta=2)
        with Image.open(self.dest) as im:
            px = im.convert("RGB").getpixel(
                (laid["left"] + laid["size"][0] // 2,
                 laid["top"] + laid["size"][1] // 2))
        self.assertGreater(px[2], 150)
        self.assertLess(px[0], 100)

    def test_a_vacated_placement_lays_nothing(self):
        fields = {**self.fields,
                  "placements": [dict(p, vacated=True)
                                 if p["subject"] == "token-bearer" else p
                                 for p in self.fields["placements"]]}
        made = self.composite(fields)
        self.assertEqual([row["subject"] for row in made["laid"]],
                         ["guild-receptionist"])


class TheGeneralPlate(CompositeCase):
    """The formless placement's plate channel (issue #3079): the
    bearer's placement names no form, so his art is read through
    the plate channel the plate design names for that case."""

    def _bearer_plate(self):
        # The bearer's general plate: a yellow figure on magenta,
        # filed in his pool as a plate carrying no form tag.
        rel = "subjects/npc/token-bearer/pool/general.png"
        _plate(self.content / rel, (30, 30), MAGENTA, YELLOW,
               (10, 5, 20, 25))
        doc = self.store.load("token-bearer")
        doc["refs"]["pool"] = [{"path": rel, "kind": "plate"}]
        self.store.save(doc)

    def test_a_formless_placement_lays_the_general_plate(self):
        # The specimen's shape: no approved picture stands, the
        # general plate stands in the pool — the placement is laid
        # from the plate, not refused on the missing picture.
        self._bearer_plate()
        doc = self.store.load("token-bearer")
        doc["pictures"] = {}
        self.store.save(doc)
        made = self.composite()
        laid = made["laid"][1]
        self.assertEqual(laid["subject"], "token-bearer")
        self.assertEqual(laid["via"], "general plate")
        self.assertAlmostEqual(laid["size"][1], 60, delta=1.5)
        with Image.open(self.dest) as im:
            px = im.convert("RGB").getpixel(
                (laid["left"] + laid["size"][0] // 2,
                 laid["top"] + laid["size"][1] // 2))
        self.assertGreater(px[0], 150)
        self.assertGreater(px[1], 120)
        self.assertLess(px[2], 100)

    def test_the_general_plate_stands_before_the_approved_picture(self):
        # Both channels stand: the plate — the material the design
        # names for compositing — is laid, not the picture.
        self._bearer_plate()
        made = self.composite()
        laid = made["laid"][1]
        self.assertEqual(laid["via"], "general plate")
        with Image.open(self.dest) as im:
            px = im.convert("RGB").getpixel(
                (laid["left"] + laid["size"][0] // 2,
                 laid["top"] + laid["size"][1] // 2))
        self.assertGreater(px[0], 150)
        self.assertGreater(px[1], 120)
        self.assertLess(px[2], 100)

    def test_a_general_plate_answers_no_named_form(self):
        # The receptionist gains a general plate beside her tagged
        # one; a panel naming a form no entry carries still refuses
        # — the general plate answers no form by name.
        rel = "subjects/npc/guild-receptionist/pool/general.png"
        _plate(self.content / rel, (40, 80), MAGENTA, YELLOW,
               (10, 10, 30, 70))
        doc = self.store.load("guild-receptionist")
        doc["refs"]["pool"].append({"path": rel, "kind": "plate"})
        self.store.save(doc)
        fields = {**self.fields,
                  "forms": [{"panel": "caught",
                             "subject": "guild-receptionist",
                             "form": "seated"}]}
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        self.assertIn("'seated'", str(caught.exception))
        self.assertIn("reference pool carries that name",
                      str(caught.exception))
        self.assertFalse(self.dest.exists())


class TheRefusals(CompositeCase):
    def test_a_panel_with_no_environment_is_a_named_gap(self):
        fields = {**self.fields,
                  "panels": [dict(self.fields["panels"][0], environment="")]}
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        self.assertIn("names no environment", str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_an_environment_whose_art_holds_no_picture_is_a_named_gap(self):
        green = self.store.load("village-green")
        green["pictures"] = {}
        self.store.save(green)
        with self.assertRaises(PanelError) as caught:
            self.composite()
        self.assertIn("holds no approved picture yet", str(caught.exception))
        self.assertIn("no base plate", str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_a_form_no_pool_entry_carries_is_a_named_gap(self):
        fields = {**self.fields,
                  "forms": [{"panel": "caught",
                             "subject": "guild-receptionist",
                             "form": "seated"}]}
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        self.assertIn("'seated'", str(caught.exception))
        self.assertIn("reference pool carries that name",
                      str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_a_subject_with_no_art_at_all_is_a_named_gap(self):
        doc = self.store.load("token-bearer")
        doc["pictures"] = {}
        self.store.save(doc)
        with self.assertRaises(PanelError) as caught:
            self.composite()
        self.assertIn("holds no approved picture yet", str(caught.exception))
        self.assertIn("no general plate stands", str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_a_placement_naming_no_subject_is_refused(self):
        fields = {**self.fields,
                  "placements": [{"panel": "caught", "subject": "ghost",
                                  "x": 0.5, "height": 0.5}]}
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        self.assertIn("places ghost", str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_an_unknown_panel_is_refused(self):
        with self.assertRaises(PanelError) as caught:
            composite_flow.composite_panel(self.store, self.root,
                                           self.fields, "missing", self.dest)
        self.assertIn("no panel called missing", str(caught.exception))


class TheEffects(CompositeCase):
    """The declared effects (issue #2897) performed inside the
    stack at their declared depths (issue #3073): laid over the
    plate before the placements, over the subjects before the
    treatments, over the finished frame after them — in the
    still-side leg's performance terms, with the account naming
    each effect laid or unperformed."""

    def with_effects(self, rows, **extra):
        return {**self.fields,
                "effects": [dict(r, panel="caught") for r in rows],
                **extra}

    def pixel(self, x, y):
        with Image.open(self.dest) as im:
            return im.convert("RGB").getpixel((x, y))

    def figure_centre(self, made, index=0):
        laid = made["laid"][index]
        return (laid["left"] + laid["size"][0] // 2,
                laid["top"] + laid["size"][1] // 2)

    def test_an_over_plate_effect_is_laid_under_the_subjects(self):
        fields = self.with_effects([
            {"key": "flash-a", "kind": "flash", "source": "procedural",
             "depth": "over-plate", "strength": 1.0}])
        made = self.composite(fields)
        entry = made["effects"][0]
        self.assertEqual(entry["performed"], "laid")
        self.assertEqual(entry["depth"], "over-plate")
        # The plate stands flashed white; the subject stands over it.
        self.assertEqual(self.pixel(2, 2), (255, 255, 255))
        px = self.pixel(*self.figure_centre(made))
        self.assertGreater(px[0], 150)
        self.assertLess(px[1], 100)

    def test_an_over_subjects_effect_is_laid_over_the_subjects(self):
        fields = self.with_effects([
            {"key": "flash-b", "kind": "flash", "source": "procedural",
             "depth": "over-subjects", "strength": 1.0}])
        made = self.composite(fields)
        self.assertEqual(made["effects"][0]["performed"], "laid")
        # The flash's performance is a full-field terminal state,
        # so it separates (issue #3191): the white field stands in
        # the performance's own artefact, and the picture at dest
        # is the panel's still — the figure reads there.
        self.assertTrue(made["effects"][0]["terminal"])
        px = self.pixel(*self.figure_centre(made))
        self.assertGreater(px[0], 150)
        self.assertLess(px[1], 100)
        with Image.open(made["effects_output"]) as im:
            px = im.convert("RGB").getpixel(self.figure_centre(made))
        self.assertGreater(min(px), 240)

    def test_an_over_frame_effect_stands_over_the_treatments(self):
        vig = [{"id": "vig", "kind": "vignette", "layer": "frame",
                "strength": 1.0, "panels": "caught"}]
        under = self.with_effects(
            [{"key": "flash-c", "kind": "flash", "source": "procedural",
              "depth": "over-subjects", "strength": 1.0}],
            treatments=vig)
        made = self.composite(under)
        # The vignette is applied after the over-subjects stage,
        # so in the performance the flashed corner stands darkened
        # by it; the still at dest is the panel's picture finished
        # with the same vignette — its corner the plate's green
        # darkened, never the white field (issue #3191).
        with Image.open(made["effects_output"]) as im:
            corner = im.convert("RGB").getpixel((0, 0))
        self.assertLess(max(corner), 200)
        self.assertLess(max(self.pixel(0, 0)), 200)
        self.assertNotEqual(self.pixel(0, 0), (255, 255, 255))
        over = self.with_effects(
            [{"key": "flash-c", "kind": "flash", "source": "procedural",
              "depth": "over-frame", "strength": 1.0}],
            treatments=vig)
        made = self.composite(over)
        # Over the frame, the flash stands after the treatments in
        # the performance — its corner white whole — while the
        # still at dest keeps the treated picture.
        with Image.open(made["effects_output"]) as im:
            self.assertEqual(im.convert("RGB").getpixel((0, 0)),
                             (255, 255, 255))
        self.assertNotEqual(self.pixel(0, 0), (255, 255, 255))

    def test_an_art_sourced_effect_is_laid_at_its_depth(self):
        fields = self.with_effects([
            {"key": "bearer-ghost", "kind": "custom", "source": "art",
             "art": "token-bearer", "depth": "over-subjects",
             "placement": "top-left"}])
        made = self.composite(fields)
        entry = made["effects"][0]
        self.assertEqual(entry["performed"], "laid")
        self.assertEqual(entry["via"], "art")
        # The bearer's picture stands centred on the top-left anchor
        # (40, 20): its blue figure reads there, where the plain
        # composite reads the plate's green.
        px = self.pixel(40, 20)
        self.assertGreater(px[2], 150)
        self.assertLess(px[0], 100)

    def test_a_plate_sourced_effect_is_laid_at_its_depth(self):
        fields = self.with_effects([
            {"key": "receptionist-plate", "kind": "custom",
             "source": "plate", "art": "guild-receptionist",
             "form": "standing", "depth": "over-plate"}])
        made = self.composite(fields)
        entry = made["effects"][0]
        self.assertEqual(entry["performed"], "laid")
        self.assertEqual(entry["via"], "plate")
        self.assertEqual(entry["form"], "standing")
        # The keyed figure stands at the frame's centre over the
        # plate, above where the placement's figure lands.
        px = self.pixel(100, 50)
        self.assertGreater(px[0], 150)
        self.assertLess(px[1], 100)

    def test_a_kind_the_hand_does_not_perform_is_named_not_laid(self):
        fields = self.with_effects([
            {"key": "bolt", "kind": "lightning", "source": "procedural",
             "depth": "over-subjects"}])
        made = self.composite(fields)
        entry = made["effects"][0]
        self.assertIsNone(entry["performed"])
        self.assertIn("no procedural render", entry["note"])
        # Nothing was laid: the picture is the plain composite's.
        plain = self.root / "wip" / "plain.png"
        composite_flow.composite_panel(self.store, self.root,
                                       self.fields, "caught", plain)
        self.assertEqual(self.dest.read_bytes(), plain.read_bytes())

    def test_an_effects_missing_material_joins_the_refusal(self):
        fields = self.with_effects([
            {"key": "ghost", "kind": "custom", "source": "art",
             "art": "token-bearer", "depth": "over-frame"},
            {"key": "seated-glow", "kind": "glow", "source": "plate",
             "art": "guild-receptionist", "form": "seated",
             "depth": "over-plate"}])
        doc = self.store.load("token-bearer")
        doc["pictures"] = {}
        self.store.save(doc)
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        text = str(caught.exception)
        self.assertIn("effect 'ghost'", text)
        self.assertIn("holds no approved picture yet", text)
        self.assertIn("effect 'seated-glow'", text)
        self.assertIn("'seated'", text)
        self.assertFalse(self.dest.exists())

    def test_the_account_stands_in_row_order(self):
        fields = self.with_effects([
            {"key": "late-static", "kind": "static",
             "source": "procedural", "depth": "over-frame"},
            {"key": "early-glow", "kind": "glow",
             "source": "procedural", "depth": "over-plate"}])
        made = self.composite(fields)
        self.assertEqual([e["key"] for e in made["effects"]],
                         ["late-static", "early-glow"])
        self.assertEqual([e["performed"] for e in made["effects"]],
                         ["laid", "laid"])

    def test_a_procedural_effect_renders_deterministically(self):
        fields = self.with_effects([
            {"key": "static-a", "kind": "static", "source": "procedural",
             "depth": "over-frame"}])
        self.composite(fields)
        again = self.root / "wip" / "again.png"
        composite_flow.composite_panel(self.store, self.root, fields,
                                       "caught", again)
        self.assertEqual(self.dest.read_bytes(), again.read_bytes())

    def test_an_effect_at_no_depth_in_the_stack_is_named(self):
        fields = self.with_effects([
            {"key": "lost", "kind": "glow", "source": "procedural",
             "depth": "behind-everything"}])
        made = self.composite(fields)
        entry = made["effects"][0]
        self.assertIsNone(entry["performed"])
        self.assertIn("no depth in the stack", entry["note"])
class TheTerminalSeparation(CompositeCase):
    """A declared effect whose performance is a full-field
    terminal state separates from the panel's still (issue
    #3191): the still stands at dest as the panel's picture and
    the performance beside it as its own artefact, in the
    still-side leg's naming. The two shapes are the ones
    Attempt 7's first leg met — a strobe-head flash (S22) and
    flash-frames into a whiteout-end (S29), each steps-shaped
    and declared over the finished frame at full strength: both
    wrote a pure white field as the composite's only output,
    and no still of either panel existed from the run."""

    def with_effects(self, rows, **extra):
        return {**self.fields,
                "effects": [dict(r, panel="caught") for r in rows],
                **extra}

    def pixel(self, path, x, y):
        with Image.open(path) as im:
            return im.convert("RGB").getpixel((x, y))

    def figure_centre(self, made, index=0):
        laid = made["laid"][index]
        return (laid["left"] + laid["size"][0] // 2,
                laid["top"] + laid["size"][1] // 2)

    def test_a_strobe_head_flash_preserves_the_still(self):
        fields = self.with_effects([
            {"key": "strobe-head", "kind": "flash",
             "source": "procedural", "depth": "over-frame",
             "shape": "steps", "strength": 1.0}])
        made = self.composite(fields)
        entry = made["effects"][0]
        self.assertEqual(entry["performed"], "laid")
        self.assertEqual(entry["shape"], "steps")
        self.assertTrue(entry["terminal"])
        # The still at dest is the panel's picture: the plate's
        # green at the corner, the figure standing at its centre.
        self.assertEqual(self.pixel(self.dest, 2, 2), GREEN)
        px = self.pixel(self.dest, *self.figure_centre(made))
        self.assertGreater(px[0], 150)
        self.assertLess(px[1], 100)
        # The performance stands beside it as its own artefact,
        # the white field whole.
        out = made["effects_output"]
        self.assertEqual(out.name, "composite.effects.png")
        self.assertEqual(self.pixel(out, 2, 2), (255, 255, 255))
        self.assertEqual(self.pixel(out, *self.figure_centre(made)),
                         (255, 255, 255))

    def test_flash_frames_into_a_whiteout_end_preserve_the_still(self):
        fields = self.with_effects([
            {"key": "flash-frames", "kind": "flash",
             "source": "procedural", "depth": "over-frame",
             "shape": "steps", "strength": 1.0},
            {"key": "whiteout-end", "kind": "whiteout",
             "source": "procedural", "depth": "over-frame",
             "shape": "steps", "strength": 1.0}])
        made = self.composite(fields)
        self.assertEqual([e["performed"] for e in made["effects"]],
                         ["laid", "laid"])
        self.assertTrue(all(e["terminal"] for e in made["effects"]))
        self.assertEqual(self.pixel(self.dest, 2, 2), GREEN)
        self.assertEqual(self.pixel(made["effects_output"], 2, 2),
                         (255, 255, 255))

    def test_a_part_strength_flash_lays_into_the_picture(self):
        # No terminal state: at part strength the base survives
        # in the performance, so nothing separates — one output,
        # the picture lightened toward the flash.
        fields = self.with_effects([
            {"key": "soft-flash", "kind": "flash",
             "source": "procedural", "depth": "over-frame",
             "strength": 0.5}])
        made = self.composite(fields)
        self.assertNotIn("effects_output", made)
        self.assertNotIn("terminal", made["effects"][0])
        px = self.pixel(self.dest, 2, 2)
        self.assertGreater(px[1], GREEN[1])
        self.assertLess(px[1], 255)

    def test_the_job_registers_the_still_and_carries_the_performance(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = self.with_effects([
            {"key": "strobe-head", "kind": "flash",
             "source": "procedural", "depth": "over-frame",
             "shape": "steps", "strength": 1.0}])
        self.store.save(doc)
        backend = Backend(self.game)
        body = backend.body_for("composite", "caught-at-the-bins",
                                {"panel": "caught"})
        job = Job("composite", "caught-at-the-bins", {"panel": "caught"},
                  gpu=False, simulated=False)
        job.step = "panels"
        result = body(job)
        self.assertTrue(result["ok"])
        self.assertIn("effects_output", result)
        self.assertEqual(len(result["outs"]), 2)
        # Exactly one picture stands registered for the panel —
        # the still; the performance is no panel picture.
        doc = self.store.load("caught-at-the-bins")
        entries = [e for e in picreg.registry(doc).values()
                   if e.get("panel") == "caught"]
        self.assertEqual(len(entries), 1)
        still = self.root / entries[0]["file"]
        self.assertEqual(self.pixel(still, 2, 2), GREEN)
        performed = self.root / result["effects_output"]
        self.assertEqual(self.pixel(performed, 2, 2), (255, 255, 255))


class TheTreatmentsAccount(CompositeCase):
    """The account names what the still contains beyond its lays
    (issue #3082): every post treatment the step performed, at the
    layer it stands at — a generative treatment is declared, not
    performed by this step, and stands in no account."""

    TREATMENTS = [
        {"id": "glitch-band", "kind": "block-glitch", "layer": "subject",
         "strength": 0.5, "span": "panel", "panels": ["caught"]},
        {"id": "night-grade", "kind": "color-grade", "layer": "frame",
         "strength": 0.8, "look": "warm", "span": "panel",
         "panels": ["caught"]},
        {"id": "house-style", "kind": "style-shift", "layer": "frame",
         "strength": 0.5, "span": "panel", "panels": ["caught"]},
    ]
    ACCOUNT = [
        {"id": "glitch-band", "kind": "block-glitch", "layer": "subject",
         "strength": 0.5},
        {"id": "night-grade", "kind": "color-grade", "layer": "frame",
         "strength": 0.8, "look": "warm"},
    ]

    def treated_fields(self):
        return {**self.fields, "treatments": self.TREATMENTS}

    def test_the_record_names_the_performed_treatments_at_their_layers(self):
        made = self.composite(self.treated_fields())
        self.assertEqual(made["treatments"], self.ACCOUNT)
        self.assertEqual(len(made["laid"]), 2)

    def test_a_panel_declaring_no_treatments_carries_an_empty_account(self):
        made = self.composite()
        self.assertEqual(made["treatments"], [])

    def test_the_job_result_carries_the_treatments_beside_the_lays(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = self.treated_fields()
        self.store.save(doc)
        backend = Backend(self.game)
        body = backend.body_for("composite", "caught-at-the-bins",
                                {"panel": "caught"})
        job = Job("composite", "caught-at-the-bins", {"panel": "caught"},
                  gpu=False, simulated=False)
        job.step = "panels"
        result = body(job)
        self.assertTrue(result["ok"])
        self.assertEqual(result["treatments"], self.ACCOUNT)
        self.assertEqual(len(result["laid"]), 2)


class TheElementsAccount(CompositeCase):
    """The account names the elements the step performed on a
    placed figure, and the ones it could not perform, with their
    causes (issue #3214) — and the job result carries it beside
    the lays, as it carries the treatments, so the account stands
    reachable by the job route's own read (issue #3223)."""

    ELEMENTS = [
        {"panel": "caught", "key": "waist-rope",
         "subject": "guild-receptionist", "kind": "rope",
         "anchor": "waist", "extent": 0.05, "words": "a hemp rope"},
    ]
    ACCOUNT = [
        {"key": "waist-rope", "subject": "guild-receptionist",
         "kind": "rope", "anchor": "waist", "performed": "laid",
         "extent": 0.05},
    ]

    def element_fields(self):
        return {**self.fields, "elements": self.ELEMENTS}

    def run_job(self, fields):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = fields
        self.store.save(doc)
        backend = Backend(self.game)
        body = backend.body_for("composite", "caught-at-the-bins",
                                {"panel": "caught"})
        job = Job("composite", "caught-at-the-bins", {"panel": "caught"},
                  gpu=False, simulated=False)
        job.step = "panels"
        return body(job)

    def test_the_record_names_the_performed_elements(self):
        made = self.composite(self.element_fields())
        self.assertEqual(made["elements"], self.ACCOUNT)

    def test_a_panel_declaring_no_elements_carries_an_empty_account(self):
        made = self.composite()
        self.assertEqual(made["elements"], [])

    def test_the_job_result_carries_the_elements_beside_the_lays(self):
        made = self.composite(self.element_fields())
        result = self.run_job(self.element_fields())
        self.assertTrue(result["ok"])
        self.assertEqual(result["elements"], made["elements"])
        self.assertEqual(result["elements"], self.ACCOUNT)
        self.assertEqual(len(result["laid"]), 2)

    def test_the_job_result_carries_an_empty_account_not_no_account(self):
        result = self.run_job(self.fields)
        self.assertTrue(result["ok"])
        self.assertEqual(result["elements"], [])


class TheRotateAccount(CompositeCase):
    """Issue #3194: a rotate treatment performed by the composite —
    the record names it by its degrees, in strength's place."""

    def test_the_record_names_a_rotate_by_its_degrees(self):
        fields = {**self.fields, "treatments": [
            {"id": "turn", "kind": "rotate", "layer": "frame",
             "degrees": -15, "span": "panel", "panels": ["caught"]}]}
        made = self.composite(fields)
        self.assertEqual(made["treatments"], [
            {"id": "turn", "kind": "rotate", "layer": "frame",
             "degrees": -15.0}])
        plain_dest = self.root / "wip" / "plain.png"
        composite_flow.composite_panel(self.store, self.root, self.fields,
                                       "caught", plain_dest)
        self.assertNotEqual(self.dest.read_bytes(), plain_dest.read_bytes())


class TheUnreadTreatments(CompositeCase):
    """Issue #3204: a treatment row the resolution cannot read is a
    named gap, never a silent omission from a done job's account —
    the run refuses once, naming the row and its cause, and writes
    nothing. (On stale serving code S24's rotate row was dropped
    exactly this way; the refusal is owed by any code, stale or
    current, that meets a kind it does not hold.)"""

    def test_a_kind_the_vocabulary_does_not_hold_refuses_by_name(self):
        fields = {**self.fields, "treatments": [
            {"id": "mono-known", "kind": "monochrome", "layer": "frame",
             "strength": 1.0, "span": "panel", "panels": ["caught"]},
            {"id": "mystery-row", "kind": "zanzibar-haze", "layer": "frame",
             "strength": 0.5, "span": "panel", "panels": ["caught"]}]}
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        message = str(caught.exception)
        self.assertIn("'mystery-row'", message)
        self.assertIn("'zanzibar-haze'", message)
        self.assertIn("the treatment vocabulary does not hold", message)
        self.assertFalse(self.dest.exists())

    def test_a_rotate_with_no_degrees_refuses_by_name(self):
        fields = {**self.fields, "treatments": [
            {"id": "turn", "kind": "rotate", "layer": "frame",
             "span": "panel", "panels": ["caught"]}]}
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        self.assertIn("name the turn in the row's degrees column",
                      str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_an_unnumbered_strength_refuses_by_name(self):
        fields = {**self.fields, "treatments": [
            {"id": "haze", "kind": "grain", "layer": "frame",
             "strength": "lots", "span": "panel", "panels": ["caught"]}]}
        with self.assertRaises(PanelError) as caught:
            self.composite(fields)
        self.assertIn("names strength 'lots', which is not a number",
                      str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_an_unread_row_covering_another_panel_refuses_nothing(self):
        fields = {**self.fields, "treatments": [
            {"id": "elsewhere", "kind": "zanzibar-haze", "layer": "frame",
             "strength": 0.5, "span": "panel", "panels": ["elsewhere"]}]}
        made = self.composite(fields)
        self.assertEqual(made["treatments"], [])

    def test_the_full_known_stack_names_every_declaration(self):
        # S24's stack in its landed forms (issues #3193, #3194):
        # monochrome, negative, rotate — each performed, each named
        # in the account, in the standing application order.
        fields = {**self.fields, "treatments": [
            {"id": "mono", "kind": "monochrome", "layer": "frame",
             "strength": 1.0, "look": "cool", "span": "panel",
             "panels": ["caught"]},
            {"id": "neg", "kind": "negative", "layer": "frame",
             "strength": 1.0, "span": "panel", "panels": ["caught"]},
            {"id": "turn", "kind": "rotate", "layer": "frame",
             "degrees": -15, "span": "panel", "panels": ["caught"]}]}
        made = self.composite(fields)
        self.assertEqual([t["id"] for t in made["treatments"]],
                         ["mono", "neg", "turn"])
        self.assertEqual(made["treatments"][2],
                         {"id": "turn", "kind": "rotate", "layer": "frame",
                          "degrees": -15.0})


class TheJob(CompositeCase):
    def test_the_job_registers_the_composite_as_the_panels_picture(self):
        backend = Backend(self.game)
        backend.precheck("composite", "caught-at-the-bins",
                         {"panel": "caught"})
        body = backend.body_for("composite", "caught-at-the-bins",
                                {"panel": "caught"})
        job = Job("composite", "caught-at-the-bins", {"panel": "caught"},
                  gpu=False, simulated=False)
        job.step = "panels"
        result = body(job)
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["laid"]), 2)
        doc = self.store.load("caught-at-the-bins")
        entries = [e for e in picreg.registry(doc).values()
                   if e.get("panel") == "caught"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["state"], "pending")
        self.assertTrue((self.root / entries[0]["file"]).is_file())

    def test_the_job_carries_the_effects_account(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            **self.fields,
            "effects": [{"key": "flash-d", "kind": "flash",
                         "source": "procedural", "depth": "over-plate",
                         "strength": 1.0, "panel": "caught"}]}
        self.store.save(doc)
        backend = Backend(self.game)
        body = backend.body_for("composite", "caught-at-the-bins",
                                {"panel": "caught"})
        job = Job("composite", "caught-at-the-bins", {"panel": "caught"},
                  gpu=False, simulated=False)
        job.step = "panels"
        result = body(job)
        self.assertTrue(result["ok"])
        self.assertEqual(result["effects"][0]["key"], "flash-d")
        self.assertEqual(result["effects"][0]["performed"], "laid")

    def test_the_job_refuses_a_panel_that_was_not_picked(self):
        from depthdriver.studio.backend import ApiError
        backend = Backend(self.game)
        body = backend.body_for("composite", "caught-at-the-bins", {})
        job = Job("composite", "caught-at-the-bins", {},
                  gpu=False, simulated=False)
        job.step = "panels"
        with self.assertRaises(ApiError) as caught:
            body(job)
        self.assertIn("Pick a panel first", str(caught.exception))


if __name__ == "__main__":
    unittest.main()


class TheFacePlate(CompositeCase):
    """A full-frame face plate (issue #3083): the plate's border is
    its own content — the subject's hair — and keying the lay finds
    the plate colour in the picture itself. A lay that covers the
    frame exactly lays as the frame, unkeyed; the same art below
    the frame's height keys as it always has."""

    HAIR = (183, 85, 97)   # the officer's dusty pink, #B75561
    SKIN = (232, 190, 160)

    def setUp(self):
        super().setUp()
        # The face plate, in the receptionist's pool under the
        # face-close-up form: a 200x100 full-frame face — hair at
        # every border, the face inside it — the frame's own size.
        rel = "subjects/npc/guild-receptionist/pool/face.png"
        path = self.content / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        im = Image.new("RGB", (200, 100), self.HAIR)
        im.paste(self.SKIN, (60, 20, 140, 90))
        im.save(path)
        doc = self.store.load("guild-receptionist")
        doc["refs"]["pool"].append({"path": rel, "tags": ["face-close-up"]})
        self.store.save(doc)
        self.face_fields = {
            "panels": [{"id": "caught", "description": "The receptionist, full frame.",
                        "cast": ["guild-receptionist"],
                        "environment": "village-green",
                        "player": "over-shoulder", "framing": "close"}],
            "environments": self.fields["environments"],
            "placements": [
                {"panel": "caught", "subject": "guild-receptionist",
                 "x": 0.5, "y": 1.0, "height": 1.0, "scale": 1.0},
            ],
            "forms": [{"panel": "caught", "subject": "guild-receptionist",
                       "form": "face-close-up"}],
        }

    def test_a_face_plate_lays_whole_unkeyed(self):
        made = self.composite(self.face_fields)
        (lay,) = made["laid"]
        self.assertEqual(lay["via"], "form")
        self.assertEqual(lay["form"], "face-close-up")
        self.assertTrue(lay["unkeyed"])
        self.assertEqual(lay["scale"], 1.0)
        self.assertEqual(lay["size"], [200, 100])
        self.assertEqual((lay["left"], lay["top"]), (0, 0))
        out = Image.open(self.dest).convert("RGB")
        self.assertEqual(out.getpixel((2, 2)), self.HAIR)
        self.assertEqual(out.getpixel((100, 50)), self.SKIN)

    def test_the_same_art_below_the_frames_height_keys_as_always(self):
        fields = dict(self.face_fields)
        fields["placements"] = [
            {"panel": "caught", "subject": "guild-receptionist",
             "x": 0.5, "y": 1.0, "height": 0.5, "scale": 1.0},
        ]
        made = self.composite(fields)
        (lay,) = made["laid"]
        self.assertNotIn("unkeyed", lay)
        # Keyed: the hair border went with the plate colour, and
        # what stands is the face's interior, at the stated height.
        self.assertEqual(lay["size"][1], 50)
        self.assertLess(lay["size"][0], 200)


class TheWhiteSlab(CompositeCase):
    """Art standing on an unsaturated ground (issue #3076): the
    keyer's plate detection accepts only a saturated plate colour
    and finds none on white, so the key returns the picture
    unchanged. The lay stands — the picture laid whole — but the
    account names it: the laid entry carries the unkeyed fact
    and the ground it stands on, never the slab in silence."""

    WHITE = (255, 255, 255)

    def setUp(self):
        super().setUp()
        # A third cast member whose art stands on a white ground:
        # a 10x20 blue figure on white, in a 30x30 sheet — the
        # provided reference sheet's standing shape.
        self.store.create("npc", "Sheet Bearer", "sheet-bearer")
        rel = "subjects/npc/sheet-bearer/still.png"
        _plate(self.content / rel, (30, 30), self.WHITE, BLUE, (10, 5, 20, 25))
        doc = self.store.load("sheet-bearer")
        picreg.add_picture(doc, {"file": self._root_rel(rel),
                                 "state": "approved", "step": "portrait"})
        self.store.save(doc)
        self.sheet_fields = {
            "panels": [{"id": "caught", "description": "The bearer, off the sheet.",
                        "cast": ["sheet-bearer"],
                        "environment": "village-green",
                        "player": "over-shoulder", "framing": "wide"}],
            "environments": self.fields["environments"],
            "placements": [
                {"panel": "caught", "subject": "sheet-bearer",
                 "x": 0.25, "y": 0.9, "height": 0.3, "scale": 2},
            ],
            "forms": [],
        }

    def test_a_white_ground_lay_is_named_unkeyed_with_its_ground(self):
        made = self.composite(self.sheet_fields)
        (lay,) = made["laid"]
        self.assertTrue(lay["unkeyed"])
        self.assertEqual(lay["ground"], "#FFFFFF")
        self.assertEqual(lay["size"], [60, 60])
        # The lay stands whole, as it always has — the white slab
        # is in the picture; what changed is that the account
        # names it. The slab's corner stands white over the green
        # environment; the figure stands inside it.
        out = Image.open(self.dest).convert("RGB")
        self.assertEqual(out.getpixel((25, 35)), self.WHITE)
        self.assertEqual(out.getpixel((50, 60)), BLUE)

    def test_a_saturated_ground_lay_carries_no_such_naming(self):
        made = self.composite()
        lays = {lay["subject"]: lay for lay in made["laid"]}
        self.assertNotIn("unkeyed", lays["token-bearer"])
        self.assertNotIn("ground", lays["token-bearer"])
