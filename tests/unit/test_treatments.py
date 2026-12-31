"""Authored treatments (issue #2550): the vocabulary's resolution,
the words the generative kinds speak, the post kinds' exact
application, the scene check's judging, and the film leg's carry.

The split the tests pin is the system's: a generative treatment is
*spoken* — the same sentence on every panel of its span — and a post
treatment is *applied* — a pure function of the picture, the kind,
the strength and the seed, so the same frame treated twice is
byte-identical and a strength of zero changes nothing.
"""
from __future__ import annotations

import io
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.data import _scene_panel_problems
from depthdriver.imaging import treat as treat_mod
from depthdriver.style import panels as panel_comp
from depthdriver.style import treatments as tm

PANELS = [{"id": "p1"}, {"id": "p2"}, {"id": "p3"}, {"id": "p4"}]


def fields(*treatments):
    return {"panels": PANELS, "treatments": list(treatments)}


class Resolution(unittest.TestCase):
    def test_a_scene_span_covers_every_panel_and_a_run_only_its_own(self):
        f = fields({"id": "a", "kind": "grain", "strength": 0.5, "span": "scene"},
                   {"id": "b", "kind": "blur", "strength": 0.5, "span": "run",
                    "panels": ["p2", "p3"]})
        self.assertEqual([t["id"] for t in tm.panel_treatments(f, "p1")], ["a"])
        self.assertEqual([t["id"] for t in tm.panel_treatments(f, "p2")], ["a", "b"])
        self.assertEqual([t["id"] for t in tm.panel_treatments(f, "p4")], ["a"])

    def test_a_ramp_interpolates_across_its_span_in_table_order(self):
        f = fields({"id": "dread", "kind": "grain", "strength": 0.1,
                    "strength_to": 0.9, "span": "scene"})
        got = [tm.panel_treatments(f, p)[0]["strength"] for p in ("p1", "p2", "p3", "p4")]
        self.assertEqual([round(s, 3) for s in got], [0.1, 0.367, 0.633, 0.9])

    def test_a_row_the_vocabulary_cannot_read_resolves_to_nothing(self):
        f = fields({"id": "x", "kind": "sparkle", "strength": 0.5, "span": "scene"},
                   {"id": "y", "kind": "grain", "strength": "lots", "span": "scene"})
        self.assertEqual(tm.panel_treatments(f, "p1"), [])

    def test_unread_treatments_name_each_row_the_resolution_drops(self):
        f = fields({"id": "x", "kind": "sparkle", "strength": 0.5, "span": "scene"},
                   {"id": "y", "kind": "grain", "strength": "lots", "span": "scene"},
                   {"id": "z", "kind": "rotate", "span": "scene"},
                   {"id": "ok", "kind": "grain", "strength": 0.5, "span": "scene"})
        unread = tm.unread_treatments(f, "p1")
        self.assertEqual([u["id"] for u in unread], ["x", "y", "z"])
        self.assertIn("names kind 'sparkle', which the treatment "
                      "vocabulary does not hold", unread[0]["problem"])
        self.assertIn("names strength 'lots', which is not a number",
                      unread[1]["problem"])
        self.assertIn("name the turn in the row's degrees column",
                      unread[2]["problem"])

    def test_unread_treatments_read_only_the_panels_own_rows(self):
        f = fields({"id": "x", "kind": "sparkle", "strength": 0.5,
                    "span": "run", "panels": ["p2"]})
        self.assertEqual(tm.unread_treatments(f, "p1"), [])
        self.assertEqual([u["id"] for u in tm.unread_treatments(f, "p2")],
                         ["x"])

    def test_post_treatments_stand_in_the_fixed_application_order(self):
        f = fields({"id": "g", "kind": "grain", "strength": 0.5, "span": "scene"},
                   {"id": "v", "kind": "vignette", "strength": 0.5, "span": "scene"},
                   {"id": "b", "kind": "blur", "strength": 0.5, "span": "scene"})
        self.assertEqual([t["kind"] for t in tm.post_treatments(f, "p1")],
                         ["blur", "vignette", "grain"])

    def test_one_treatments_seed_differs_by_panel_and_holds_by_id(self):
        f = fields({"id": "g", "kind": "grain", "strength": 0.5, "span": "scene"})
        self.assertNotEqual(tm.post_treatments(f, "p1")[0]["seed"],
                            tm.post_treatments(f, "p2")[0]["seed"])
        self.assertEqual(tm.post_treatments(f, "p1")[0]["seed"],
                         tm.post_treatments(f, "p1")[0]["seed"])


class Words(unittest.TestCase):
    def test_a_generative_treatments_words_hold_constant_across_a_flat_span(self):
        f = fields({"id": "wash", "kind": "style-shift", "strength": 0.8,
                    "span": "run", "panels": ["p1", "p2", "p3"],
                    "look": "a watercolor wash"})
        said = [tm.spoken_treatments(f, p, None) for p in ("p1", "p2", "p3")]
        self.assertEqual(said, [["the whole picture rendered as a watercolor wash, fully"]] * 3)

    def test_a_ramp_moves_only_the_strength_phrase(self):
        f = fields({"id": "wash", "kind": "style-shift", "strength": 0.1,
                    "strength_to": 0.9, "span": "run", "panels": ["p1", "p2"],
                    "look": "a watercolor wash"})
        self.assertEqual(tm.spoken_treatments(f, "p1", None),
                         ["the whole picture rendered as a watercolor wash, lightly"])
        self.assertEqual(tm.spoken_treatments(f, "p2", None),
                         ["the whole picture rendered as a watercolor wash, fully"])

    def test_post_kinds_are_never_spoken(self):
        f = fields({"id": "g", "kind": "grain", "strength": 0.9, "span": "scene"})
        self.assertEqual(tm.spoken_treatments(f, "p1", None), [])
        self.assertIsNone(tm.treatment_words(tm.panel_treatments(f, "p1")[0]))

    def test_slot_layers_hear_only_their_own_treatments(self):
        f = fields({"id": "s", "kind": "style-shift", "layer": "subject",
                    "strength": 0.8, "span": "scene", "look": "chibi proportions"},
                   {"id": "d", "kind": "style-shift", "layer": "detail",
                    "strength": 0.8, "span": "scene", "look": "neon caption lettering"})
        self.assertEqual(len(tm.spoken_treatments(f, "p1", None)), 2)
        self.assertEqual(tm.spoken_treatments(f, "p1", "mask"), [])
        front = tm.spoken_treatments(f, "p1", "front")
        self.assertEqual(len(front), 1)
        self.assertIn("neon caption lettering", front[0])
        behind = tm.spoken_treatments(f, "p1", "behind")
        self.assertEqual(len(behind), 1)
        self.assertIn("neon caption lettering", behind[0])

    def test_panel_words_close_with_the_treatment_sentence(self):
        row = {"id": "p1", "description": "A figure by the bins.",
               "cast": [], "player": "absent", "framing": "wide shot"}
        f = fields({"id": "wash", "kind": "style-shift", "strength": 0.8,
                    "span": "panel", "panels": ["p1"], "look": "a watercolor wash"})
        plain = panel_comp.panel_words(None, None, "p1", row)
        treated = panel_comp.panel_words(None, None, "p1", row, fields=f)
        self.assertNotIn("watercolor", plain)
        self.assertTrue(treated.startswith(plain[:-1]))
        self.assertIn("the whole picture rendered as a watercolor wash, fully.", treated)


def _picture() -> Image.Image:
    rng = np.random.default_rng(7)
    arr = rng.integers(0, 255, (48, 64, 4), dtype=np.uint8)
    arr[..., 3] = 200
    return Image.fromarray(arr, "RGBA")


def _bytes(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


class PostApplication(unittest.TestCase):
    def test_every_post_kind_is_byte_stable(self):
        im = _picture()
        for kind in treat_mod.POST_KINDS:
            with self.subTest(kind=kind):
                a = treat_mod.treat_image(im, kind, 0.7, seed=42, look="cool")
                b = treat_mod.treat_image(im, kind, 0.7, seed=42, look="cool")
                self.assertEqual(_bytes(a), _bytes(b))

    def test_strength_zero_changes_nothing_and_alpha_is_carried(self):
        im = _picture()
        for kind in treat_mod.POST_KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(_bytes(treat_mod.treat_image(im, kind, 0.0, seed=1)),
                                 _bytes(im))
                out = treat_mod.treat_image(im, kind, 0.7, seed=1, look="cool")
                self.assertTrue((np.asarray(out)[..., 3] == 200).all())

    def test_monochrome_at_full_strength_leaves_no_chroma(self):
        out = np.asarray(treat_mod.treat_image(_picture(), "monochrome", 1.0))
        self.assertTrue((out[..., 0] == out[..., 1]).all())
        self.assertTrue((out[..., 1] == out[..., 2]).all())

    def test_a_vignette_leaves_the_centre_standing(self):
        im = _picture()
        out = np.asarray(treat_mod.treat_image(im, "vignette", 1.0))
        self.assertTrue((out[24, 32] == np.asarray(im)[24, 32]).all())
        self.assertLess(int(out[0, 0, 0]), int(np.asarray(im)[0, 0, 0]))

    def test_an_unknown_kind_and_a_bad_strength_refuse_in_plain_words(self):
        with self.assertRaises(ValueError) as caught:
            treat_mod.treat_image(_picture(), "sparkle", 0.5)
        self.assertIn("no post treatment called", str(caught.exception))
        with self.assertRaises(ValueError):
            treat_mod.treat_image(_picture(), "grain", 1.5)


class SketchKind(unittest.TestCase):
    """Issue #3084: the sketch register — a post kind that performs
    pencil-on-paper over a laid picture, deterministically, so a
    face declared on a pencil-on-paper panel is laid true."""

    def test_it_resolves_and_stands_in_application_order(self):
        f = fields({"id": "g", "kind": "grain", "strength": 0.5, "span": "scene"},
                   {"id": "s", "kind": "sketch", "strength": 0.9, "span": "scene",
                    "look": "sepia"},
                   {"id": "p", "kind": "posterise", "strength": 0.5, "span": "scene"})
        self.assertEqual([t["kind"] for t in tm.post_treatments(f, "p1")],
                         ["posterise", "sketch", "grain"])

    def test_a_flat_picture_stands_as_paper_at_full_strength(self):
        im = Image.new("RGBA", (64, 48), (90, 140, 200, 200))
        out = np.asarray(treat_mod.treat_image(im, "sketch", 1.0))
        self.assertTrue((out[..., :3] == 255).all())

    def test_line_work_darkens_where_the_tones_turn(self):
        arr = np.zeros((48, 64, 4), dtype=np.uint8)
        arr[:, 32:] = 255
        arr[..., 3] = 255
        out = np.asarray(treat_mod.treat_image(Image.fromarray(arr, "RGBA"),
                                               "sketch", 1.0))
        self.assertEqual(int(out[24, 60, 0]), 255)
        self.assertEqual(int(out[24, 4, 0]), 0)

    def test_full_strength_leaves_no_chroma_and_the_tint_names_the_paper(self):
        out = np.asarray(treat_mod.treat_image(_picture(), "sketch", 1.0))
        self.assertTrue((out[..., 0] == out[..., 1]).all())
        self.assertTrue((out[..., 1] == out[..., 2]).all())
        tinted = np.asarray(treat_mod.treat_image(
            Image.new("RGBA", (16, 16), (255, 255, 255, 255)),
            "sketch", 1.0, look="sepia"))
        self.assertGreater(int(tinted[0, 0, 0]), int(tinted[0, 0, 2]))

    def test_half_strength_stands_between_the_picture_and_the_sketch(self):
        im = _picture()
        full = np.asarray(treat_mod.treat_image(im, "sketch", 1.0)).astype(np.float32)
        half = np.asarray(treat_mod.treat_image(im, "sketch", 0.5)).astype(np.float32)
        plain = np.asarray(im).astype(np.float32)
        self.assertTrue(np.allclose(half, (plain + full) / 2, atol=1.0))

    def test_the_check_reads_its_look_the_monochrome_way(self):
        def problems(treatments) -> list[str]:
            return [msg for _sec, msg in _scene_panel_problems(scene_doc(treatments))]

        self.assertEqual(problems([
            {"id": "s", "kind": "sketch", "strength": 0.9, "span": "scene",
             "look": "sepia"}]), [])
        missing = problems([{"id": "s", "kind": "sketch", "strength": 0.9,
                             "span": "scene"}])
        self.assertTrue(any("reads its look" in p for p in missing), missing)
        bad = problems([{"id": "s", "kind": "sketch", "strength": 0.9,
                         "span": "scene", "look": "purple"}])
        self.assertTrue(any("not one of" in p for p in bad), bad)


class MagentaTint(unittest.TestCase):
    """Issue #3193: the magenta grade — a named tint in the closed
    table, so a declared saturated magenta grade is performed data,
    read the same way by the check, the grade and the tinted kinds."""

    def test_the_table_carries_it_and_the_performer_resolves_it(self):
        self.assertIn("magenta", tm.GRADE_TINTS)
        self.assertEqual(treat_mod._tint("magenta"), tm.GRADE_TINTS["magenta"])

    def test_a_full_strength_grade_moves_a_neutral_frame_magenta(self):
        im = Image.new("RGBA", (16, 16), (128, 128, 128, 255))
        out = np.asarray(treat_mod.treat_image(
            im, "color-grade", 1.0, look="magenta"))[..., :3]
        self.assertGreater(int(out[0, 0, 0]), 128)
        self.assertLess(int(out[0, 0, 1]), 128)
        self.assertGreater(int(out[0, 0, 2]), 128)

    def test_the_check_accepts_the_name_on_a_grade_and_a_monochrome(self):
        def problems(treatments) -> list[str]:
            return [msg for _sec, msg in _scene_panel_problems(scene_doc(treatments))]

        self.assertEqual(problems([
            {"id": "g", "kind": "color-grade", "strength": 1.0, "span": "scene",
             "look": "magenta"}]), [])
        self.assertEqual(problems([
            {"id": "m", "kind": "monochrome", "strength": 1.0, "span": "scene",
             "look": "magenta"}]), [])


class RotateKind(unittest.TestCase):
    """Issue #3194: the rotate kind — a panel's frame rotation as a
    declared post treatment, its turn stated in degrees in strength's
    place, performed by the imaging suite's own rotate primitive."""

    def test_it_resolves_by_its_degrees_and_stands_last(self):
        f = fields({"id": "inv", "kind": "negative", "strength": 1.0,
                    "span": "panel", "panels": ["p1"]},
                   {"id": "turn", "kind": "rotate", "degrees": -15,
                    "span": "panel", "panels": ["p1"]},
                   {"id": "mono", "kind": "monochrome", "strength": 1.0,
                    "span": "panel", "panels": ["p1"], "look": "cool"})
        posts = tm.post_treatments(f, "p1")
        self.assertEqual([t["kind"] for t in posts],
                         ["monochrome", "negative", "rotate"])
        self.assertEqual(posts[-1]["degrees"], -15.0)
        self.assertNotIn("strength", posts[-1])

    def test_a_rotate_with_no_degrees_resolves_to_nothing(self):
        f = fields({"id": "turn", "kind": "rotate", "span": "scene"})
        self.assertEqual(tm.post_treatments(f, "p1"), [])

    def test_a_quarter_turn_clockwise_swaps_the_sides_exactly(self):
        im = Image.new("RGBA", (4, 2), (10, 20, 30, 255))
        im.putpixel((0, 0), (255, 0, 0, 255))
        out = treat_mod.treat_image(im, "rotate", degrees=90)
        self.assertEqual(out.size, (2, 4))
        self.assertEqual(out.getpixel((1, 0)), (255, 0, 0, 255))

    def test_a_zero_turn_changes_nothing(self):
        im = _picture()
        self.assertEqual(_bytes(treat_mod.treat_image(im, "rotate", degrees=0)),
                         _bytes(im))
        self.assertEqual(_bytes(treat_mod.treat_image(im, "rotate", degrees=360)),
                         _bytes(im))

    def test_a_slant_keeps_the_frame_and_repeats_exactly(self):
        im = _picture()
        a = treat_mod.treat_image(im, "rotate", degrees=-15)
        b = treat_mod.treat_image(im, "rotate", degrees=-15)
        self.assertEqual(a.size, im.size)
        self.assertEqual(_bytes(a), _bytes(b))
        self.assertNotEqual(_bytes(a), _bytes(im))

    def test_the_resolved_form_performs_through_apply_treatments(self):
        f = fields({"id": "turn", "kind": "rotate", "degrees": 90,
                    "span": "panel", "panels": ["p1"]})
        out = treat_mod.apply_treatments(_picture(), tm.post_treatments(f, "p1"))
        plain = _picture()
        self.assertEqual(out.size, (plain.size[1], plain.size[0]))

    def test_the_check_judges_the_form(self):
        def problems(treatments) -> list[str]:
            return [msg for _sec, msg in _scene_panel_problems(scene_doc(treatments))]

        self.assertEqual(problems([
            {"id": "t", "kind": "rotate", "degrees": -15, "span": "panel",
             "panels": ["p1"]}]), [])
        missing = problems([{"id": "t", "kind": "rotate", "span": "scene"}])
        self.assertTrue(any("reads its turn" in p for p in missing), missing)
        with_strength = problems([
            {"id": "t", "kind": "rotate", "degrees": 10, "strength": 0.5,
             "span": "scene"}])
        self.assertTrue(any("does not read" in p for p in with_strength),
                        with_strength)
        ramped = problems([
            {"id": "t", "kind": "rotate", "degrees": 10, "strength_to": 0.5,
             "span": "scene"}])
        self.assertTrue(any("does not read" in p for p in ramped), ramped)
        on_another = problems([
            {"id": "g", "kind": "grain", "strength": 0.5, "degrees": 10,
             "span": "scene"}])
        self.assertTrue(any("only a rotate reads" in p for p in on_another),
                        on_another)
        out_of_range = problems([
            {"id": "t", "kind": "rotate", "degrees": 400, "span": "scene"}])
        self.assertTrue(any("outside the turn's range" in p
                            for p in out_of_range), out_of_range)


class ClipApplication(unittest.TestCase):
    def _clip(self, folder: Path, name: str) -> Path:
        from depthdriver.imaging.assemble import encode_clip

        frames = [Image.new("RGB", (64, 48), (120 + 10 * i, 60, 40))
                  for i in range(4)]
        return Path(encode_clip(frames, folder / name, fps=12)["clip"])

    def _frames(self, clip: Path, folder: Path) -> list[np.ndarray]:
        from depthdriver.clip.edit import seqextract

        out = folder / f"read-{clip.stem}"
        seqextract(clip, out, [0, 1, 2, 3])
        return [np.asarray(Image.open(out / f"frame-{i:04d}.png").convert("RGB"))
                for i in range(4)]

    def test_treat_clip_works_beside_the_take_not_on_the_temp_volume(self):
        # The treated encode takes the take's place by rename, which
        # only holds on one device: the work directory must stand
        # beside the clip, never on the default temp volume (the
        # purpose specimen's first run died on exactly this).
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            src = self._clip(Path(td), "src.mp4")
            seen = {}
            real = tempfile.TemporaryDirectory

            def spy(*args, **kwargs):
                seen.update(kwargs)
                return real(*args, **kwargs)

            with mock.patch.object(treat_mod.tempfile, "TemporaryDirectory", spy):
                treat_mod.treat_clip(src, [{"id": "g", "kind": "grain",
                                            "strength": 0.5, "seed": 1}])
            self.assertEqual(seen.get("dir"), src.parent)

    def test_a_treated_clip_keeps_its_frames_and_repeats_exactly(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            src = self._clip(work, "src.mp4")
            treatments = [{"id": "g", "kind": "grain", "strength": 0.9, "seed": 5},
                          {"id": "m", "kind": "monochrome", "strength": 0.6, "seed": 5}]
            one, two = work / "one.mp4", work / "two.mp4"
            one.write_bytes(src.read_bytes())
            two.write_bytes(src.read_bytes())
            facts = treat_mod.treat_clip(one, treatments)
            treat_mod.treat_clip(two, treatments)
            self.assertEqual(facts["frames"], 4)
            before = self._frames(src, work)
            after_one = self._frames(one, work)
            after_two = self._frames(two, work)
            for b, a in zip(before, after_one):
                self.assertGreater(np.abs(a.astype(int) - b.astype(int)).mean(), 1.0)
            for a, b in zip(after_one, after_two):
                self.assertTrue(np.array_equal(a, b))

    def test_a_source_that_will_not_decode_raises_with_the_decodes_ground(self):
        # Issue #2899: the source stands on disk and probes as a clip,
        # but its frames will not decode — the raise names the file
        # and carries the decode's own ground, in issue #2838's form,
        # never a bare word that the frames are not there. The wreck
        # keeps its container (the probe still reads a video stream at
        # the clip's rate) and loses its payload.
        import tempfile

        from depthdriver.clip import ClipError

        with tempfile.TemporaryDirectory() as td:
            src = self._clip(Path(td), "src.mp4")
            data = bytearray(src.read_bytes())
            for i in range(len(data) // 2, len(data) - 200):
                data[i] ^= 0xFF
            src.write_bytes(bytes(data))
            with self.assertRaises(ClipError) as caught:
                treat_mod.treat_clip(src, [{"id": "g", "kind": "grain",
                                            "strength": 0.5, "seed": 1}])
            self.assertIn("cannot decode src.mp4", str(caught.exception))


def scene_doc(treatments) -> dict:
    return {"sections": {
        "panels": {"data": {"panels": [{"id": "p1"}, {"id": "p2"}],
                            "treatments": treatments}},
        "script": {"data": {"beats": []}}}}


class SceneCheck(unittest.TestCase):
    def problems(self, treatments) -> list[str]:
        return [msg for _sec, msg in _scene_panel_problems(scene_doc(treatments))]

    def test_a_well_formed_treatment_is_clean(self):
        self.assertEqual(self.problems([
            {"id": "wash", "kind": "style-shift", "strength": 0.8, "span": "run",
             "panels": ["p1", "p2"], "look": "a watercolor wash"},
            {"id": "g", "kind": "grain", "strength": 0.2, "strength_to": 0.9,
             "span": "scene"},
        ]), [])

    def test_each_broken_form_is_a_problem(self):
        cases = [
            ({"id": "x", "kind": "sparkle", "strength": 0.5, "span": "scene"},
             "vocabulary does not hold"),
            ({"id": "x", "kind": "grain", "strength": 1.4, "span": "scene"},
             "outside the strength range"),
            ({"id": "x", "kind": "grain", "strength": 0.5, "strength_to": 0.9,
              "span": "panel", "panels": ["p1"]}, "ramps"),
            ({"id": "x", "kind": "grain", "strength": 0.5, "span": "run",
              "panels": ["nope"]}, "does not declare"),
            ({"id": "x", "kind": "style-shift", "strength": 0.5, "span": "scene"},
             "reads its look"),
            ({"id": "x", "kind": "grain", "strength": 0.5, "span": "scene",
              "look": "sparkly"}, "does not read"),
            ({"id": "x", "kind": "color-grade", "strength": 0.5, "span": "scene",
              "look": "purple"}, "not one of"),
            ({"id": "x", "kind": "grain", "strength": 0.5, "span": "panel",
              "panels": ["p1", "p2"]}, "single-panel span"),
        ]
        for row, needle in cases:
            with self.subTest(needle=needle):
                problems = self.problems([row])
                self.assertTrue(any(needle in p for p in problems), problems)

    def test_duplicate_ids_are_a_problem(self):
        problems = self.problems([
            {"id": "g", "kind": "grain", "strength": 0.5, "span": "scene"},
            {"id": "g", "kind": "blur", "strength": 0.5, "span": "scene"}])
        self.assertTrue(any("listed twice" in p for p in problems), problems)


from depthdriver.core import pictures as picreg
from depthdriver.jobs import Job
from depthdriver.style import film as film_comp
from tests.unit.test_panel_film import PANELS as FILM_PANELS
from tests.unit.test_panel_film import FilmCase

TREATMENTS = [
    {"id": "wash", "kind": "style-shift", "strength": 0.8, "span": "run",
     "panels": ["bins", "caught"], "look": "a watercolor wash"},
    {"id": "dread-grain", "kind": "grain", "strength": 0.6, "span": "scene"},
    {"id": "cap-mono", "kind": "monochrome", "layer": "detail", "strength": 0.5,
     "span": "panel", "panels": ["bins"]},
]


class TreatmentCase(FilmCase):
    """The film case's scene, with authored treatments standing on it."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {"panels": FILM_PANELS,
                                             "treatments": TREATMENTS}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")


class CompileTreatments(TreatmentCase):
    def test_a_segment_carries_its_frame_post_treatments_as_data(self):
        self.approve_picture("bins")
        self.approve_picture("caught")
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        for seg in plan["segments"]:
            kinds = [(t["id"], t["kind"]) for t in seg["treatments"]]
            self.assertEqual(kinds, [("dread-grain", "grain")])
            self.assertEqual(seg["treatments"][0]["strength"], 0.6)

    def test_a_layer_named_post_treatment_stands_as_a_note_not_an_application(self):
        self.approve_picture("bins")
        self.approve_picture("caught")
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        bins = plan["segments"][0]
        self.assertTrue(any("cap-mono" in n and "detail" in n
                            for n in bins["treatment_notes"]), bins["treatment_notes"])
        self.assertEqual(plan["segments"][1]["treatment_notes"], [])

    def test_the_generative_treatment_rides_the_segment_prompt(self):
        self.approve_picture("bins")
        self.approve_picture("caught")
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        for seg in plan["segments"]:
            self.assertIn("the whole picture rendered as a watercolor wash, fully",
                          seg["prompt"])


class JobTreatments(TreatmentCase):
    """The film job on the agent route, with a frame grain treatment
    standing on the scene: the take is treated by the tooling before
    it registers, and its entry names the treatment."""

    def setUp(self):
        super().setUp()
        self.game.config["generation"] = {
            "backend": "agent",
            "agent": {"tool": "test-tools",
                      "capabilities": ["image-to-video", "first-last-frame"]}}

    def _run_job(self, answer_with: str):
        """Run the film job, answering each take's session with
        `answer_with` ('real' encodes a real clip; 'fake' writes the
        byte stub the route's other tests use). Returns the box the
        job thread filled."""
        import threading
        import time

        from depthdriver.drivers import backends as B
        from depthdriver.imaging.assemble import encode_clip

        for pid in ("bins", "caught", "offer"):
            self.approve_picture(pid)
        body = self.backend.body_for("film", "caught-at-the-bins", {})
        job = Job("film", "caught-at-the-bins", {}, gpu=True, simulated=False)
        job.step = "panels"
        box = {}

        def go():
            try:
                box["result"] = body(job)
            except Exception as exc:  # surfaced by the assertions
                box["error"] = exc

        thread = threading.Thread(target=go, daemon=True)
        thread.start()
        runs = self.game.wip / "agent-runs"
        answered = set()
        deadline = time.time() + 60
        while thread.is_alive() and time.time() < deadline:
            if runs.is_dir():
                for folder in sorted(runs.iterdir()):
                    request_path = folder / B.REQUEST_FILE
                    if folder.name in answered or not request_path.is_file():
                        continue
                    if (folder / B.ANSWER_FILE).is_file():
                        continue
                    import json

                    request = json.loads(request_path.read_text())
                    made = self.root / "wip" / f"made-{folder.name}.mp4"
                    made.parent.mkdir(parents=True, exist_ok=True)
                    if answer_with == "real":
                        frames = [Image.new("RGB", (64, 48), (120, 60, 40))
                                  for _ in range(4)]
                        encode_clip(frames, made, fps=12)
                    else:
                        made.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)
                    B.write_answer(folder, [made], tool="test-tools",
                                   cost="0 credits", panel=request["panel"])
                    answered.add(folder.name)
            time.sleep(0.05)
        thread.join(30)
        self.assertFalse(thread.is_alive(), "the film job never settled")
        return box

    def test_the_job_treats_the_take_and_names_it_on_the_entry(self):
        box = self._run_job("real")
        self.assertNotIn("error", box, box.get("error"))
        doc = self.store.load("caught-at-the-bins")
        clips = {e.get("panel"): e for e in picreg.registry(doc).values()
                 if e.get("step") == "panels"
                 and str(e.get("file", "")).endswith(".mp4")}
        self.assertEqual(sorted(clips), ["bins", "caught"])
        for entry in clips.values():
            self.assertEqual(entry["treatments"], ["dread-grain"])
        from depthdriver.clip.edit import seqextract

        treated = self.root / clips["bins"]["file"]
        out = self.root / "wip" / "read-treated"
        seqextract(treated, out, [0])
        frame = np.asarray(Image.open(out / "frame-0000.png").convert("RGB"))
        # The answered clip was one flat colour; grain at 0.9 cannot
        # leave a frame flat.
        self.assertGreater(int(frame.std()), 3)

    def test_the_job_refuses_a_take_it_cannot_treat(self):
        box = self._run_job("fake")
        self.assertIn("error", box)
        self.assertIn("could not be treated as the scene authors it",
                      str(box["error"]))


class FilmGrammarKinds(unittest.TestCase):
    """Issue #2718: the kinds the film grammar names — a block-
    corruption glitch form, a posterise kind, a negative kind — and
    a treat result that names its output by absolute path."""

    def test_the_registry_and_the_applier_name_the_same_post_kinds(self):
        post = {k for k, v in tm.TREATMENT_KINDS.items() if v["nature"] == "post"}
        self.assertEqual(post, set(treat_mod.POST_KINDS))

    def test_the_new_kinds_resolve_and_stand_in_application_order(self):
        f = fields({"id": "n", "kind": "negative", "strength": 1.0, "span": "scene"},
                   {"id": "p", "kind": "posterise", "strength": 0.8, "span": "scene"},
                   {"id": "c", "kind": "block-glitch", "strength": 0.9, "span": "scene"})
        self.assertEqual([t["kind"] for t in tm.post_treatments(f, "p1")],
                         ["block-glitch", "posterise", "negative"])

    def test_block_glitch_corrupts_in_blocks_and_keeps_monochrome_monochrome(self):
        # Distinct flat grey blocks: corruption at block granularity
        # leaves every output block flat (displaced whole, or
        # flattened), where slice displacement would split a block
        # into bands of two greys.
        arr = np.zeros((64, 64, 3), dtype=np.float32)
        for i, y in enumerate(range(0, 64, 8)):
            for j, x in enumerate(range(0, 64, 8)):
                arr[y:y + 8, x:x + 8] = ((i * 8 + j) * 4) % 256
        out = treat_mod.treat_rgb(arr, "block-glitch", 1.0, seed=3)
        self.assertTrue((out[..., 0] == out[..., 1]).all())
        self.assertTrue((out[..., 1] == out[..., 2]).all())
        self.assertFalse((out == arr).all())
        for y in range(0, 64, 8):
            for x in range(0, 64, 8):
                block = out[y:y + 8, x:x + 8]
                self.assertTrue((block == block[0, 0]).all())

    def test_posterise_leaves_fewer_levels_as_strength_grows(self):
        arr = np.asarray(_picture())[..., :3].astype(np.float32)
        counts = [len(np.unique(treat_mod.treat_rgb(arr, "posterise", s)))
                  for s in (0.3, 0.7, 1.0)]
        self.assertLess(counts[2], counts[1])
        self.assertLess(counts[1], counts[0])
        self.assertLessEqual(counts[2], 2)

    def test_negative_at_full_strength_is_the_complement(self):
        arr = np.asarray(_picture())[..., :3].astype(np.float32)
        self.assertTrue(np.allclose(treat_mod.treat_rgb(arr, "negative", 1.0),
                                    255.0 - arr))
        self.assertTrue(np.allclose(treat_mod.treat_rgb(arr, "negative", 0.5), 127.5))

    def test_the_treat_result_names_its_output_by_absolute_path(self):
        import argparse
        import os
        import tempfile

        from depthdriver.imaging import cli as img_cli

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "frame.png"
            _picture().save(src)
            a = argparse.Namespace(image=str(src), kind="negative", strength=1.0,
                                   seed=0, look="", out=None)
            old = os.getcwd()
            os.chdir(td)
            try:
                result = img_cli.t_treat(a)
            finally:
                os.chdir(old)
            (named,) = result["outputs"]
            self.assertTrue(Path(named).is_absolute())
            self.assertTrue(Path(named).is_file())
            self.assertEqual(Path(named).parent.name, "dd-img-out")


class TypeOptions(unittest.TestCase):
    """The shipped story-scene type's treatments kind options are the
    vocabulary's keys — one list read three ways (issue #3074): the
    save machinery validates a row against the type's options while
    the scene check judges it against TREATMENT_KINDS, so a kind the
    vocabulary holds and the type omits is a row that can be judged
    but never saved."""

    def _kind_column(self, node):
        if isinstance(node, dict):
            if node.get("key") == "treatments" and node.get("kind") == "table":
                for column in node.get("columns") or []:
                    if isinstance(column, dict) and column.get("key") == "kind":
                        return column
            for value in node.values():
                found = self._kind_column(value)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for item in node:
                found = self._kind_column(item)
                if found is not None:
                    return found
        return None

    def test_the_templates_kind_options_are_the_vocabulary(self):
        from depthdriver import yamlio
        from depthdriver.typedrift import TEMPLATE_TYPES

        doc = yamlio.load(TEMPLATE_TYPES / "story-scene.yaml")
        column = self._kind_column(doc)
        self.assertIsNotNone(column)
        options = list(column.get("options") or [])
        self.assertEqual(sorted(options), sorted(tm.TREATMENT_KINDS))
        labels = column.get("labels") or {}
        for option in options:
            self.assertIn(option, labels)


if __name__ == "__main__":
    unittest.main()
