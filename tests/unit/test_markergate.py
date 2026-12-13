"""The marker gate (issue #1109): every check proven on a planted
defect and on a clean sprite — a gate that has never been seen
failing on a defect it names is unproven. The fixtures are drawn
figures whose markers are present, removed, or planted below the
staged grid's resolution under the test's control. The planted case
behind the module is a real one (a staged sprite whose record
claimed a skull, a ribcage and a chest orb that the staged pixels
did not carry); it is transcribed here as drawn shapes, the way the
proportion tests transcribe their production key set."""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import markergate

BONE = (232, 224, 208)
DARK = (28, 26, 34)
RED = (205, 32, 44)
PURPLE = (110, 40, 140)
TAN = (178, 145, 116)

SPEC = [
    {"name": "skull", "region": {"x": [0.2, 0.8], "y": [0.0, 0.22]}, "probes": [
        {"kind": "share", "colour": "bone", "min": 0.15},
        {"kind": "blob", "colour": "dark",
         "region": {"x": [0.35, 0.65], "y": [0.03, 0.15]},
         "min": 0.0005, "count": 2}]},
    {"name": "ribcage and chest orb", "region": {"x": [0.25, 0.75], "y": [0.22, 0.45]},
     "probes": [
         {"kind": "bands", "colour": "bone",
          "region": {"x": [0.38, 0.62], "y": [0.22, 0.45]}, "min": 3, "row_share": 0.2},
         {"kind": "blob", "colour": "red",
          "region": {"x": [0.38, 0.62], "y": [0.22, 0.45]}, "min": 0.002, "count": 1}]},
    {"name": "robe", "region": {"x": [0.1, 0.9], "y": [0.45, 1.0]}, "probes": [
        {"kind": "share", "colour": "purple", "min": 0.4}]},
]


def _sprite(orb=True, sockets=2, ribs=True, size=(100, 200)):
    """A robed figure on transparency: bone skull with dark sockets,
    a ribbed chest with a red orb, a purple robe."""
    w, h = size
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = w // 2
    # robe
    d.rectangle([w * 0.2, h * 0.45, w * 0.8, h * 0.99], fill=PURPLE + (255,))
    # torso
    d.rectangle([w * 0.28, h * 0.20, w * 0.72, h * 0.46], fill=DARK + (255,))
    if ribs:
        for i in range(4):
            y = h * (0.25 + i * 0.05)
            d.rectangle([w * 0.38, y, w * 0.62, y + h * 0.018], fill=BONE + (255,))
    if orb:
        r = w * 0.055
        cy = h * 0.335
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=RED + (255,))
    # skull
    d.ellipse([w * 0.36, h * 0.02, w * 0.64, h * 0.20], fill=BONE + (255,))
    for i in range(sockets):
        sx = cx + (-1 if i == 0 else 1) * w * 0.06
        sy = h * 0.085
        r = w * 0.032
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=DARK + (255,))
    return im


class Gate(unittest.TestCase):
    def test_clean_sprite_passes_with_numbers(self):
        rep = markergate.markers_report(_sprite(), SPEC)
        self.assertTrue(rep["ok"], rep["message"])
        self.assertEqual([r["name"] for r in rep["markers"]],
                         ["skull", "ribcage and chest orb", "robe"])
        self.assertTrue(all(r["ok"] for r in rep["markers"]))
        self.assertEqual(rep["staged_size"], [100, 200])
        self.assertTrue(rep["notProven"])

    def test_missing_orb_fails_its_marker_and_names_it(self):
        rep = markergate.markers_report(_sprite(orb=False), SPEC)
        self.assertFalse(rep["ok"])
        rows = {r["name"]: r["ok"] for r in rep["markers"]}
        self.assertEqual(rows, {"skull": True, "ribcage and chest orb": False,
                                "robe": True})
        self.assertIn("ribcage and chest orb", rep["message"])

    def test_one_socket_is_not_a_skull(self):
        rep = markergate.markers_report(_sprite(sockets=1), SPEC)
        self.assertFalse(rep["ok"])
        skull = rep["markers"][0]
        self.assertFalse(skull["ok"])
        blob = skull["probes"][1]
        self.assertEqual(blob["measured"]["blobs"], 1)
        self.assertEqual(blob["need"]["count"], 2)

    def test_no_ribs_fails_the_bands_probe(self):
        rep = markergate.markers_report(_sprite(ribs=False), SPEC)
        self.assertFalse(rep["ok"])
        bands = rep["markers"][1]["probes"][0]
        self.assertEqual(bands["measured"]["bands"], 0)

    def test_first_failing_marker_follows_priority_order(self):
        rep = markergate.markers_report(_sprite(orb=False, sockets=1), SPEC)
        self.assertIn("first failing marker in priority order: skull",
                      markergate.check_markers(_sprite(orb=False, sockets=1),
                                                SPEC)["note"])

    def test_empty_picture_fails_plainly(self):
        rep = markergate.markers_report(Image.new("RGBA", (40, 40), (0, 0, 0, 0)), SPEC)
        self.assertFalse(rep["ok"])
        self.assertIn("no figure", rep["message"])

    def test_any_need_marker(self):
        spec = [{"name": "trim", "probes": [
            {"kind": "share", "colour": "gold", "min": 0.5},
            {"kind": "share", "colour": "purple", "min": 0.4}], "need": "any"}]
        rep = markergate.markers_report(_sprite(), spec)
        self.assertTrue(rep["ok"], rep["message"])


class StagedSize(unittest.TestCase):
    def test_the_gate_measures_the_staged_render_not_the_source(self):
        """The planted production defect, in miniature: a marker
        drawn only in pixels the staged render discards passes at
        generation size and fails at staged size."""
        staged = _sprite(size=(100, 200))
        gen = staged.resize((400, 800), Image.NEAREST)
        d = ImageDraw.Draw(gen)
        # erase the honest orb, then plant the orb again as a lattice
        # disc: red only where x or y is 3 mod 4 — one connected mass
        # at generation size, and every pixel of it sits between the
        # staged render's sample points, so the render discards it.
        cx, cy = 200, int(800 * 0.335)
        d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=DARK + (255,))
        arr = np.asarray(gen).copy()
        yy, xx = np.mgrid[cy - 22:cy + 23, cx - 22:cx + 23]
        disc = (xx - cx) ** 2 + (yy - cy) ** 2 <= 22 ** 2
        lattice = ((xx % 4 == 3) | (yy % 4 == 3)) & disc
        arr[cy - 22:cy + 23, cx - 22:cx + 23][lattice] = RED + (255,)
        gen = Image.fromarray(arr)
        at_gen = markergate.markers_report(gen, SPEC)
        self.assertTrue(at_gen["ok"], at_gen["message"])
        at_staged = markergate.markers_report(gen, SPEC, staged=(100, 200))
        self.assertFalse(at_staged["ok"])
        orb_probe = at_staged["markers"][1]["probes"][1]
        self.assertEqual(orb_probe["measured"]["blobs"], 0)
        # and the staged render itself is what was measured
        self.assertEqual(at_staged["staged_size"], [100, 200])

    def test_zero_width_or_height_staged_size_is_named_by_the_gate(self):
        """Issue #1716: the staged-size guard compared (w, h) <= (0, 0)
        as a tuple, so a zero width or a zero height slipped past it
        and the refusal came from PIL's own error instead of the
        gate's plain words."""
        for staged in ((0, 200), (100, 0)):
            with self.assertRaises(ValueError) as cm:
                markergate.markers_report(_sprite(), SPEC, staged=staged)
            self.assertIn("a staged size names a positive width and height",
                          str(cm.exception))


class RegionValidation(unittest.TestCase):
    """Issue #1716: a region is validated as data before any box is
    cut from it. Before the fix, _region_box silently truncated a
    region running past the figure (x to 1.5 certified, its box
    ending past the frame), wrapped a negative one, and read a
    reversed one as an empty measurement — the gate certified boxes
    the spec never declared, with no problem named."""

    def _spec(self, region, at="marker"):
        probe = {"kind": "share", "colour": "purple", "min": 0.4}
        marker = {"name": "robe", "probes": [probe]}
        if at == "marker":
            marker["region"] = region
        else:
            probe["region"] = region
        return [marker]

    def test_region_past_the_figure_is_named(self):
        with self.assertRaises(ValueError) as cm:
            markergate.validate_markers(
                self._spec({"x": [0.1, 1.5], "y": [0.45, 1.0]}))
        self.assertIn("region x is [0.1, 1.5]", str(cm.exception))

    def test_negative_region_is_named(self):
        with self.assertRaises(ValueError) as cm:
            markergate.validate_markers(
                self._spec({"x": [-0.5, 0.4], "y": [0.45, 1.0]}))
        self.assertIn("region x is [-0.5, 0.4]", str(cm.exception))

    def test_reversed_region_is_named(self):
        with self.assertRaises(ValueError) as cm:
            markergate.validate_markers(
                self._spec({"x": [0.9, 0.1], "y": [0.45, 1.0]}))
        self.assertIn("low before high", str(cm.exception))

    def test_probe_region_is_validated_too(self):
        with self.assertRaises(ValueError) as cm:
            markergate.validate_markers(
                self._spec({"y": [0.45, 2.0]}, at="probe"))
        self.assertIn("a probe", str(cm.exception))
        self.assertIn("region y is [0.45, 2.0]", str(cm.exception))

    def test_region_that_is_not_an_object_is_named(self):
        with self.assertRaises(ValueError):
            markergate.validate_markers(self._spec([0.1, 0.9]))

    def test_region_with_an_unknown_axis_is_named(self):
        with self.assertRaises(ValueError) as cm:
            markergate.validate_markers(self._spec({"z": [0.0, 1.0]}))
        self.assertIn("only x and y", str(cm.exception))

    def test_region_axis_must_be_a_pair_of_shares(self):
        for bad in ([0.1], "wide", [0.1, "x"], [True, 1.0]):
            with self.assertRaises(ValueError):
                markergate.validate_markers(self._spec({"x": bad}))

    def test_the_gate_refuses_a_bad_region_end_to_end(self):
        with self.assertRaises(ValueError):
            markergate.markers_report(
                _sprite(), self._spec({"x": [0.1, 1.5], "y": [0.45, 1.0]}))

    def test_valid_regions_still_validate(self):
        for region in ({"x": [0.0, 1.0], "y": [0.0, 1.0]},
                       {"x": [0.25, 0.75]},
                       {"y": [0.45, 1.0]}, None):
            out = markergate.validate_markers(self._spec(region))
            self.assertEqual(out[0]["region"], region)


class SpecLoading(unittest.TestCase):
    def test_subject_record_homes(self):
        doc = {"id": "x", "markers": SPEC}
        self.assertEqual(markergate.markers_from_subject(doc)[0]["name"], "skull")
        doc = {"facets": {"markers": {"markers": SPEC}}}
        self.assertEqual(markergate.markers_from_subject(doc)[0]["name"], "skull")
        doc = {"facets": {"markers": SPEC}}
        self.assertEqual(markergate.markers_from_subject(doc)[0]["name"], "skull")
        doc = {"sections": {"markers": {"data": {"markers": SPEC}}}}
        self.assertEqual(markergate.markers_from_subject(doc)[0]["name"], "skull")
        self.assertIsNone(markergate.markers_from_subject({"id": "x"}))

    def test_the_canonical_home_wins(self):
        """Issue #1123: the markers section is the list's canonical
        home — a record carrying it beside the older homes is gated
        on the section's list, and the facet outranks the top-level
        list when the section is absent."""
        other = [{"name": "other", "probes": [
            {"kind": "share", "colour": "red", "min": 0.1}]}]
        doc = {"markers": other, "facets": {"markers": other},
               "sections": {"markers": {"data": {"markers": SPEC}}}}
        self.assertEqual(markergate.markers_from_subject(doc)[0]["name"],
                         "skull")
        doc = {"markers": other, "facets": {"markers": SPEC}}
        self.assertEqual(markergate.markers_from_subject(doc)[0]["name"],
                         "skull")
        doc = {"markers": SPEC,
               "sections": {"markers": {"data": {"markers": other}}}}
        self.assertEqual(markergate.markers_from_subject(doc)[0]["name"],
                         "other")

    def test_load_spec_shapes(self):
        self.assertEqual(markergate.load_spec(SPEC)[1]["name"],
                         "ribcage and chest orb")
        self.assertEqual(markergate.load_spec({"markers": SPEC})[0]["name"], "skull")
        with self.assertRaises(ValueError):
            markergate.load_spec({"id": "nothing here"})

    def test_malformed_specs_raise_plain_words(self):
        for bad in ([], [{"probes": [{"kind": "share", "colour": "red"}]}],
                    [{"name": "x", "probes": []}],
                    [{"name": "x", "probes": [{"kind": "glow", "colour": "red"}]}],
                    [{"name": "x", "probes": [{"kind": "share"}]}]):
            with self.assertRaises(ValueError):
                markergate.validate_markers(bad)

    def test_unknown_colour_raises(self):
        spec = [{"name": "x", "probes": [{"kind": "share", "colour": "octarine",
                                          "min": 0.1}]}]
        with self.assertRaises(ValueError):
            markergate.check_markers(_sprite(), spec)


if __name__ == "__main__":
    unittest.main()
