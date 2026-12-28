"""The cutout driver: parts found, claims resolved front-over-back, completions
under the visible pixels, the rest layer, and the stack proof — with the two
model runs faked at the runner, the way the recipe prescribes them."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from depthdriver.drivers import cutout

GREEN = (0, 200, 0)
BLUE = (0, 0, 220)
RED = (220, 0, 0)
YELLOW = (230, 200, 0)
MAGENTA = (255, 0, 255)

# The drawn character, 100x100 on transparency. Rects are (x0, y0, x1, y1).
VISIBLE = {"back arm": (30, 35, 40, 75), "torso": (40, 30, 62, 80), "head": (43, 4, 59, 28)}
RAW = {"back arm": (30, 35, 46, 75), "torso": (40, 30, 62, 80), "head": (43, 4, 59, 28)}
FULL = {"back arm": (28, 33, 46, 77), "torso": (40, 30, 62, 80), "head": (43, 4, 59, 28)}
COLOUR = {"back arm": GREEN, "torso": BLUE, "head": RED}
PARTS = ["back arm", "torso", "head"]


def character() -> Image.Image:
    im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for name in PARTS:  # draw back to front, so the torso covers the arm's strip
        d.rectangle(VISIBLE[name], fill=COLOUR[name] + (255,))
    d.ellipse([47, 82, 55, 90], fill=YELLOW + (255,))  # a belt no part claims
    return im


class FakeRunner:
    """Stands in for drivers.run.run: segmentation returns the part's raw mask;
    the edit returns the part's full extent in its colour on magenta."""

    def __init__(self, fail_edit: bool = False, empty: str | None = None, blank_edit: bool = False):
        self.fail_edit = fail_edit
        self.empty = empty
        self.blank_edit = blank_edit
        self.calls: list[tuple[str, str]] = []

    def run(self, game, kind, **kw):
        dest = Path(kw["dest"])
        dest.mkdir(parents=True, exist_ok=True)
        prompt = kw.get("prompt") or ""
        self.calls.append((kind, prompt))
        if kind == "segment":
            im = Image.new("L", (100, 100), 0)
            # The ask names the part inside a sentence (issue #2954):
            # the fake segments the part the ask names — a part it
            # cannot draw, or the one named empty, comes back empty.
            part = next((p for p in [*RAW, self.empty] if p and p in prompt), prompt)
            if part != self.empty:
                ImageDraw.Draw(im).rectangle(RAW[part], fill=255)
            out = dest / "mask.png"
            im.save(out)
            return SimpleNamespace(dest=out, used={}, composed={"prompt": prompt}, workflow={"id": "sam3-segment"})
        if kind == "edit":
            if self.fail_edit:
                raise ValueError("the edit model refused")
            if self.blank_edit:
                with Image.open(kw["images"][0]) as src:
                    size = src.size
                out = dest / "edit.png"
                Image.new("RGB", size, MAGENTA).save(out)
                return SimpleNamespace(dest=out, used={}, composed={"prompt": prompt},
                                       workflow={"id": "fake-edit"})
            with Image.open(kw["images"][0]) as src:
                canvas = np.asarray(src.convert("RGB")).astype(int)
            flat = np.all(np.abs(canvas - np.array(MAGENTA)) <= 12, axis=2)
            if flat.all():
                raise ValueError("the edit model refused an empty canvas")
            colours, counts = np.unique(canvas[~flat].reshape(-1, 3), axis=0, return_counts=True)
            colour = tuple(int(v) for v in colours[counts.argmax()])
            name = next(n for n, c in COLOUR.items() if c == colour)
            # The crop's offset, from where the part's visible pixels sit in it
            # against where they sit on the full canvas; the completion is the
            # part's full extent drawn in the crop's own frame.
            ys, xs = np.nonzero(~flat)
            off = (VISIBLE[name][0] - int(xs.min()), VISIBLE[name][1] - int(ys.min()))
            fx0, fy0, fx1, fy1 = FULL[name]
            im = Image.new("RGB", (canvas.shape[1], canvas.shape[0]), MAGENTA)
            ImageDraw.Draw(im).rectangle([fx0 - off[0], fy0 - off[1], fx1 - off[0], fy1 - off[1]],
                                         fill=colour)
            out = dest / "edit.png"
            im.save(out)
            return SimpleNamespace(dest=out, used={}, composed={"prompt": prompt}, workflow={"id": "fake-edit"})
        raise AssertionError(kind)


class SpillRunner(FakeRunner):
    """A FakeRunner whose edit for one part also paints a rect in the
    crop's own frame — the spill shapes issue #1920 was filed on."""

    def __init__(self, target: str, rect: tuple[int, int, int, int]):
        super().__init__()
        self.target = target
        self.rect = rect

    def run(self, game, kind, **kw):
        plan = super().run(game, kind, **kw)
        if kind == "edit":
            with Image.open(kw["images"][0]) as src:
                canvas = np.asarray(src.convert("RGB")).astype(int)
            flat = np.all(np.abs(canvas - np.array(MAGENTA)) <= 12, axis=2)
            colours, counts = np.unique(canvas[~flat].reshape(-1, 3), axis=0, return_counts=True)
            colour = tuple(int(v) for v in colours[counts.argmax()])
            name = next(n for n, c in COLOUR.items() if c == colour)
            if name == self.target:
                with Image.open(plan.dest) as im:
                    im = im.convert("RGB")
                ImageDraw.Draw(im).rectangle(self.rect, fill=YELLOW)
                im.save(plan.dest)
        return plan


class ParseParts(unittest.TestCase):
    def test_splits_trims_and_dedupes(self):
        self.assertEqual(cutout.parse_parts("back arm, torso\nhead; back arm, ,"), ["back arm", "torso", "head"])

    def test_empty(self):
        self.assertEqual(cutout.parse_parts("  , \n"), [])
        self.assertEqual(cutout.parse_parts(None), [])


class BuildRig(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / "knight.png"
        character().save(self.src)

    def build(self, fake: FakeRunner, parts=PARTS):
        dest = self.tmp / "rig"
        with mock.patch.object(cutout.runner, "run", fake.run):
            return cutout.build_rig(None, self.src, parts, dest=dest)

    def test_layers_parts_data_and_stack(self):
        fake = FakeRunner()
        report = self.build(fake)
        self.assertEqual(report["status"], "pass", report["problems"])
        # Issue #1920: the stack is measured over the whole canvas. Inside
        # the character it reproduces the original exactly; the back arm's
        # completed whole extent reaches past the outline, which the
        # default allowance permits — measured and named, not a problem.
        self.assertEqual(report["stack_inside_px"], 0)
        self.assertGreater(report["stack_outside_px"], 0)
        self.assertEqual(report["extension_parts"], ["back arm"])
        doc = json.loads((self.tmp / "rig" / "parts.json").read_text())
        self.assertEqual(doc["schema"], "dd.cutout/1")
        self.assertEqual([p["name"] for p in doc["parts"]], PARTS)
        self.assertEqual([p["order"] for p in doc["parts"]], [0, 1, 2])
        arm = doc["parts"][0]
        self.assertEqual(arm["box"], [28, 33, 19, 45])  # the completed extent, not the visible strip
        self.assertTrue(all(p["completed"] for p in doc["parts"]))
        for p in doc["parts"]:
            self.assertTrue((self.tmp / "rig" / p["file"]).is_file())
            x, y = p["pivot"]
            self.assertTrue(0 <= x < 100 and 0 <= y < 100)

        def px(name, x, y):
            with Image.open(self.tmp / "rig" / name) as im:
                return im.convert("RGBA").getpixel((x, y))

        # The arm's layer invents the strip the torso hid, in the arm's colour...
        self.assertEqual(px("back-arm.png", 44, 50), GREEN + (255,))
        # ...and the invention stays inside the completion's crop: nothing at
        # the canvas's far edge, however the model felt about the empty space.
        self.assertEqual(px("back-arm.png", 2, 50), (0, 0, 0, 0))
        # ...while the torso's own layer keeps the original pixel there.
        self.assertEqual(px("torso.png", 44, 50), BLUE + (255,))
        # The stack is the original picture back: torso blue at the overlap,
        # arm green where it was visible, belt yellow in no part's layer.
        self.assertEqual(px("stack.png", 44, 50), BLUE + (255,))
        self.assertEqual(px("stack.png", 35, 50), GREEN + (255,))
        self.assertEqual(px("rest.png", 51, 86), YELLOW + (255,))
        self.assertEqual(px("back-arm.png", 51, 86), (0, 0, 0, 0))
        # Segmentation ran once per part, in draw order, before any completion.
        self.assertEqual([c for c in fake.calls if c[0] == "segment"],
                         [("segment", cutout.segment_prompt(p)) for p in PARTS])
        self.assertEqual(len([c for c in fake.calls if c[0] == "edit"]), 3)
        self.assertEqual(report["parts"][1]["visible_px"], 23 * 51)  # torso fully visible

    def test_a_part_count_stays_at_the_end_of_the_segment_ask(self):
        self.assertEqual(cutout.segment_prompt("boot:2"), "boot of the character:2")
        self.assertNotIn(":2", cutout.completion_prompt("boot:2"))

    def test_parts_found_in_the_same_area_are_refused(self):
        with mock.patch.dict(RAW, {p: RAW["torso"] for p in PARTS}):
            with self.assertRaisesRegex(cutout.CutoutError, "same area"):
                self.build(FakeRunner())

    def test_a_repaint_workflow_leaves_parts_uncompleted(self):
        from depthdriver import shipcatalog as catalog
        fake = FakeRunner()
        game = SimpleNamespace(recipe=lambda *_: {})
        with mock.patch.object(cutout.runner, "run", fake.run), \
                mock.patch.object(cutout.runner, "choose", return_value=catalog.workflow("ssd-1b-edit")):
            report = cutout.build_rig(game, self.src, PARTS, dest=self.tmp / "rig")
        self.assertEqual([c for c in fake.calls if c[0] == "edit"], [])
        self.assertFalse(any(p["completed"] for p in report["parts"]))
        self.assertIn("ssd-1b-edit", report["problems"][0])

    def test_parts_that_share_a_layer_file_are_refused(self):
        with self.assertRaisesRegex(cutout.CutoutError, "left-arm.png"):
            self.build(FakeRunner(), parts=["left arm", "left-arm"])
        self.assertFalse((self.tmp / "rig").exists())
        # A part named like a file the rig writes itself is the same refusal,
        # and those files are never replaced by the part's layer (issue #1877).
        dest = self.tmp / "rig"
        dest.mkdir()
        sentinels = {"rest.png": b"rig-rest-not-a-part", "stack.png": b"rig-stack-not-a-part"}
        for filename, marker in sentinels.items():
            (dest / filename).write_bytes(marker)
        with self.assertRaisesRegex(cutout.CutoutError, "rest.png"):
            self.build(FakeRunner(), parts=["torso", "Rest", "Stack"])
        with self.assertRaisesRegex(cutout.CutoutError, "stack.png"):
            self.build(FakeRunner(), parts=["torso", "Stack"])
        for filename, marker in sentinels.items():
            self.assertEqual((dest / filename).read_bytes(), marker)
        self.assertFalse((dest / "torso.png").exists())

    def test_missing_part_is_a_plain_failure(self):
        with self.assertRaisesRegex(cutout.CutoutError, "no cape"):
            self.build(FakeRunner(empty="cape"), parts=["torso", "cape"])

    def test_failed_completion_keeps_the_visible_part(self):
        report = self.build(FakeRunner(fail_edit=True))
        self.assertEqual(report["status"], "partial")
        self.assertEqual(len(report["problems"]), 3)
        self.assertFalse(any(p["completed"] for p in report["parts"]))
        with Image.open(self.tmp / "rig" / "torso.png") as im:
            self.assertEqual(im.convert("RGBA").getpixel((50, 50)), BLUE + (255,))
        self.assertEqual(report["stack_max_diff"], 0)

    def test_an_empty_completion_is_named(self):
        report = self.build(FakeRunner(blank_edit=True))
        self.assertEqual(report["status"], "partial")
        self.assertEqual(len(report["problems"]), 3)
        self.assertTrue(all("came back empty" in p for p in report["problems"]), report["problems"])
        self.assertFalse(any(p["completed"] for p in report["parts"]))
        self.assertEqual(report["stack_max_diff"], 0)  # visible-only layers still stack exactly

    def test_a_part_with_no_pixels_of_its_own_is_named(self):
        with mock.patch.dict(RAW, {"inner": (45, 35, 55, 45), "outer": (40, 30, 62, 80)}):
            report = self.build(FakeRunner(), parts=["inner", "outer"])
        self.assertEqual(report["status"], "partial")
        self.assertTrue(any("no pixels of its own" in p for p in report["problems"]),
                        report["problems"])
        self.assertEqual(report["parts"][0]["visible_px"], 0)
        self.assertTrue(report["parts"][1]["completed"])

    def test_a_part_with_only_a_speck_of_its_own_is_named(self):
        with mock.patch.dict(RAW, {"inner": (45, 35, 55, 45), "outer": (48, 30, 62, 80)}):
            report = self.build(FakeRunner(), parts=["inner", "outer"])
        self.assertEqual(report["status"], "partial")
        self.assertTrue(any("pixels of its own" in p and "mostly" in p for p in report["problems"]),
                        report["problems"])
        self.assertTrue(0 < report["parts"][0]["visible_px"] < 64)

    def test_spill_outside_the_outline_is_measured_and_named(self):
        # Issue #1920's repro shape: the torso's completion paints a blob
        # on empty background at its crop's top-left. The old check
        # reported pass with stack_max_diff 0; the whole-canvas check
        # counts and names it. The default allowance permits extension,
        # so it is reported, not a problem...
        fake = SpillRunner("torso", (0, 0, 20, 15))
        report = self.build(fake)
        self.assertEqual(report["status"], "pass", report["problems"])
        self.assertEqual(report["stack_outside_px"], 336 + 130)  # the blob (21x16, inclusive) + the arm's own extension
        self.assertIn("torso", report["extension_parts"])
        self.assertGreater(report["stack_max_diff"], 0)
        # ...and with the setup's allowance off, the same spill fails.
        dest = self.tmp / "rig-strict"
        with mock.patch.object(cutout.runner, "run", SpillRunner("torso", (0, 0, 20, 15)).run):
            strict = cutout.build_rig(None, self.src, PARTS, dest=dest, allow_extension=False)
        self.assertEqual(strict["status"], "partial")
        self.assertTrue(any("torso" in p and "does not allow extension" in p
                            for p in strict["problems"]), strict["problems"])

    def test_repainting_a_part_behind_fails_in_every_scenario(self):
        # The head's completion paints over the torso's pixels: stacked
        # back, the picture differs from the original inside the
        # character — a problem whatever the extension allowance says.
        fake = SpillRunner("head", (20, 40, 36, 50))
        report = self.build(fake)
        self.assertEqual(report["status"], "partial")
        self.assertGreater(report["stack_inside_px"], 0)
        self.assertTrue(any("head" in p and "repaints" in p for p in report["problems"]),
                        report["problems"])

    def test_an_opaque_picture_with_no_key_ground_is_refused(self):
        flat = self.tmp / "flat.png"
        Image.new("RGB", (60, 60), (240, 240, 240)).save(flat)
        dest = self.tmp / "rig2"
        with mock.patch.object(cutout.runner, "run", FakeRunner().run):
            with self.assertRaisesRegex(cutout.CutoutError, "no outline to cut"):
                cutout.build_rig(None, flat, ["head"], dest=dest)


class Keyed(unittest.TestCase):
    def test_opaque_picture_is_keyed_on_its_ground(self):
        im = Image.new("RGB", (40, 40), MAGENTA)
        ImageDraw.Draw(im).rectangle([10, 10, 30, 30], fill=BLUE)
        out = cutout.keyed(im)
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(out.getpixel((20, 20)), BLUE + (255,))

    def test_near_opaque_alpha_is_not_a_cutout(self):
        # Some workflows save an alpha that never drops under the 250s: not a
        # real cutout, so the ground is keyed away all the same.
        im = Image.new("RGBA", (40, 40), MAGENTA + (252,))
        ImageDraw.Draw(im).rectangle([10, 10, 30, 30], fill=BLUE + (252,))
        out = cutout.keyed(im)
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(out.getpixel((20, 20))[:3], BLUE)  # the square survives the keying

    def test_transparent_picture_passes_through(self):
        im = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        ImageDraw.Draw(im).rectangle([2, 2, 8, 8], fill=RED + (255,))
        out = cutout.keyed(im)
        self.assertEqual(out.getpixel((5, 5)), RED + (255,))


if __name__ == "__main__":
    unittest.main()
