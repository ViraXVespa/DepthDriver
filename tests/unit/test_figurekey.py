"""Figure keying (issue #1110): the keyer proven on the failure
shapes it exists for, transcribed as drawn fixtures — a black coat
on a near-black plum ground whose pixels sit inside the ground's
keying distance (the production fragment: coat, trousers and boots
dropped, 46% of the figure, invisible to every numeric check that
ran), a held prop resting on the set dressing it shares a colour
with, and a deliberately fragmented extraction the completeness
read must fail. A check that has never been seen failing on the
defect it names is unproven, so every case here has its broken
twin beside it.
"""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import figurekey, key

PLUM = (24, 6, 22)          # the strike key's ground
COAT = (10, 8, 10)          # near-black, low saturation: within the ground's distance
SKIN = (210, 180, 150)
STEEL = (140, 145, 155)     # low saturation, mid value: the anvil class
GOLD = (212, 175, 55)
GROUND2 = (30, 30, 34)

# the coat's separating spec: low saturation AND low value — the plum
# ground is dark too, but saturated, so the two split on saturation
COAT_SPEC = {"sat": [0, 0.35], "val": [0, 0.12]}

# steel has no class of its own in the colour idiom; production's read
# of it was low saturation, mid value — the window says the same
STEEL_SPEC = {"sat": [0, 0.25], "val": [0.4, 0.8]}


def strike_figure(size=240):
    """A coated figure on the plum ground: skin head, black coat,
    black trousers and boots — the lower two thirds wear colours
    inside the ground's Manhattan distance (55)."""
    im = Image.new("RGB", (size, size), PLUM)
    d = ImageDraw.Draw(im)
    d.ellipse([100, 18, 140, 58], fill=SKIN)                 # head
    d.rectangle([88, 58, 152, 140], fill=COAT)               # coat
    d.rectangle([96, 140, 116, 210], fill=COAT)              # trousers
    d.rectangle([124, 140, 144, 210], fill=COAT)
    d.rectangle([92, 210, 120, 222], fill=COAT)              # boots
    d.rectangle([120, 210, 148, 222], fill=COAT)
    return im


class KeyFigureTests(unittest.TestCase):
    def test_flat_route_fragments_the_coat(self):
        """The baseline this step replaces: the flat distance keyer
        keeps the skin and eats the coat's interior."""
        im = strike_figure()
        out, _ = key.key_simple(im, PLUM, tol=40.0, soft=40.0)
        alpha = np.asarray(out)[:, :, 3] >= 128
        coat = figurekey.protect_mask(im, COAT_SPEC)
        kept = float((alpha & coat).sum()) / float(coat.sum())
        self.assertLess(kept, 0.6, "the flat keyer should lose most of the coat")

    def test_protected_keying_extracts_the_whole_figure(self):
        im = strike_figure()
        sprite, stats = figurekey.key_figure(im, PLUM, COAT_SPEC)
        self.assertTrue(stats["ok"], stats["message"])
        m = stats["completeness"]["measurements"]
        self.assertEqual(m["protected_coverage"], 1.0)
        # The coat sits inside the frame, so none of the protected
        # colour touches the border. Skin is kept and is not the coat.
        self.assertEqual(m["protected_border_share"], 0.0)
        self.assertEqual(m["protected_enclosed_share"], 1.0)
        self.assertGreater(m["protected_kept_share"], 0.5)
        self.assertLess(m["protected_kept_share"], 1.0)
        self.assertIn("border-connected", stats["message"])
        self.assertIn("touches the frame border", " ".join(stats["checked"]))
        self.assertEqual(stats["dropped_components"], [])
        lm = stats["completeness"]["measurements"]["landmarks"]
        self.assertEqual(lm["crown"], 18)
        self.assertEqual(lm["sole"], 222)
        self.assertEqual(sprite.size, (152 - 88 + 1, 222 - 18 + 1))

    def test_stray_mass_is_dropped_and_reported(self):
        im = strike_figure()
        d = ImageDraw.Draw(im)
        d.rectangle([10, 10, 22, 22], fill=SKIN)             # a floater, not the figure
        sprite, stats = figurekey.key_figure(im, PLUM, COAT_SPEC)
        self.assertTrue(stats["ok"], stats["message"])
        self.assertEqual(len(stats["dropped_components"]), 1)
        self.assertEqual(stats["dropped_components"][0]["px"], 13 * 13)

    def test_protecting_the_ground_itself_fails_loudly(self):
        """A spec that matches the ground colour protects the ground
        everywhere (the markergate black class covers the plum
        ground's value): the extraction must refuse, not return the
        whole frame wearing a pass."""
        im = strike_figure()
        sprite, stats = figurekey.key_figure(im, PLUM, "black")
        self.assertFalse(stats["ok"])
        self.assertTrue(stats["ground_protected"])
        self.assertIn("itself matches the protected spec", stats["message"])

    def test_completeness_read_fails_a_fragment(self):
        """The #42c lesson as a test: take the whole extraction, cut
        everything below the hip away, and the read must fail —
        naming the lost protected rows — where a bare pixel count
        would have passed it."""
        im = strike_figure()
        sprite, stats = figurekey.key_figure(im, PLUM, COAT_SPEC)
        self.assertTrue(stats["ok"])
        frag = Image.new("RGBA", im.size, (0, 0, 0, 0))
        full = Image.new("RGBA", im.size, (0, 0, 0, 0))
        box = stats["box"]
        full.paste(sprite, (box[0], box[1]), sprite)
        frag.paste(full.crop((0, 0, im.size[0], 140)))       # coat top only
        check = figurekey.check_extraction(im, frag, COAT_SPEC)
        self.assertFalse(check["ok"])
        joined = " ".join(check["problems"])
        self.assertIn("lower part is missing", joined)
        self.assertLess(check["measurements"]["protected_coverage"], 0.98)

    def test_check_extraction_has_no_tol_parameter(self):
        """Issue #1314: check_extraction accepted the caller's ground
        tolerance and never read it — the completeness verdict was
        identical whatever --tol the caller tuned. The parameter is
        gone; the tolerance that grades protected colours is each
        spec's own (DEFAULT_PROTECT_TOL), and key_figure's tol drives
        only its seed, as its docstring says."""
        import inspect
        self.assertNotIn("tol", inspect.signature(figurekey.check_extraction).parameters)

    def test_empty_protect_spec_is_named_unprotected(self):
        """Issue #1225: a keying with no protect spec must say so.
        A plain pass used to omit coverage, so it read the same as a
        protected one. A declared spec is carried on the verdict."""
        im = strike_figure()
        sprite = im.convert("RGBA")
        check = figurekey.check_extraction(im, sprite)
        self.assertTrue(check["measurements"]["protect"]["unprotected"])
        self.assertEqual(check["measurements"]["protect"]["declared"], [])
        self.assertIsNone(check["measurements"]["protected_coverage"])
        self.assertIsNone(check["measurements"]["protected_kept_share"])
        self.assertIsNone(check["measurements"]["protected_border_share"])
        self.assertNotIn("border-connected",
                         figurekey.check_message(check, check["measurements"]["figure_px"]))
        _sprite, bare = figurekey.key_figure(im, PLUM)
        self.assertTrue(bare["protect"]["unprotected"])
        self.assertIn("no protect spec", " ".join(bare["checked"]))
        self.assertNotIn("protected colours kept", " ".join(bare["checked"]))
        _sprite, named = figurekey.key_figure(im, PLUM, COAT_SPEC)
        self.assertFalse(named["protect"]["unprotected"])
        self.assertEqual(named["protect"]["declared"], COAT_SPEC)
        self.assertEqual(named["completeness"]["measurements"]["protect"]["declared"], COAT_SPEC)
        self.assertIn("protected_coverage", named["completeness"]["measurements"])
        self.assertIsNotNone(named["completeness"]["measurements"]["protected_coverage"])

    def test_completeness_read_fails_a_squat_silhouette(self):
        """No protected colours declared: the landmark leg alone
        must still refuse a silhouette with no legs."""
        im = Image.new("RGB", (120, 120), PLUM)
        d = ImageDraw.Draw(im)
        d.rectangle([30, 10, 90, 60], fill=SKIN)             # a bust, no legs
        sprite = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sprite)
        sd.rectangle([30, 10, 90, 60], fill=SKIN + (255,))
        check = figurekey.check_extraction(im, sprite)
        self.assertFalse(check["ok"])
        self.assertIn("segment", " ".join(check["problems"]))

    def test_border_connected_protected_colour_is_named(self):
        """Issue #1226: a protected colour that also fills a backdrop
        connected to the frame border is kept with the figure, and
        coverage of that colour can still be whole. The verdict names
        the border-connected share, and an enclosed pocket of the same
        colour is counted apart from it. The numbers do not themselves
        refuse the key."""
        magenta = (232, 40, 150)
        im = Image.new("RGB", (100, 120), (240, 240, 240))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 50, 45, 119], fill=magenta)          # backdrop, on the border
        d.ellipse([40, 12, 70, 42], fill=SKIN)               # head
        d.rectangle([44, 40, 66, 95], fill=magenta)          # coat, touching the backdrop
        d.rectangle([50, 22, 58, 30], fill=magenta)          # pocket inside the head
        spec = {"rgb": list(magenta), "tol": 0}
        _sprite, stats = figurekey.key_figure(im, (240, 240, 240), spec)
        m = stats["completeness"]["measurements"]
        self.assertEqual(m["protected_coverage"], 1.0)
        self.assertFalse(stats["ground_protected"])
        self.assertGreater(m["protected_border_share"], 0.5)
        self.assertGreater(m["protected_enclosed_px"], 0)
        self.assertLess(m["protected_enclosed_share"], 0.5)
        self.assertIn("border-connected",
                      figurekey.check_message(stats["completeness"], stats["figure_px"]))
        self.assertIn("touches the frame border", " ".join(stats["checked"]))


class PaintOutTests(unittest.TestCase):
    def scene(self):
        """A steel block on the floor (set dressing), a steel hammer
        head resting on it (one component with the block — same
        colour touching itself), and a gold prop standing apart."""
        im = Image.new("RGB", (240, 240), GROUND2)
        d = ImageDraw.Draw(im)
        d.rectangle([60, 170, 200, 230], fill=STEEL)         # the block
        d.rectangle([110, 130, 160, 172], fill=STEEL)        # the hammer head, resting on it
        d.rectangle([15, 180, 45, 225], fill=GOLD)           # a held prop, apart
        return im

    def test_tabletop_rule_saves_the_resting_prop(self):
        im = self.scene()
        out, stats = figurekey.paint_out(im, STEEL_SPEC, min_w=100, min_h=40,
                                         grounded=0.9, keep_above_surface=True)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[150, 135]), STEEL, "the hammer head survives")
        self.assertEqual(tuple(arr[210, 130]), GROUND2, "the block is painted out")
        comp = stats["components"][0]
        self.assertEqual(comp["action"], "painted")
        self.assertGreater(comp["restored_px"], 0)
        self.assertEqual(comp["surface_row"], 170)

    def test_tabletop_contact_rows_stay_painted(self):
        # Issue #1708: the restore reached two rows too low — the
        # tabletop row (170 in this scene) and the row below it,
        # the 2 contact rows the rule's own docstring says stay
        # painted, were restored as dressing. The old assertions
        # read the hammer (row 150) and the block's interior (row
        # 210) and never the contact rows themselves.
        im = self.scene()
        out, stats = figurekey.paint_out(im, STEEL_SPEC, min_w=100, min_h=40,
                                         grounded=0.9, keep_above_surface=True)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[150, 135]), STEEL, "the hammer head survives")
        self.assertEqual(tuple(arr[170, 190]), GROUND2,
                         "the tabletop row stays painted")
        self.assertEqual(tuple(arr[171, 190]), GROUND2,
                         "the contact row below it stays painted")

    def test_without_the_rule_the_prop_is_swallowed(self):
        im = self.scene()
        out, stats = figurekey.paint_out(im, STEEL_SPEC, min_w=100, min_h=40, grounded=0.9)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[150, 135]), GROUND2, "head painted with the block")

    def test_keep_colours_are_never_painted(self):
        im = self.scene()
        out, stats = figurekey.paint_out(im, [STEEL_SPEC, "gold"], keep="gold",
                                         min_w=20, min_h=20)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[200, 30]), GOLD, "the gold prop is kept")
        kept = [c for c in stats["components"] if c["action"] == "kept"]
        self.assertTrue(any("keep colours cover" in c["reason"] for c in kept))

    def test_size_gates_keep_small_masses(self):
        im = self.scene()
        out, stats = figurekey.paint_out(im, STEEL_SPEC, min_w=500, min_h=500)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[210, 130]), STEEL, "under the gates: untouched")
        self.assertEqual(stats["painted_px"], 0)


class CompositeBackTests(unittest.TestCase):
    def test_only_the_silhouette_comes_from_the_edit(self):
        src = Image.new("RGB", (120, 120), (40, 40, 90))
        d = ImageDraw.Draw(src)
        d.rectangle([45, 30, 75, 110], fill=COAT)            # the figure, in the source
        ed = src.copy()
        e = ImageDraw.Draw(ed)
        e.rectangle([20, 20, 100, 115], fill=(200, 60, 60))  # the repaint: wrong bg…
        e.rectangle([48, 28, 72, 110], fill=COAT)            # …and the figure redrawn, shifted
        out, stats = figurekey.composite_back(src, ed, (20, 20, 100, 115), COAT_SPEC)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[60, 60]), COAT)           # the edit's figure kept
        self.assertEqual(tuple(arr[60, 30]), (40, 40, 90),   # the box's bg restored…
                         )
        self.assertEqual(tuple(arr[60, 90]), (40, 40, 90))
        self.assertGreater(stats["restored_px"], stats["kept_px"])


# ------------------------------------------------------- the enclosure route (#1140)

DARK_GROUND = (17, 11, 22)   # the staged frames' near-black surround
COAT2 = (12, 11, 15)         # the figure's coat — and a scenery pocket wears it too
BAND = (52, 62, 84)          # the lit scenery band the figure stands in front of
MAGENTA = (232, 40, 150)
SKIN2 = (238, 205, 185)
SKIN_SPEC = {"rgb": [238, 205, 185], "tol": 60}
LOCATORS = ["magenta", SKIN_SPEC]


def enclosed_scene(size=(320, 240)):
    """The #1140 failure shape, drawn: a dark-coated figure with
    magenta trim and skin face/hands stands in front of a lit band,
    on a near-black ground. The traps, all measured on the staged
    frames: a scenery pocket wearing the coat's exact colour, a dark
    HUD box, and a pale patch on the band wearing the skin spec —
    none of them vouched for by the figure's locators."""
    w, h = size
    im = Image.new("RGB", size, DARK_GROUND)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 70, w - 1, 130], fill=BAND)              # the lit band
    d.rectangle([8, 8, 70, 40], fill=(5, 4, 6))              # a dark HUD box
    d.rectangle([230, 80, 258, 96], fill=SKIN2)              # the skin decoy on the band
    d.rectangle([240, 160, 280, 200], fill=COAT2)            # the coat-coloured pocket
    d.rectangle([140, 60, 180, 84], fill=COAT2)              # hat
    d.rectangle([140, 78, 180, 84], fill=MAGENTA)            # hat band (locator)
    d.rectangle([150, 86, 170, 102], fill=SKIN2)             # face (locator)
    d.rectangle([136, 104, 184, 190], fill=COAT2)            # coat
    for x, y in [(138, 120), (176, 120), (138, 150), (176, 150), (138, 180), (176, 180)]:
        d.rectangle([x, y, x + 4, y + 4], fill=MAGENTA)      # trim (locators)
    d.rectangle([128, 130, 136, 142], fill=SKIN2)            # hands (locators)
    d.rectangle([184, 130, 192, 142], fill=SKIN2)
    d.rectangle([142, 190, 158, 224], fill=COAT2)            # legs
    d.rectangle([162, 190, 178, 224], fill=COAT2)
    d.rectangle([140, 224, 160, 230], fill=COAT2)            # boots
    d.rectangle([160, 224, 180, 230], fill=COAT2)
    return im


class EnclosureTests(unittest.TestCase):
    def test_enclosure_extracts_the_figure_whole(self):
        im = enclosed_scene()
        sprite, stats = figurekey.key_figure(im, None, LOCATORS, enclose=True)
        self.assertTrue(stats["ok"], stats["message"])
        self.assertEqual(stats["method"], "figure-enclosed")
        meas = stats["completeness"]["measurements"]
        self.assertEqual(meas["protected_coverage"], 1.0)
        self.assertFalse(meas["protect"]["unprotected"])
        self.assertEqual(stats["protect"]["declared"], LOCATORS)
        # graded against the gathered locators only: the skin decoy on
        # the band is protected-coloured but not figure, and the read
        # must not count it
        total_loc = int(figurekey.protect_mask(im, LOCATORS).sum())
        self.assertLess(meas["protected_px"], total_loc)
        box = stats["box"]
        self.assertLessEqual(box[0], 136)                    # hands in
        self.assertGreaterEqual(box[2], 185)
        self.assertLessEqual(box[1], 66)                     # crown at the hat
        self.assertGreaterEqual(box[3], 225)                 # sole at the boots
        self.assertLess(box[2] - box[0], 100)                # and nothing like the band's span
        alpha = np.zeros((240, 320), dtype=bool)
        spr = np.asarray(sprite)[:, :, 3] >= 128
        alpha[box[1]:box[3], box[0]:box[2]] = spr
        self.assertTrue(alpha[150, 160])                     # the coat's centre is figure
        self.assertFalse(alpha[180, 260])                    # the coat-coloured pocket is not
        self.assertFalse(alpha[100, 60])                     # the band away from her is not
        self.assertFalse(alpha[24, 39])                      # the HUD box is not

    def test_classic_route_keys_the_band_on_the_same_scene(self):
        """The broken twin: on this scene the palette route either
        refuses itself (the black spec covers the ground) or, narrowed,
        keys the band with the figure inside it."""
        im = enclosed_scene()
        _s, refused = figurekey.key_figure(
            im, None, LOCATORS + [{"rgb": [15, 15, 20], "tol": 45}])
        self.assertFalse(refused["ok"])
        _s, banded = figurekey.key_figure(
            im, None, LOCATORS + [{"rgb": [15, 15, 20], "tol": 3}])
        self.assertGreater(banded["box"][2] - banded["box"][0], 300,
                           "the narrowed classic route spans the band")

    def test_enclosure_refuses_without_locators(self):
        im = enclosed_scene()
        with self.assertRaises(ValueError) as ctx:
            figurekey.key_figure(im, None, (), enclose=True)
        self.assertIn("no locator colours declared", str(ctx.exception))

    def test_enclosure_refuses_when_locators_never_gather(self):
        im = Image.new("RGB", (320, 240), DARK_GROUND)
        d = ImageDraw.Draw(im)
        for x, y in [(10, 10), (300, 10), (10, 220), (300, 220)]:
            d.rectangle([x, y, x + 3, y + 3], fill=MAGENTA)  # four lone specks
        with self.assertRaises(ValueError) as ctx:
            figurekey.key_figure(im, None, LOCATORS, enclose=True)
        self.assertIn("gather", str(ctx.exception))

    def test_crown_slab_falls_to_the_plain_tier(self):
        """A coat-coloured slab floats above the figure, vouched by
        two trim specks on the hat's top edge: the full tier's closure
        reaches far above the highest vouched mass, so the crown guard
        retries plain — locators and bounded masses only — and the
        slab stays scenery. What the plain tier gathers in this scene
        is the head and upper torso: the coat's body component runs
        into the dark ground, and the lower trim row sits in a rival
        cluster across a gap the bridge does not span. Before the
        plausibility audit (#1175) that partial extraction reported
        ok, graded against the plain cluster's own locators; the
        audit reads the declared colours' hue family instead, finds
        it continuing below the extraction's sole in its own
        columns, and names the fragment. The rescue still did its
        own job — the slab is out and the crown is the hat's — and
        the audit is a second, independent read that this scene's
        plain extraction fails honestly."""
        im = Image.new("RGB", (480, 300), DARK_GROUND)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 110, 479, 180], fill=BAND)
        d.rectangle([200, 36, 260, 65], fill=COAT2)          # the slab
        d.rectangle([200, 80, 260, 104], fill=COAT2)         # hat
        d.rectangle([200, 92, 260, 100], fill=MAGENTA)       # hat band
        d.rectangle([206, 80, 211, 85], fill=MAGENTA)        # trim on the hat's top edge
        d.rectangle([240, 80, 245, 85], fill=MAGENTA)
        d.rectangle([214, 106, 246, 126], fill=SKIN2)        # face
        d.rectangle([196, 128, 264, 220], fill=COAT2)        # coat
        for x, y in [(198, 150), (256, 150), (198, 185), (256, 185)]:
            d.rectangle([x, y, x + 5, y + 5], fill=MAGENTA)  # trim
        d.rectangle([206, 220, 224, 282], fill=COAT2)        # legs
        d.rectangle([236, 220, 254, 282], fill=COAT2)
        d.rectangle([204, 282, 226, 290], fill=COAT2)        # boots
        d.rectangle([234, 282, 256, 290], fill=COAT2)
        sprite, stats = figurekey.key_figure(im, None, LOCATORS, enclose=True)
        self.assertEqual(stats["enclosure"]["tier"], "plain")
        self.assertGreaterEqual(stats["box"][1], 74)         # the slab (top row 36) is out
        self.assertLessEqual(stats["box"][1], 88)            # the hat (top row 80) is in
        self.assertFalse(stats["ok"])
        self.assertTrue(any("hue family continues" in p
                            for p in stats["completeness"]["problems"]),
                        stats["completeness"]["problems"])


# ------------------------------------------------------- the plausibility audit (#1175)

TRIM_SHADE = (168, 24, 108)  # the coat trim's lower shade: the magenta hue family, outside a ±30 ball on (232,40,150)
COAT3 = (21, 17, 26)         # the coat's second dark shade — the coat is striped, no single colour spans it
NARROW = [{"rgb": list(MAGENTA), "tol": 30}, SKIN_SPEC]


def shaded_trim_scene(lower=TRIM_SHADE):
    """The #1175 failure shape, drawn: the same figure as the
    enclosure scene, but its coat is striped across two dark shades
    (no single colour mass spans it, as in a dithered rendering)
    and the trim below the chest is drawn in a shade of the same
    hue family that a narrow exact-colour locator ball does not
    cover. Under the narrow spec the locators gather only around
    the head and upper chest; under the class spec, or with the
    lower trim in the declared shade, they trace the whole figure."""
    im = Image.new("RGB", (320, 240), DARK_GROUND)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 70, 319, 130], fill=BAND)                # the lit band
    d.rectangle([140, 60, 180, 84], fill=COAT2)              # hat
    d.rectangle([140, 78, 180, 84], fill=MAGENTA)            # hat band (locator under both specs)
    d.rectangle([150, 86, 170, 102], fill=SKIN2)             # face (locator)
    for i, y in enumerate(range(104, 200, 6)):               # the striped coat
        d.rectangle([136, y, 184, y + 5], fill=COAT2 if i % 2 == 0 else COAT3)
    for x, y in [(138, 120), (176, 120)]:
        d.rectangle([x, y, x + 4, y + 4], fill=MAGENTA)      # upper trim (locator under both)
    d.rectangle([128, 130, 136, 142], fill=SKIN2)            # hands (locators)
    d.rectangle([184, 130, 192, 142], fill=SKIN2)
    for x, y in [(138, 150), (176, 150), (138, 172), (176, 172), (138, 192), (176, 192)]:
        d.rectangle([x, y, x + 4, y + 4], fill=lower)        # lower trim (the shade is the variable)
    for i, y in enumerate(range(200, 230, 6)):               # the striped legs
        c = COAT2 if i % 2 == 0 else COAT3
        d.rectangle([142, y, 158, y + 5], fill=c)
        d.rectangle([162, y, 178, y + 5], fill=c)
    d.rectangle([140, 230, 160, 236], fill=COAT2)            # boots
    d.rectangle([160, 230, 180, 236], fill=COAT2)
    return im


class PlausibilityAuditTests(unittest.TestCase):
    def test_fragment_holding_all_its_locators_refuses(self):
        """Under the narrow spec the enclosure closes around the
        head and upper chest and every locator it gathered sits
        inside the fragment — the completeness read against the
        gathered locators passes it. The audit reads the declared
        colours' hue family instead: the trim's family continues
        down the coat in the extraction's own columns, and the
        fragment is named."""
        im = shaded_trim_scene()
        _sprite, stats = figurekey.key_figure(im, None, NARROW, enclose=True)
        self.assertFalse(stats["ok"])
        self.assertLess(stats["box"][3], 200, "the gathering stopped above the coat's bottom")
        problems = stats["completeness"]["problems"]
        self.assertTrue(any("hue family continues" in p and "below" in p
                            for p in problems), problems)
        plaus = stats["enclosure"]["plausibility"]
        self.assertGreater(plaus["reach_below_px"], plaus["limit_px"])

    def test_the_same_scene_whole_under_the_class_spec(self):
        """The class spec's locators trace the whole figure (the
        lower shade is inside the class), the enclosure extracts
        her whole, and the audit — whose trace for a class spec is
        the declared mask itself — reaches no further than the
        extraction."""
        im = shaded_trim_scene()
        _sprite, stats = figurekey.key_figure(im, None, LOCATORS, enclose=True)
        self.assertTrue(stats["ok"], stats["message"])
        self.assertGreaterEqual(stats["box"][3], 230)
        plaus = stats["enclosure"]["plausibility"]
        self.assertLessEqual(plaus["reach_below_px"], plaus["limit_px"])
        self.assertLessEqual(plaus["reach_above_px"], plaus["limit_px"])

    def test_whole_twin_under_the_narrow_spec(self):
        """With the lower trim in the declared shade, the narrow
        spec's locators trace the whole figure and the extraction
        passes the audit it failed in the shaded scene."""
        im = shaded_trim_scene(lower=MAGENTA)
        _sprite, stats = figurekey.key_figure(im, None, NARROW, enclose=True)
        self.assertTrue(stats["ok"], stats["message"])
        self.assertGreaterEqual(stats["box"][3], 230)

    def test_family_mass_in_a_foreign_column_does_not_refuse(self):
        """A tall saturated mass of an undeclared family standing
        in its own columns, taller than the figure, is not the
        figure's trace: the audit reads the declared colours'
        families, in the extraction's own columns only."""
        im = shaded_trim_scene(lower=MAGENTA)
        d = ImageDraw.Draw(im)
        d.rectangle([268, 16, 288, 236], fill=(60, 200, 80))  # a green sign, foreign family and column
        _sprite, stats = figurekey.key_figure(im, None, NARROW, enclose=True)
        self.assertTrue(stats["ok"], stats["message"])
        self.assertGreaterEqual(stats["box"][3], 230)


if __name__ == "__main__":
    unittest.main()
