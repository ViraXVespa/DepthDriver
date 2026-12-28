"""The two flagged cases' cures (issues #2954, #2955): specimen proofs
for the cutout and overlay machine reads — a true pass and true
failures for each, on planted pictures. A read that cannot fail is
not a cure (issue #334's lesson). The smoke hold stands: these are
planted pictures and machinery records, never run output."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from depthdriver.drivers import cutout as cutout_driver
from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import expects, judgeid
from depthdriver.smoke.result_verdicts import judge_cutout, judge_overlay

SIZE = 64

# The cutout plant: a figure of four named parts, each a solid block —
# the parts the case itself declares, in its own words.
PART_RECTS = {
    "back arm": (8, 20, 20, 48),
    "torso": (20, 20, 44, 52),
    "head": (24, 4, 40, 20),
    "front arm": (44, 20, 56, 48),
}
PART_COLOURS = {
    "back arm": (40, 80, 220, 255),
    "torso": (220, 40, 40, 255),
    "head": (40, 200, 80, 255),
    "front arm": (230, 200, 40, 255),
}


def _canvas() -> Image.Image:
    return Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))


def _block(im: Image.Image, rect, colour) -> None:
    # Rects in this file are (x0, y0, x1, y1) with x1/y1 exclusive;
    # PIL's rectangle includes both endpoints, so draw one short.
    ImageDraw.Draw(im).rectangle(
        [rect[0], rect[1], rect[2] - 1, rect[3] - 1], fill=colour)


def _area(rect) -> int:
    return (rect[2] - rect[0]) * (rect[3] - rect[1])


class CutoutJudgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="dd-flagged-cutout-"))
        self.work = self.root / "work"
        self.work.mkdir()
        source = _canvas()
        for name, rect in PART_RECTS.items():
            _block(source, rect, PART_COLOURS[name])
        source.save(self.work / "source.png")
        (self.work / "parts.json").write_text(json.dumps({}))
        self.stack = self.work / "stack.png"
        source.save(self.stack)
        self.layers = {}
        for name, rect in PART_RECTS.items():
            layer = _canvas()
            _block(layer, rect, PART_COLOURS[name])
            path = self.work / f"{name}.png"
            layer.save(path)
            self.layers[name] = path
        rest = self.work / "rest.png"
        _canvas().save(rest)
        self.kept = [self.stack] + [self.layers[n] for n in PART_RECTS] + [rest]
        self.declared = list(PART_RECTS)

    def _result(self, parts) -> dict:
        return {"parts": parts, "data": "work/parts.json"}

    def _whole_parts(self) -> list:
        return [{"name": name, "file": f"{name}.png",
                 "visible_px": _area(PART_RECTS[name])} for name in PART_RECTS]

    def test_a_whole_rig_passes(self) -> None:
        judged = judge_cutout(self._result(self._whole_parts()), self.kept,
                              root=self.root, declared=self.declared)
        self.assertEqual(judged["verdict"], "pass", judged["problems"])
        self.assertEqual(judged["measurements"]["stack_source_coverage"], 1.0)
        self.assertEqual(
            judged["measurements"]["parts"]["back arm"]["layer_px"],
            _area(PART_RECTS["back arm"]))

    def test_an_empty_part_layer_fails(self) -> None:
        # The flagged defect's shape: the record claims the part, the
        # layer itself is empty — the old verdict passed this run.
        _canvas().save(self.layers["back arm"])
        judged = judge_cutout(self._result(self._whole_parts()), self.kept,
                              root=self.root, declared=self.declared)
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("back arm" in p for p in judged["problems"]),
                        judged["problems"])

    def test_a_part_missing_from_the_record_fails(self) -> None:
        parts = [p for p in self._whole_parts() if p["name"] != "back arm"]
        judged = judge_cutout(self._result(parts), self.kept,
                              root=self.root, declared=self.declared)
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("back arm" in p for p in judged["problems"]),
                        judged["problems"])

    def test_a_stack_that_loses_part_of_the_source_fails(self) -> None:
        stack = _canvas()
        for name, rect in PART_RECTS.items():
            if name != "head":
                _block(stack, rect, PART_COLOURS[name])
        stack.save(self.stack)
        judged = judge_cutout(self._result(self._whole_parts()), self.kept,
                              root=self.root, declared=self.declared)
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("covers" in p for p in judged["problems"]),
                        judged["problems"])
        self.assertLess(judged["measurements"]["stack_source_coverage"], 0.99)

    def test_the_case_carries_the_cutout_judge_and_a_coherent_ask(self) -> None:
        case = cases_mod.case_by_id(cases_mod.derive_cases(), "action:cutout")
        self.assertEqual(case.judge, "cutout")
        self.assertTrue(judgeid.certifies("cutout"))
        ask = cutout_driver.segment_prompt("back arm")
        self.assertIn("back arm", ask)
        self.assertIn("character", ask)
        # SAM 3.1's text encoder reads a short phrase of at most 32 tokens (#3046).
        self.assertLessEqual(len(ask.split()), 12)


# The overlay plant: one bottle, fitted the documented way — centred
# horizontally, resting on the canvas's bottom edge.
BOTTLE = (24, 40, 40, 64)
BOTTLE_BOX = [24, 40, 40, 64]
BOTTLE_CENTROID = [31.5, 51.5]


def _facing(path: Path, rect=BOTTLE) -> None:
    im = _canvas()
    _block(im, rect, (200, 30, 30, 255))
    im.save(path)


class OverlayJudgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="dd-flagged-overlay-"))
        self.kept = []
        for facing in ("down", "left", "up", "right"):
            path = self.root / f"{facing}.png"
            _facing(path)
            self.kept.append(path)
        self.placements = [
            {"facing": facing, "scale": 1, "x": 0, "y": 0, "layer": "bottle",
             "canvas": SIZE, "box": list(BOTTLE_BOX),
             "centroid": list(BOTTLE_CENTROID)}
            for facing in ("down", "left", "up", "right")]
        self.expect = expects.action_expect("overlay")

    def _judge(self) -> dict:
        return judge_overlay(self.kept[0], self.kept,
                             placements=self.placements, expect=self.expect)

    def test_four_consistent_facings_pass(self) -> None:
        judged = self._judge()
        self.assertEqual(judged["verdict"], "pass", judged["problems"])
        self.assertEqual(judged["measurements"]["placement_box_iou"], 1.0)
        self.assertEqual(judged["measurements"]["down_centre_shift"], 0.0)
        self.assertEqual(judged["measurements"]["left_iou"], 1.0)

    def test_a_facing_off_the_declared_seat_fails(self) -> None:
        _facing(self.kept[1], (4, 40, 20, 64))
        judged = self._judge()
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("left" in p and "seat" in p
                            for p in judged["problems"]), judged["problems"])

    def test_a_divergent_facing_fails_the_same_object_read(self) -> None:
        # Seated exactly where the case declares, but a different
        # object: the declared-seat read passes it, the four-against-
        # each-other read is the one that speaks.
        _facing(self.kept[3], (16, 40, 48, 64))
        judged = self._judge()
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("right" in p and "same object" in p
                            for p in judged["problems"]), judged["problems"])
        self.assertEqual(judged["measurements"]["right_centre_shift"], 0.0)

    def test_the_case_carries_the_overlay_judge_and_declared_seats(self) -> None:
        case = cases_mod.case_by_id(cases_mod.derive_cases(), "action:overlay")
        self.assertEqual(case.judge, "overlay")
        self.assertTrue(judgeid.certifies("overlay"))
        self.assertEqual(set(self.expect["seats"]),
                         {"down", "left", "up", "right"})


if __name__ == "__main__":
    unittest.main()
