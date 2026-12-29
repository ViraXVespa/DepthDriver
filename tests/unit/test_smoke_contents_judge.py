"""The declared-contents class (issue #2958): specimen proofs for the
contents judge — a true pass and true failures for each read, on
planted pictures. The four cases that declare their contents
(workflow:sdxl, workflow:sdxl-turbo, workflow:sd15 and
action:variant) had the contents read folded into their entries as
measurements only; the judge lets that read decide. A read that
cannot fail is not a cure (issue #334's lesson). These are planted
pictures and machinery records, never run output."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import expects, fixtures, judgeid
from depthdriver.smoke.result_verdicts import judge_declared_contents

FOUR = ("workflow:sdxl", "workflow:sdxl-turbo", "workflow:sd15", "action:variant")
RGB = fixtures.CARD_REGION_RGB


class DeclaredContentsJudgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="dd-contents-judge-"))
        self.made = fixtures.build(self.dir / "fx")
        self.variant_expect = expects.action_expect("variant")

    def _card(self, name: str, draw=None, *, changed: bool = False) -> Path:
        im = Image.open(self.made["card"]).convert("RGB")
        if changed:
            ImageDraw.Draw(im).ellipse([140, 30, 235, 125], fill=RGB["triangle"])
        if draw is not None:
            draw(ImageDraw.Draw(im))
        path = self.dir / name
        im.save(path)
        return path

    # ---- the SD reference stills -------------------------------------

    def test_the_card_as_declared_passes(self) -> None:
        judged = judge_declared_contents(self._card("card.png"))
        self.assertEqual(judged["verdict"], "pass", judged["problems"])
        self.assertEqual(judged["measurements"]["contents_count"], 4)
        self.assertEqual(judged["measurements"]["contents_missing"], "")

    def test_a_fifth_shape_fails_the_count(self) -> None:
        # The sdxl miss's shape: a fifth shape, a sane picture.
        def extra(d):
            d.ellipse([16, 140, 60, 184], fill=RGB["square"])

        judged = judge_declared_contents(self._card("five.png", extra))
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("5 contents" in p for p in judged["problems"]),
                        judged["problems"])

    def test_swapped_colours_fail_the_pairing(self) -> None:
        # The sdxl-turbo miss's shape: circle and triangle in each
        # other's colours — the count holds, the pairing does not.
        def swap(d):
            d.ellipse([140, 30, 235, 125], fill=RGB["triangle"])
            d.polygon([(60, 240), (130, 140), (200, 240)], fill=RGB["circle"])

        judged = judge_declared_contents(self._card("swap.png", swap))
        self.assertEqual(judged["verdict"], "fail")
        self.assertEqual(judged["measurements"]["contents_count"], 4)
        self.assertTrue(any("blue circle" in p and "depart" in p
                            for p in judged["problems"]), judged["problems"])

    def test_a_ring_for_the_disc_fails_the_fill(self) -> None:
        # The sd15 miss's shape: the disc drawn as a ring.
        def ring(d):
            d.ellipse([140, 30, 235, 125], fill=RGB["background"])
            d.ellipse([140, 30, 235, 125], outline=RGB["circle"], width=9)

        judged = judge_declared_contents(self._card("ring.png", ring))
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("not filled" in p and "circle" in p
                            for p in judged["problems"]), judged["problems"])

    def test_a_missing_shape_fails(self) -> None:
        def drop(d):
            d.rectangle([16, 16, 110, 110], fill=RGB["background"])

        judged = judge_declared_contents(self._card("missing.png", drop))
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("red square" in p for p in judged["problems"]),
                        judged["problems"])

    def test_picture_sanity_still_fails_first(self) -> None:
        path = self.dir / "flat.png"
        Image.new("RGB", (256, 256), RGB["background"]).save(path)
        judged = judge_declared_contents(path)
        self.assertEqual(judged["verdict"], "fail")

    # ---- the variant action ------------------------------------------

    def test_the_named_change_made_passes(self) -> None:
        judged = judge_declared_contents(
            self._card("variant.png", changed=True),
            expect=self.variant_expect, card=True)
        self.assertEqual(judged["verdict"], "pass", judged["problems"])

    def test_the_change_not_made_fails(self) -> None:
        # The card returned untouched: the circle is still blue.
        judged = judge_declared_contents(
            self._card("unchanged.png"), expect=self.variant_expect, card=True)
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("circle" in p for p in judged["problems"]),
                        judged["problems"])

    def test_another_region_changed_fails(self) -> None:
        def square_blue(d):
            d.rectangle([16, 16, 110, 110], fill=RGB["circle"])

        judged = judge_declared_contents(
            self._card("other.png", square_blue, changed=True),
            expect=self.variant_expect, card=True)
        self.assertEqual(judged["verdict"], "fail")
        self.assertTrue(any("square" in p for p in judged["problems"]),
                        judged["problems"])

    # ---- the machinery ------------------------------------------------

    def test_the_four_cases_carry_the_contents_judge(self) -> None:
        by_id = {c.id: c for c in cases_mod.derive_cases()}
        for cid in FOUR:
            self.assertEqual(by_id[cid].judge, "contents", cid)
        self.assertTrue(judgeid.certifies("contents"))
        # The workflow siblings of the variant action keep the card judge.
        self.assertEqual(by_id["workflow:sdxl-edit"].judge, "card")


if __name__ == "__main__":
    unittest.main()
