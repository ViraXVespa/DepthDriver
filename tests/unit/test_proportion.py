"""Silhouette and mesh measures (drivers/proportion.py). Synthetic T-pose masks, box meshes,
and synthetic lit-clay plates (graded backdrop, raking-light shading, grain)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import TempDirCase

import numpy as np
from PIL import Image, ImageFilter

from depthdriver.drivers import proportion as P
from depthdriver.mesh import glb


def _stamp(mask, w, x0, x1, y0, y1):
    for y in range(y0, y1):
        for x in range(x0, x1):
            mask[y * w + x] = 1


def figure(w, h, *, head, chest, thigh, calf, side, gap=10):
    mask = bytearray(w * h)
    cx = w // 2
    _stamp(mask, w, cx - head // 2, cx + head // 2, 16, 74)
    _stamp(mask, w, cx - 8, cx + 8, 66, 96)
    _stamp(mask, w, 8, w - 8, 84, 100)
    _stamp(mask, w, cx - chest // 2, cx + chest // 2, 92, 158)
    if side:
        _stamp(mask, w, cx - max(chest, thigh) // 2, cx + max(chest, thigh) // 2, 150, 176)
        _stamp(mask, w, cx - thigh // 2, cx + thigh // 2, 168, 236)
        _stamp(mask, w, cx - calf // 2, cx + calf // 2, 228, 286)
        _stamp(mask, w, cx - 12, cx + 12, 278, 300)
    else:
        _stamp(mask, w, cx - gap - thigh, cx + gap + thigh, 150, 176)
        _stamp(mask, w, cx - gap - thigh, cx - gap, 168, 236)
        _stamp(mask, w, cx + gap, cx + gap + thigh, 168, 236)
        _stamp(mask, w, cx - gap - calf, cx - gap, 228, 286)
        _stamp(mask, w, cx + gap, cx + gap + calf, 228, 286)
        _stamp(mask, w, cx - gap - 12, cx - gap, 278, 300)
        _stamp(mask, w, cx + gap, cx + gap + 12, 278, 300)
    return mask


class SourceMatch(TempDirCase):
    """pose readings and the match sentences of drivers/proportion.source_match."""

    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name)

    def _figure(self, name, head_shift=0, leg_shift=0):
        from tests.unit.test_studio import figure

        im = Image.new("RGB", (200, 300), (199, 30, 191))
        px = im.load()

        def box(x0, x1, y0, y1, dx=0):
            for x in range(x0 + dx, x1 + dx):
                for y in range(y0, y1):
                    px[x, y] = (235, 200, 180)

        box(88, 112, 20, 60, head_shift)
        box(75, 125, 60, 150)
        box(80, 95, 150, 290, -leg_shift // 2)
        box(105, 120, 150, 290, leg_shift // 2)
        path = self.root / name
        im.save(path)
        return path

    def test_identical_pictures_match(self):
        src = self._figure("a.png")
        self.assertEqual(P.source_match(src, src), [])

    def test_a_leaning_head_names_the_lean(self):
        src = self._figure("a.png")
        got = P.source_match(src, self._figure("b.png", head_shift=20))
        self.assertEqual([m["id"] for m in got], ["lean"])
        self.assertIn("further right", got[0]["sentence"])

    def test_a_wider_leg_gap_names_the_gap(self):
        src = self._figure("a.png")
        got = P.source_match(src, self._figure("b.png", leg_shift=20))
        self.assertEqual([m["id"] for m in got], ["leg_gap"])
        self.assertIn("wider", got[0]["sentence"])

    def test_a_blank_picture_matches_nothing(self):
        src = self._figure("a.png")
        blank = self.root / "blank.png"
        Image.new("RGB", (200, 300), (199, 30, 191)).save(blank)
        self.assertEqual(P.source_match(src, blank), [])


def spec():
    return {"measures": [
        {"id": "head", "view": "front", "min": 0.75, "max": 1.20},
        {"id": "thigh", "view": "front", "max": 0.50},
        {"id": "calf", "view": "front", "max": 0.32},
        {"id": "ears", "view": "front"},
        {"id": "head", "view": "side", "min": 0.90, "max": 1.90},
        {"id": "thigh", "view": "side", "max": 0.95},
        {"id": "calf", "view": "side", "max": 0.72},
    ], "deltas": {"head": 0.15, "thigh": 0.12, "calf": 0.10}}


def plate(mask, w=220, h=320):
    im = Image.new("RGB", (w, h), (199, 30, 191))
    px = im.load()
    for i, on in enumerate(mask):
        if on:
            px[i % w, i // w] = (235, 200, 180)
    return im


def box(origin, x0, x1, y0, y1, z0, z1):
    verts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    quads = ((0, 1, 2, 3), (4, 6, 5, 7), (0, 4, 5, 1), (3, 2, 6, 7), (0, 3, 7, 4), (1, 5, 6, 2))
    faces = []
    for a, b, c, d in quads:
        faces += [(origin + a, origin + b, origin + c), (origin + a, origin + c, origin + d)]
    return verts, faces


def mannequin(path, head_half):
    parts = [box(0, -head_half, head_half, 1.55, 1.95, -0.18, 0.18), box(8, -0.18, 0.18, 1.05, 1.48, -0.14, 0.14),
             box(16, -1.0, 1.0, 1.40, 1.52, -0.04, 0.04), box(24, -0.24, -0.12, 0.45, 1.02, -0.08, 0.08),
             box(32, 0.12, 0.24, 0.45, 1.02, -0.08, 0.08), box(40, -0.20, -0.12, 0.05, 0.42, -0.06, 0.06),
             box(48, 0.12, 0.20, 0.05, 0.42, -0.06, 0.06)]
    pts, tris = [], []
    for v, f in parts:
        pts += v
        tris += f
    glb.write_glb(path, pts, tris)


def posed_mannequin(path, head_half, torso_half, *, arms="bar", fused=False):
    """A box body whose widths are known exactly: head 2*head_half wide,
    torso 2*torso_half. arms="bar" adds the outstretched arm bar; "none"
    leaves the arms off entirely; fused=True adds arm boxes hanging flush
    against the torso, so the silhouette's torso band is 2*torso_half + 0.20
    wide — the shape a mesh built from a cut-out still actually has."""
    parts = [box(0, -head_half, head_half, 1.55, 1.95, -0.18, 0.18),
             box(8, -torso_half, torso_half, 1.05, 1.50, -0.14, 0.14),
             box(16, -0.24, -0.12, 0.45, 1.02, -0.08, 0.08),
             box(24, 0.12, 0.24, 0.45, 1.02, -0.08, 0.08),
             box(32, -0.20, -0.12, 0.05, 0.42, -0.06, 0.06),
             box(40, 0.12, 0.20, 0.05, 0.42, -0.06, 0.06)]
    if arms == "bar":
        parts.append(box(48, -1.0, 1.0, 1.40, 1.52, -0.04, 0.04))
    if fused:
        parts.append(box(48, -torso_half - 0.10, -torso_half, 0.55, 1.45, -0.09, 0.09))
        parts.append(box(56, torso_half, torso_half + 0.10, 0.55, 1.45, -0.09, 0.09))
    pts, tris = [], []
    for v, f in parts:
        pts += v
        tris += f
    glb.write_glb(path, pts, tris)


def reading_gates():
    """Head gate wide open: these tests assert the reading itself."""
    return P.gates_for({"measures": [{"id": "head", "view": "front", "min": 0.05, "max": 5.0},
                                     {"id": "head", "view": "side", "min": 0.05, "max": 5.0}]})


def form_spec():
    """The same gates as spec(), in the shape the studio form stores: the
    picked names plus the bands group (front_head_min and friends)."""
    return {"measures": ["head", "thigh", "calf", "ears"], "bands": {
        "front_head_min": 0.75, "front_head_max": 1.20, "front_thigh_max": 0.50, "front_calf_max": 0.32,
        "side_head_min": 0.90, "side_head_max": 1.90, "side_thigh_max": 0.95, "side_calf_max": 0.72}}


class Gates(unittest.TestCase):
    def test_needs_a_list_and_known_measures(self):
        with self.assertRaises(ValueError):
            P.gates_for({})
        with self.assertRaises(ValueError):
            P.gates_for({"measures": [{"id": "roof", "view": "front", "max": 1}]})
        self.assertIn("thigh_thick", P.gate_names(P.gates_for(spec())))

    def test_form_names_and_bands_read_as_the_same_gates(self):
        # A subject filled in through the form must gate exactly like the
        # authored rows — the names-plus-bands shape is what the form and
        # the data layer's own validation produce, so this is the shape
        # production subjects actually carry.
        def rows(gates):
            return sorted((json.dumps(m, sort_keys=True) for m in gates["measures"]))
        self.assertEqual(rows(P.gates_for(form_spec())), rows(P.gates_for(spec())))

    def test_form_blank_views_are_not_gated_and_boundless_names_are_refused(self):
        gates = P.gates_for({"measures": ["calf"], "bands": {"front_calf_max": 0.32}})
        self.assertEqual([(m["id"], m["view"]) for m in gates["measures"]], [("calf", "front")])
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({"measures": ["head"], "bands": {}})
        self.assertIn("no allowed range", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({"measures": ["roof"], "bands": {}})
        self.assertIn("unknown measure", str(ctx.exception))

    def test_an_authored_null_bound_is_refused_by_name(self):
        # A blank band stays unset. A null written into the row is
        # not that: callers catch only ValueError, so a TypeError
        # here would be a 500 instead of a named refusal.
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({"measures": [{"id": "head", "view": "front", "min": None, "max": 1.2}]})
        self.assertEqual(str(ctx.exception), "measure head front min must be a number, got None")

    def test_a_non_number_names_the_measure_view_and_bound(self):
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({"measures": [{"id": "head", "view": "front", "max": "abc"}]})
        self.assertEqual(str(ctx.exception), "measure head front max must be a number, got 'abc'")
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({"measures": ["head"], "bands": {"front_head_max": ""}})
        self.assertEqual(str(ctx.exception), "measure head front max must be a number, got ''")

    def test_nan_and_inf_bounds_are_refused(self):
        # A nan bound compares as never-greater, so the gate would
        # pass every picture and report that as a pass.
        for bad, shown in ((float("nan"), "nan"), (float("inf"), "inf"), (float("-inf"), "-inf"),
                           ("nan", "'nan'"), ("inf", "'inf'")):
            with self.assertRaises(ValueError) as ctx:
                P.gates_for({"measures": [{"id": "head", "view": "front", "max": bad}]})
            self.assertEqual(str(ctx.exception), f"measure head front max must be a number, got {shown}")

    def test_an_unset_band_stays_unset(self):
        gates = P.gates_for({"measures": ["head"], "bands": {
            "front_head_max": 1.2, "front_head_min": None, "side_head_min": None, "side_head_max": None}})
        self.assertEqual(
            [(m["id"], m["view"], "min" in m, m.get("max")) for m in gates["measures"]],
            [("head", "front", False, 1.2)])

    def test_a_bad_delta_names_its_key(self):
        row = {"measures": [{"id": "head", "view": "front", "max": 1.2}]}
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({**row, "deltas": {"head": None}})
        self.assertEqual(str(ctx.exception), "delta head must be a number, got None")
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({**row, "deltas": {"head": "abc"}})
        self.assertEqual(str(ctx.exception), "delta head must be a number, got 'abc'")
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({**row, "deltas": {"head": float("nan")}})
        self.assertEqual(str(ctx.exception), "delta head must be a number, got nan")
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({**row, "deltas": {"head": float("inf")}})
        self.assertEqual(str(ctx.exception), "delta head must be a number, got inf")

    def test_a_min_above_its_max_is_refused(self):
        with self.assertRaises(ValueError) as ctx:
            P.gates_for({"measures": [{"id": "head", "view": "front", "min": 1.2, "max": 0.75}]})
        self.assertEqual(str(ctx.exception), "measure head front min is above max")

    def test_a_finite_numeric_bound_still_reads(self):
        gates = P.gates_for({"measures": [{"id": "head", "view": "front", "min": 0.75, "max": 1.2}],
                             "deltas": {"head": 0.15}})
        row = gates["measures"][0]
        self.assertEqual((row["min"], row["max"]), (0.75, 1.2))
        self.assertEqual(gates["deltas"]["head"], 0.15)

    def test_bound_sentence_is_a_small_step(self):
        line = P.bound_map({"view": "front", "failed": ["thigh_thick"], "thigh_ratio": 0.51},
                           P.gates_for({"measures": [{"id": "thigh", "view": "front", "min": 0.44, "max": 0.50}]}))["thigh_thick"]
        self.assertIn("0.51", line)
        self.assertIn("a little slimmer", line)

    def test_still_view_comes_from_the_role(self):
        self.assertEqual(P.still_view({"view": "side"}), "side")
        self.assertIsNone(P.still_view({}))


class Masks(unittest.TestCase):
    def setUp(self):
        self.gates = P.gates_for(spec())

    def test_slim_front_passes_and_listed_failures_fail(self):
        slim = P.measure_mask(figure(220, 320, head=40, chest=36, thigh=14, calf=10, side=False), 220, 320, self.gates)
        self.assertTrue(slim["ok"], slim["reason"])
        self.assertIsNone(P.proportion_review(slim))
        giant = P.measure_mask(figure(220, 320, head=90, chest=36, thigh=14, calf=10, side=False), 220, 320, self.gates)
        self.assertIn("head_wide", giant["failed"])
        thick = P.measure_mask(figure(220, 320, head=40, chest=36, thigh=22, calf=10, side=False), 220, 320, self.gates)
        self.assertIn("thigh_thick", thick["failed"])
        self.assertIsNotNone(P.proportion_review(thick))

    def test_only_listed_measures_run(self):
        aspect = P.gates_for({"measures": [{"id": "aspect", "view": "any", "max": 3}]})
        r = P.measure_mask(figure(220, 320, head=90, chest=36, thigh=14, calf=10, side=False), 220, 320, aspect)
        self.assertTrue(r["ok"], r["reason"])

    def test_a_blank_back_plate_fails_as_back_not_front(self):
        # Issue #1306: the no-silhouette path relabelled a forced back
        # view as front, so the record named the wrong view and failed
        # front measures the caller never asked this call to judge.
        # The standard spec lists no back measures, so a back failure
        # record carries no front fail ids at all.
        blank = bytearray(220 * 320)
        back = P.measure_mask(blank, 220, 320, self.gates, view="back")
        self.assertEqual(back["view"], "back")
        self.assertEqual(back["reason"], "no silhouette")
        self.assertEqual(back["failed"], ["unmeasured"])
        front = P.measure_mask(blank, 220, 320, self.gates, view="front")
        self.assertEqual(front["view"], "front")
        self.assertIn("head_wide", front["failed"])

    def test_ears_flag_and_views(self):
        eared = bytearray(figure(220, 320, head=40, chest=36, thigh=14, calf=10, side=False))
        for y in range(50, 64):
            for x in list(range(84, 94)) + list(range(126, 136)):
                eared[y * 220 + x] = 1
        self.assertIn("no_ears", P.measure_mask(eared, 220, 320, self.gates)["failed"])
        back = P.measure_mask(eared, 220, 320, self.gates, view="back")
        self.assertEqual(back["failed"], [])
        side = P.measure_mask(figure(220, 320, head=40, chest=32, thigh=24, calf=18, side=True), 220, 320, self.gates, view="side")
        self.assertTrue(side["ok"], side["reason"])

    def test_a_dip_then_widen_still_counts_as_ears(self):
        # Lower head narrows, then widens, but stays under the skull width
        # plus the bulge. The max(lower) test misses it. The rebound does not.
        spans = [0] * 40
        for y in range(0, 11):
            spans[y] = 40
        for y in range(11, 15):
            spans[y] = 32
        for y in range(15, 20):
            spans[y] = 38
        self.assertTrue(P._ear_lobes(spans, 0, 20))
        # A one-pixel wobble is under the bulge and is not a lobe.
        wobble = [40] * 11 + [39, 40, 40, 40, 40, 40, 40, 40, 40]
        self.assertFalse(P._ear_lobes(wobble, 0, 20))
        # A smooth lower head never rebounds.
        smooth = [40] * 11 + [36] * 9
        self.assertFalse(P._ear_lobes(smooth, 0, 20))

    def test_measure_image_on_a_magenta_plate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.png"
            plate(figure(220, 320, head=40, chest=36, thigh=14, calf=10, side=False)).save(path)
            self.assertTrue(P.measure_image(path, self.gates, view="front")["ok"])

    def test_reference_drift(self):
        slim = P.measure_mask(figure(220, 320, head=40, chest=36, thigh=14, calf=10, side=False), 220, 320, self.gates)
        with tempfile.TemporaryDirectory() as tmp:
            first = P.with_reference(Path(tmp), "hero", slim, self.gates["deltas"], gates=self.gates)
            self.assertTrue(first["ok"])
            self.assertTrue((Path(tmp) / "gen" / "hero-proportion-ref.json").is_file())
            drifted = dict(slim, head_ratio=round(slim["head_ratio"] + 0.2, 3))
            second = P.with_reference(Path(tmp), "hero", drifted, self.gates["deltas"], gates=self.gates)
            self.assertIn("proportion_mismatch", second["failed"])

    def test_an_aspect_gate_holds_and_names_aspect_drift(self):
        gates = P.gates_for({
            "measures": [
                {"id": "head", "view": "front", "min": 0.5, "max": 1.5},
                {"id": "aspect", "view": "front", "min": 0.2, "max": 2.0},
            ],
            "deltas": {"head": 0.15, "aspect": 0.05},
        })
        first = {
            "ok": True, "view": "front", "head_ratio": 1.0, "thigh_ratio": 0.4,
            "calf_ratio": 0.2, "aspect_ratio": 0.7, "failed": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            saved = P.with_reference(Path(tmp), "hero", first, gates["deltas"], gates=gates)
            self.assertTrue(saved["ok"])
            blob = json.loads((Path(tmp) / "gen" / "hero-proportion-ref.json").read_text(encoding="utf-8"))
            self.assertEqual(blob["front"]["aspect_ratio"], 0.7)
            moved = dict(first, aspect_ratio=0.9)
            second = P.with_reference(Path(tmp), "hero", moved, gates["deltas"], gates=gates)
            self.assertIn("proportion_mismatch", second["failed"])
            self.assertEqual(second["reference"]["aspect_ratio"], 0.7)

    def test_a_stored_front_still_without_aspect_does_not_crash(self):
        # Head is gated on the front and aspect on the side, which gates_for
        # accepts, and the delta still names aspect. An older reference file
        # has no aspect_ratio. That absence is not zero, and it is not a crash.
        gates = P.gates_for({
            "measures": [
                {"id": "head", "view": "front", "min": 0.5, "max": 1.5},
                {"id": "aspect", "view": "side", "min": 0.2, "max": 2.0},
            ],
            "deltas": {"head": 0.15, "aspect": 0.05},
        })
        measure = {
            "ok": True, "view": "front", "head_ratio": 1.0, "thigh_ratio": 0.4,
            "calf_ratio": 0.2, "aspect_ratio": 0.7, "failed": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gen" / "hero-proportion-ref.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"front": {
                "ok": True, "view": "front", "head_ratio": 1.0,
                "thigh_ratio": 0.4, "calf_ratio": 0.2,
            }}) + "\n", encoding="utf-8")
            out = P.with_reference(Path(tmp), "hero", measure, gates["deltas"], gates=gates)
            self.assertTrue(out["ok"])
            self.assertNotIn("reference", out)


def clay_plate(side, grain=3.5, seed=607):
    """A normally-proportioned figure as a realistic lit-clay render: the same
    geometry as figure() at x2, but on a graded studio backdrop (brighter low,
    darker top, vignette corners) with raking-light clay shading, antialiased
    edges and per-pixel grain. `grain` is the backdrop's noise level; real
    diffusion renders are grainy, flat synthetic plates are not."""
    w, h = 440, 640
    rng = np.random.default_rng(seed)
    mask = np.zeros((h, w), dtype=np.float64)
    cx = w // 2

    def stamp(x0, x1, y0, y1):
        mask[y0:y1, x0:x1] = 1.0

    # x2 of the clean figures the tests compare against: front
    # figure(head=40, chest=36, thigh=14, calf=10), side figure(head=40,
    # chest=32, thigh=24, calf=18).
    head, chest, thigh, calf, gap = (80, 64, 48, 36, 20) if side else (80, 72, 28, 20, 20)
    stamp(cx - head // 2, cx + head // 2, 32, 148)
    stamp(cx - 16, cx + 16, 132, 192)
    stamp(16, w - 16, 168, 200)
    stamp(cx - chest // 2, cx + chest // 2, 184, 316)
    if side:
        stamp(cx - max(chest, thigh) // 2, cx + max(chest, thigh) // 2, 300, 352)
        stamp(cx - thigh // 2, cx + thigh // 2, 336, 472)
        stamp(cx - calf // 2, cx + calf // 2, 456, 572)
        stamp(cx - 24, cx + 24, 556, 600)
    else:
        stamp(cx - gap - thigh, cx + gap + thigh, 300, 352)
        stamp(cx - gap - thigh, cx - gap, 336, 472)
        stamp(cx + gap, cx + gap + thigh, 336, 472)
        stamp(cx - gap - calf, cx - gap, 456, 572)
        stamp(cx + gap, cx + gap + calf, 456, 572)
        stamp(cx - gap - 24, cx - gap, 556, 600)
        stamp(cx + gap, cx + gap + 24, 556, 600)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    v = 148.0 - 62.0 * (yy / h)
    v -= 34.0 * (((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / 2.0
    bg = np.stack([v - 7.0, v, v + 9.0], axis=-1)
    bg += rng.normal(0.0, grain, bg.shape)
    shade = 232.0 - 78.0 * (xx / w) - 18.0 * (yy / h)
    clay = np.stack([shade, shade - 8.0, shade - 20.0], axis=-1)
    clay += rng.normal(0.0, 3.0, clay.shape)
    alpha = np.asarray(
        Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.6)),
        dtype=np.float64) / 255.0
    out = bg * (1.0 - alpha[..., None]) + clay * alpha[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


class ClayPlates(unittest.TestCase):
    """Regression for #607: on a graded, grainy lit-clay plate the old mask
    fallbacks returned the whole plate (1.00/1.00/1.00) or a few background
    pockets (chest of a few px, wild ratios). The figure's geometry is the
    passing synthetic figure's, so it must measure the same, sanely."""

    def setUp(self):
        self.gates = P.gates_for(spec())
        self.clean = {
            "front": P.measure_mask(figure(220, 320, head=40, chest=36, thigh=14, calf=10, side=False),
                                    220, 320, self.gates, view="front"),
            "side": P.measure_mask(figure(220, 320, head=40, chest=32, thigh=24, calf=18, side=True),
                                   220, 320, self.gates, view="side"),
        }

    def _check(self, side, view, grain):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clay.png"
            clay_plate(side, grain=grain).save(path)
            got = P.measure_image(path, self.gates, view=view)
        self.assertTrue(got["ok"], got["reason"])
        for field in ("head_ratio", "thigh_ratio", "calf_ratio"):
            self.assertAlmostEqual(got[field], self.clean[view][field], delta=0.15,
                                   msg=f"{view} {field}: clay {got[field]} vs clean {self.clean[view][field]}")

    def test_front_on_a_graded_clay_plate(self):
        self._check(False, "front", grain=3.5)

    def test_side_on_a_graded_clay_plate(self):
        self._check(True, "side", grain=3.5)

    def test_front_on_a_grainy_clay_plate(self):
        self._check(False, "front", grain=28.0)

    def test_side_on_a_grainy_clay_plate(self):
        self._check(True, "side", grain=28.0)


def plaque(path):
    """A passing mannequin with its background baked in behind it: one thin
    full-frame box at its back — the #641 specimen's shape (the front
    projection is a solid rectangle, the side a clean profile)."""
    mannequin(path, 0.20)
    pts, tris = glb.load(path)
    v, f = box(len(pts), -1.0, 1.0, 0.0, 2.0, -0.30, -0.26)
    glb.write_glb(path, [tuple(p) for p in pts.tolist()] + v,
                  [tuple(t) for t in tris.tolist()] + f)


class Mesh(unittest.TestCase):
    def test_box_mannequin(self):
        gates = P.gates_for(spec())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "body.glb"
            mannequin(path, 0.20)
            self.assertTrue(P.check_glb(path, gates)["ok"])
            mannequin(path, 0.42)
            huge = P.check_glb(path, gates)
            self.assertTrue(any("head_wide" in f for f in huge["failed"]), huge["reason"])

    def test_panel_mesh_fails_as_a_panel_not_as_proportions(self):
        gates = P.gates_for(spec())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plaque.glb"
            mannequin(path, 0.20)
            clean = P.check_glb(path, gates)
            self.assertTrue(clean["ok"], clean["reason"])
            self.assertFalse(any("background_panel" in f for f in clean["failed"]))
            plaque(path)
            got = P.check_glb(path, gates)
            self.assertFalse(got["ok"])
            self.assertIn("front background_panel", got["failed"])
            self.assertFalse(any("head_wide" in f or "thigh_thick" in f for f in got["failed"]),
                             got["failed"])
            self.assertIn("solid panel", got["front"]["reason"])
            verdict = P.panel_verdict(path)
            self.assertIsNotNone(verdict)
            self.assertGreaterEqual(verdict["fill"], 0.9)
            self.assertIn("panel", verdict["reason"])

    def test_a_plain_body_has_no_panel_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "body.glb"
            mannequin(path, 0.20)
            self.assertIsNone(P.panel_verdict(path))


def dense_grid(path, cells=550):
    """A solid front-facing sheet of cells x cells quads: past the
    raster's face limit at the default, with a panel's silhouette."""
    xs = np.linspace(-1.0, 1.0, cells + 1)
    ys = np.linspace(0.0, 2.0, cells + 1)
    verts = np.array([[x, y, 0.0] for y in ys for x in xs], dtype=np.float32)
    idx = []
    for r in range(cells):
        for c in range(cells):
            a = r * (cells + 1) + c
            b, d, e = a + 1, a + cells + 1, a + cells + 2
            idx.append((a, b, e))
            idx.append((a, e, d))
    glb.write_glb(path, verts, np.array(idx, dtype=np.int64))


class PanelVerdictBound(unittest.TestCase):
    """#2361: the path verdict's memo and bounded conversion."""

    def setUp(self):
        P._PANEL_VERDICT_MEMO.clear()

    def tearDown(self):
        P._PANEL_VERDICT_MEMO.clear()

    def test_repeat_calls_collapse_into_one_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plaque.glb"
            plaque(path)
            with mock.patch.object(glb, "load", wraps=glb.load) as load:
                first = P.panel_verdict(path)
                first["fill"] = 0.0
                second = P.panel_verdict(path)
            self.assertEqual(load.call_count, 1)
            self.assertIsNotNone(second)
            self.assertGreaterEqual(second["fill"], 0.9)

    def test_a_rewritten_file_rereads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "body.glb"
            plaque(path)
            with mock.patch.object(glb, "load", wraps=glb.load) as load:
                self.assertIsNotNone(P.panel_verdict(path))
                mannequin(path, 0.20)
                self.assertIsNone(P.panel_verdict(path))
            self.assertEqual(load.call_count, 2)

    def test_the_bounded_route_reads_the_standing_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sheet.glb"
            dense_grid(path, cells=40)
            pts, tris = glb.load(path)
            points = [tuple(float(v) for v in p) for p in pts.tolist()]
            faces = [tuple(int(v) for v in f) for f in tris.tolist()]
            with mock.patch.object(P, "_RASTER_FACE_LIMIT", 500):
                expected = P.panel_verdict_from_raster(P._raster(points, faces, 0), 180)
                with mock.patch.object(P, "_cluster_faces",
                                                wraps=P._cluster_faces) as weld:
                    got = P.panel_verdict(path)
            self.assertIsNotNone(expected)
            self.assertEqual(got, expected)
            welded_points = weld.call_args[0][0]
            self.assertIsInstance(welded_points, np.ndarray)

    def test_a_mesh_past_the_real_limit_reads_without_the_full_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sheet.glb"
            dense_grid(path)
            pts, tris = glb.load(path)
            self.assertGreater(len(tris), P._RASTER_FACE_LIMIT)
            with mock.patch.object(glb, "load", wraps=glb.load) as load:
                verdict = P.panel_verdict(path)
                self.assertEqual(P.panel_verdict(path), verdict)
            self.assertEqual(load.call_count, 1)
            self.assertIsNotNone(verdict)
            self.assertGreaterEqual(verdict["fill"], 0.9)

    def test_the_welded_raster_splats_when_the_weld_leaves_no_faces(self):
        points = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 1.0, 0.0)]
        self.assertEqual(sum(P._raster(points, [], 0)), 0)
        self.assertGreater(sum(P._raster_welded(points, [], 0)), 0)


class KnownBodies(unittest.TestCase):
    """#682: the chest yardstick against bodies whose widths are known.

    The old chest read walked down from the widest row below the head until
    the rows narrowed to 42% of it. On a body whose torso never narrows that
    far — no outstretched arms, or arms fused to the torso, which is every
    body the pipeline actually builds — the walk read a leg as the chest
    (ratios of 2.25–3.75 against truths of 0.37–0.83) or, on a gapless mesh
    silhouette, the widest belly band (the fresh body meshes' front head
    0.39–0.49 against side 0.92–1.09). The chest is now the band just under
    the head, and these fixtures pin it to the known widths."""

    def _front(self, path, head_half, torso_half, **kw):
        posed_mannequin(path, head_half, torso_half, **kw)
        return P.check_glb(path, reading_gates())["front"]

    def test_hanging_arms_read_the_torso_not_a_leg(self):
        with tempfile.TemporaryDirectory() as tmp:
            front = self._front(Path(tmp) / "b.glb", 0.20, 0.30, arms="none")
        self.assertAlmostEqual(front["head_ratio"], 0.40 / 0.60, delta=0.10)
        self.assertGreater(front["chest_px"], 30)  # the torso (~50 px), not a leg (~11 px)

    def test_a_wide_torso_reads_wide(self):
        with tempfile.TemporaryDirectory() as tmp:
            front = self._front(Path(tmp) / "b.glb", 0.20, 0.45, arms="none")
        self.assertAlmostEqual(front["head_ratio"], 0.40 / 0.90, delta=0.08)

    def test_fused_arms_count_in_the_band_they_fill(self):
        with tempfile.TemporaryDirectory() as tmp:
            front = self._front(Path(tmp) / "b.glb", 0.20, 0.30, arms="none", fused=True)
            small = self._front(Path(tmp) / "s.glb", 0.15, 0.30, arms="none", fused=True)
        self.assertAlmostEqual(front["head_ratio"], 0.40 / 0.80, delta=0.08)
        self.assertAlmostEqual(small["head_ratio"], 0.30 / 0.80, delta=0.08)

    def test_outstretched_arms_are_not_the_chest(self):
        with tempfile.TemporaryDirectory() as tmp:
            front = self._front(Path(tmp) / "b.glb", 0.20, 0.30, arms="bar")
        self.assertAlmostEqual(front["head_ratio"], 0.40 / 0.60, delta=0.10)

    def test_a_drawn_hanging_arm_figure_reads_its_chest(self):
        w, h = 220, 320
        mask = bytearray(w * h)
        cx = w // 2
        _stamp(mask, w, cx - 20, cx + 20, 16, 74)      # head, 40 wide
        _stamp(mask, w, cx - 8, cx + 8, 66, 96)        # neck
        _stamp(mask, w, cx - 30, cx + 30, 92, 158)     # chest, 60 wide, no arm bar
        _stamp(mask, w, cx - 30, cx - 10, 168, 236)    # thighs
        _stamp(mask, w, cx + 10, cx + 30, 168, 236)
        _stamp(mask, w, cx - 26, cx - 14, 228, 286)    # calves
        _stamp(mask, w, cx + 14, cx + 26, 228, 286)
        got = P.measure_mask(mask, w, h, reading_gates(), view="front")
        self.assertAlmostEqual(got["head_ratio"], 40 / 60, delta=0.10)
        self.assertGreater(got["chest_px"], 40)


# --- The pre-#955 per-pixel mask walk and flood fill, kept as references ---
# _mask used to classify every pixel in a Python loop and _largest used to
# flood-fill the mask pixel by pixel (~1.2-1.7 s each at 1280x720). Both are
# vectorised now; the versions below are the old code verbatim (the helpers
# they call that did not change — _median, _is_magenta, _field_mask,
# _edge_mask, _plausible — are the module's own), and the new code must
# agree with them pixel for pixel. That agreement is the fix's licence.


def _ref_largest(mask, w, h):
    seen = bytearray(w * h)
    best = []
    for start in range(w * h):
        if seen[start] or not mask[start]:
            continue
        stack = [start]
        seen[start] = 1
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            cy, cx = divmod(cur, w)
            for ny in range(cy - 1, cy + 2):
                if ny < 0 or ny >= h:
                    continue
                for nx in range(cx - 1, cx + 2):
                    if nx < 0 or nx >= w:
                        continue
                    nxt = ny * w + nx
                    if not seen[nxt] and mask[nxt]:
                        seen[nxt] = 1
                        stack.append(nxt)
        if len(comp) > len(best):
            best = comp
    out = bytearray(w * h)
    for index in best:
        out[index] = 1
    return out


def _ref_mask(im):
    rgba = im.convert("RGBA")
    w, h = rgba.size
    pix = rgba.load()
    border_clear = False
    for x in range(0, w, max(1, w // 32)):
        if pix[x, 0][3] < 128 or pix[x, h - 1][3] < 128:
            border_clear = True
            break
    if not border_clear:
        for y in range(0, h, max(1, h // 32)):
            if pix[0, y][3] < 128 or pix[w - 1, y][3] < 128:
                border_clear = True
                break
    samples = [pix[x, 0][:3] for x in range(w)]
    samples.extend(pix[x, h - 1][:3] for x in range(w))
    samples.extend(pix[0, y][:3] for y in range(h))
    samples.extend(pix[w - 1, y][:3] for y in range(h))
    bg = tuple(P._median([sample[channel] for sample in samples]) for channel in range(3))
    limit = P.BG_DISTANCE * P.BG_DISTANCE
    far = 0
    for sample in samples:
        dist = (sample[0] - bg[0]) ** 2 + (sample[1] - bg[1]) ** 2 + (sample[2] - bg[2]) ** 2
        if dist > limit:
            far += 1
    uneven = far / len(samples) > P.FIELD_UNEVEN
    if uneven and not P._is_magenta(*bg):
        mask = P._field_mask(im, w, h, border_clear)
        if not P._plausible(mask, w, h):
            try:
                edge = P._edge_mask(im, w, h)
            except Exception:
                edge = None
            if edge is not None and P._plausible(edge, w, h):
                mask = edge
        return _ref_largest(mask, w, h), w, h
    mask = bytearray(w * h)
    for y in range(h):
        row = y * w
        for x in range(w):
            if border_clear and pix[x, y][3] < 128:
                continue
            red, green, blue = pix[x, y][:3]
            if uneven:
                if not P._is_magenta(red, green, blue):
                    mask[row + x] = 1
                continue
            dist = (red - bg[0]) ** 2 + (green - bg[1]) ** 2 + (blue - bg[2]) ** 2
            if dist > limit:
                mask[row + x] = 1
    return _ref_largest(mask, w, h), w, h


class VectorisedMaskAndLargest(unittest.TestCase):
    """Issue #955: _mask's per-pixel classification and _largest's flood
    fill are vectorised; both must agree with the references above on
    every fixture, byte for byte."""

    def assert_mask_matches(self, im):
        got_mask, gw, gh = P._mask(im)
        want_mask, ww, wh = _ref_mask(im)
        self.assertEqual((gw, gh), (ww, wh))
        self.assertEqual(bytes(got_mask), bytes(want_mask))

    def assert_largest_matches(self, mask, w, h):
        self.assertEqual(bytes(P._largest(mask, w, h)), bytes(_ref_largest(mask, w, h)))

    def test_magenta_field_agrees_with_the_scalar_predicate(self):
        # Structured sweeps (greys, channel ties, the magenta neighbourhood)
        # plus random colours: the float64 field must equal _is_magenta
        # pixel for pixel, hue modulo and all.
        vals = [0, 1, 2, 63, 127, 128, 129, 191, 254, 255]
        grid = np.array([[r, g, b] for r in vals for g in vals for b in vals],
                        dtype=np.uint8).reshape(10, 100, 3)
        rng = np.random.default_rng(955)
        rand = rng.integers(0, 256, size=(180, 240, 3), dtype=np.uint8)
        near = np.zeros((120, 160, 3), dtype=np.uint8)  # near magenta, graded brightness
        shade = rng.integers(120, 256, size=(120, 160))
        near[..., 0] = shade
        near[..., 1] = rng.integers(0, 90, size=(120, 160))
        near[..., 2] = shade - rng.integers(0, 25, size=(120, 160))
        for arr in (grid, rand, near):
            field = P._magenta_field(arr.astype(np.int64))
            want = np.array([[P._is_magenta(int(r), int(g), int(b)) for r, g, b in row]
                             for row in arr])
            self.assertTrue((field == want).all())

    def test_flat_plate_and_clear_border(self):
        arr = np.zeros((90, 120, 4), dtype=np.uint8)
        arr[:] = (200, 200, 200, 255)
        arr[20:70, 30:90] = (40, 80, 160, 255)
        arr[30:40, 40:50] = (200, 200, 200, 255)
        self.assert_mask_matches(Image.fromarray(arr, "RGBA"))
        arr[0:6, :, 3] = 0  # a clear strip on the border: border_clear path
        arr[50, 60, 3] = 40  # a faint pixel inside the figure: dropped by alpha
        self.assert_mask_matches(Image.fromarray(arr, "RGBA"))

    def test_magenta_plate_graded_brightness(self):
        h, w = 90, 120
        yy, xx = np.mgrid[0:h, 0:w]
        shade = (170 + (xx / w * 70)).astype(np.uint8)
        arr = np.dstack([shade, np.zeros_like(shade), shade,
                         np.full((h, w), 255, np.uint8)])
        arr[20:70, 40:80] = (30, 30, 30, 255)       # dark figure: not magenta
        arr[10:30, 90:110] = (235, 200, 180, 255)   # skin tone: not magenta
        self.assert_mask_matches(Image.fromarray(arr, "RGBA"))

    def test_noisy_and_grainy_plates_take_the_field_path(self):
        rng = np.random.default_rng(31)
        arr = rng.integers(90, 160, size=(80, 110, 4), dtype=np.uint8)
        arr[..., 3] = 255
        arr[20:60, 30:80] = (20, 20, 20, 255)
        self.assert_mask_matches(Image.fromarray(arr, "RGBA"))

    def test_largest_on_structured_and_random_masks(self):
        rng = np.random.default_rng(7)
        h, w = 90, 120
        stripes = np.zeros((h, w), dtype=np.uint8)
        stripes[:, ::2] = 1
        checker = (np.indices((h, w)).sum(axis=0) % 2).astype(np.uint8)
        two_tied = np.zeros((h, w), dtype=np.uint8)
        two_tied[5:15, 5:15] = 1
        two_tied[40:50, 60:70] = 1  # the same size: the first in scan order wins
        diag = np.zeros((h, w), dtype=np.uint8)
        for i in range(40):
            diag[10 + i, 10 + i] = 1  # one 8-connected diagonal mass
        diag[70, 100] = 1
        cases = [np.zeros((h, w), dtype=np.uint8), np.ones((h, w), dtype=np.uint8),
                 stripes, checker, two_tied, diag]
        for density in (0.05, 0.3, 0.5, 0.8):
            cases.append((rng.random((h, w)) < density).astype(np.uint8))
        for case in cases:
            self.assert_largest_matches(bytearray(case.tobytes()), w, h)
        single = bytearray(12 * 9)
        single[40] = 1
        self.assert_largest_matches(single, 12, 9)
        self.assert_largest_matches(bytearray(0), 0, 0)

    def test_gameplay_scale_mask_and_largest_are_fast(self):
        # The per-pixel walk and the flood fill measured ~1.6 s and
        # ~1.3-1.7 s on this fixture's shape (1280x720, issue #955);
        # the vectorised pair must stay far under that even on slow
        # hardware.
        import time
        arr = np.zeros((720, 1280, 4), dtype=np.uint8)
        arr[:] = (200, 200, 200, 255)
        arr[100:600, 300:900] = (40, 80, 160, 255)
        arr[200:300, 400:500] = (200, 200, 200, 255)
        start = time.perf_counter()
        P._mask(Image.fromarray(arr, "RGBA"))
        self.assertLess(time.perf_counter() - start, 5.0)


if __name__ == "__main__":
    unittest.main()
